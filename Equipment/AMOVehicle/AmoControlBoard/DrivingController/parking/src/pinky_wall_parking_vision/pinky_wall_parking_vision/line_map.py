"""src/pinky_wall_parking_vision/pinky_wall_parking_vision/line_map.py - 여러 장의 칸 선을 바닥 지도에 쌓기 + 차선 쪽 선으로 자세 보정

역할: 차선을 따라 가며 찍은 영상들을 지도 좌표 (= 첫 장의 odom) 격자에 쌓아, 한 장으로는 안 보이는 변 (앞 나눔 선,
      연석 선 조각) 을 이어 칸을 찾는다. ROS 미사용.
방법: (주차 칸 지도에 흔한 증거 격자 + 지도 맞춤 자세 보정)
      1. 사진마다 line_extract 선 마스크 (대비 기준, 이웃 차 상자 뺌) 와 보인 영역 (시야, near~far, 차에 안 가려진 바닥)
         을 위에서 본 격자로 만든다
      2. 자세 보정 (correct, 기본 끔): 사진의 차선 쪽 선 (line_fit: 그 선의 칸 전체로 맞춘 선) 을 지도 기준 선
         (처음 ref_frames 장 평균) 과 비교해 방향·옆 위치 차이의 gain 배만큼 보정 (corr: odom -> 지도) 을 갱신.
         합성 시험: 한 장의 선 방향이 0.5~1 deg 흔들려, odom 이 맞을 때는 오히려 약 0.5 deg 오차를 만들고
         쏠림 3 deg/m 일 때는 마지막 방향 오차를 1.65 -> 0.3~0.8 deg 로 줄임 -> 실물 odom 측정 뒤 다시 판단.
         길이 방향 (차선을 따라) 은 이 선으로 보정되지 않음 (C 단계: 라이다 앞뒤 차로 보완)
      3. 보정된 자세로 두 격자를 지도 격자에 회전·이동 (warpAffine) 해서 센다 (선으로 보인 횟수, 보인 횟수)
      4. 보인 횟수 >= min_seen, 선 비율 >= min_ratio 인 칸 = 선 -> line_fit.fit_lines / line_slot.find_slots (지도 좌표)
      오도메트리 오차는 움직인 거리만큼 쌓이므로 칸 근처 짧은 구간만 쌓고 탐색마다 새 지도로 시작한다
      clear_ahead: 선 끝 너머 바닥을 봤고 선이 없는지 (탐색의 줄 끝 판정, row_end)
      with_camera(px_tol=...): 영상 한 줄이 바닥 px_tol 보다 넓은 먼 바닥은 지도에 넣지 않음 (lp.far 를 카메라 모델로 줄임).
        12-04 시뮬: 출발 직후 0.64-0.70 m (한 줄 9-11 mm) 의 앞 나눔 선으로 칸을 확정해 앞뒤 오차 최대 6.3 mm
      믿을 거리 (sure, m): 그 안에서 본 것만 따로 센 격자를 하나 더 둔다 (evidence / lines 의 sure=True).
        with_camera 는 카메라 파일의 잰 오차 표에서 오차 <= px_tol 인 거리 (camera_model.sure_range) 를 씀. 표가 없으면 far 와 같음.
        12-09 실물: 앞 0.36 m 넘는 가로 선은 8-13 mm 어긋나게 보이는데 (가까이서는 2 mm) 본 횟수만 세면 먼 값이 지도에 남아,
        끝 선을 0.40-0.45 m 앞에서만 본 채 칸을 확정해 앞으로 19 mm 치우침 -> 칸 앞뒤 경계는 sure 격자의 선으로 정함 (slot_fusion)
실행: 라이브러리 (runs/line_map_eval.py, test_line_map 에서 호출)
"""

# --- 표준 라이브러리 ---------------------------------------------------------------
import math  # 각도
from dataclasses import replace  # 파라미터 일부 바꾸기

# --- 외부 라이브러리 ---------------------------------------------------------------
import cv2  # 격자 변환
import numpy as np  # 배열

# --- 이 패키지 ---------------------------------------------------------------------
from pinky_wall_parking_vision.camera_model import (
    Camera,  # 카메라 모델
    load_camera,  # 로봇별 카메라 파일
)
from pinky_wall_parking_vision.line_extract import (
    ExtractParams,  # 선 뽑기 파라미터
    line_top,  # 선 칸 마스크
)
from pinky_wall_parking_vision.line_fit import fit_lines  # 직선 맞춤
from pinky_wall_parking_vision.line_slot import (
    LineParams,  # 검출 파라미터
    find_slots,  # 칸 조건
    occluder_mask,  # 이웃 차 영역
    top_view,  # 바닥 역투영
)
from pinky_wall_parking_vision.map_math import (
    MapParams,
    align,
    compose,
    corrected,
    lane_of,
)


class LineMap:
    """Evidence grid of slot lines in the map frame, built from images and odometry poses."""

    def __init__(self, cam=None, lp=None, mp=None, xp=None, sure=None):
        self.cam, self.lp, self.mp = (
            cam or Camera(),
            lp or LineParams(),
            mp or MapParams(),
        )
        self.sure = self.lp.far if sure is None else sure  # 믿을 거리 (m, 앞으로)
        self.xp = xp or ExtractParams()  # 선 뽑기 (대비 / 색)
        x0, x1, y0, y1 = self.mp.bounds
        self.size = (
            int(round((x1 - x0) / self.lp.res)) + 1,
            int(round((y1 - y0) / self.lp.res)) + 1,
        )
        self.hit = np.zeros(self.size[::-1], np.uint16)  # 선으로 보인 횟수
        self.seen = np.zeros(self.size[::-1], np.uint16)  # 보인 횟수
        self.hit_s, self.seen_s = (
            self.hit.copy(),
            self.seen.copy(),
        )  # 믿을 거리 안에서 본 것만
        self.corr = (0.0, 0.0, 0.0)  # 지도 <- odom 보정
        self.ref, self.refs = None, []  # 지도 기준 차선 쪽 선

    @classmethod
    def with_camera(cls, path, px_tol=None, **kw):
        """Return a LineMap using the robot camera file at path ('' = simulator camera), ground up to px_tol per row."""
        cam = load_camera(path)
        if px_tol:  # 먼 바닥 빼기 (한 줄 > px_tol)
            lp = kw.pop('lp', None) or LineParams()
            kw['lp'] = replace(lp, far=cam.depth_range(px_tol, lp.near, lp.far))
            kw['sure'] = cam.sure_range(
                px_tol, lp.near, kw['lp'].far
            )  # 잰 오차 <= px_tol 인 거리
        return cls(cam=cam, **kw)

    def lane(self, lines, pose):
        """Return the lane-side line (map frame) seen in this image, or None (longest fitted line near the ref)."""
        return lane_of(lines, pose, self.ref)

    def correct(self, obs, odom):
        """Update the odom -> map correction from a lane-line observation made at pose corr o odom."""
        self.corr = corrected(self.corr, self.ref, obs, odom, self.mp)

    def add(self, rgb, odom, boxes=None):
        """Add one image taken at odom pose (x, y, yaw); return the corrected map pose."""
        lp, cam = self.lp, self.cam
        occ = occluder_mask(boxes or [], cam, lp)
        # 선, 보인 영역
        top = line_top(rgb, occ, cam, lp, self.xp)
        vis = top_view(255 - occ, cam, lp)
        lines = fit_lines(top, lp)
        obs = self.lane(lines, compose(self.corr, odom))
        if obs is not None and self.ref is None:
            self.refs.append(obs)
            if len(self.refs) >= self.mp.ref_frames:
                self.ref = tuple(
                    np.mean([align(r, self.refs[0]) for r in self.refs], axis=0)
                )
        elif obs is not None and self.mp.correct:
            self.correct(obs, odom)
        pose = compose(self.corr, odom)
        c, s = math.cos(pose[2]), math.sin(pose[2])
        t = (
            np.array([[c, -s], [s, c]]) @ [0.0, -lp.side]
            + pose[:2]
            - np.array(self.mp.bounds[::2])
        ) / lp.res
        m = np.array(
            [[c, -s, t[0]], [s, c, t[1]]], np.float32
        )  # 로봇 격자 -> 지도 격자
        near = int(self.sure / lp.res) + 1  # 믿을 거리 안의 열 수
        for hit, seen, n in (
            (self.hit, self.seen, top.shape[1]),
            (self.hit_s, self.seen_s, near),
        ):
            hit += cv2.warpAffine(top[:, :n], m, self.size, flags=cv2.INTER_NEAREST) > 0
            seen += (
                cv2.warpAffine(vis[:, :n], m, self.size, flags=cv2.INTER_NEAREST) > 0
            )
        return pose

    def evidence(self, sure=False):
        """Return the uint8 mask of map cells judged as line (sure: counting only views within the sure range)."""
        hit, seen = (self.hit_s, self.seen_s) if sure else (self.hit, self.seen)
        ok = (seen >= self.mp.min_seen) & (
            hit >= self.mp.min_ratio * np.maximum(seen, 1)
        )
        return ok.astype(np.uint8) * 255

    def clear_ahead(self, p, e, dist):
        """Return True if the floor from map point p along unit e for dist (m) was seen (>= min_seen) with no line."""
        k = (
            np.arange(1, int(round(dist / self.lp.res)) + 1) * self.lp.res
        )  # 선 끝 다음 칸부터
        x0, _, y0, _ = self.mp.bounds
        col = np.round((p[0] + e[0] * k - x0) / self.lp.res).astype(int)
        row = np.round((p[1] + e[1] * k - y0) / self.lp.res).astype(int)
        if not (
            len(k)
            and col.min() >= 0
            and row.min() >= 0
            and col.max() < self.size[0]
            and row.max() < self.size[1]
        ):
            return False  # 지도 밖 = 못 봄
        seen, hit = self.seen[row, col], self.hit[row, col]
        return bool(
            np.all(seen >= self.mp.min_seen) and np.all(hit < self.mp.min_ratio * seen)
        )

    def lines(self, sure=False):
        """Return merged map-frame lines as (theta, d, s0, s1) (sure: from what was seen within the sure range)."""
        off = np.array(
            [self.mp.bounds[0], self.mp.bounds[2] + self.lp.side]
        )  # 격자 원점 차이
        out = []
        for th, d, s0, s1 in fit_lines(self.evidence(sure), self.lp):
            n = np.array([-math.sin(th), math.cos(th)])
            e = np.array([math.cos(th), math.sin(th)])
            out.append((th, d + n @ off, s0 + e @ off, s1 + e @ off))
        return out

    def slots(self):
        """Return SlotRect candidates in the map frame."""
        return find_slots(self.lines(), self.lp)
