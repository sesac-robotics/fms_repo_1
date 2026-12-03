"""Reviewed strip seeds, bounded optical-flow propagation, and conservative labels."""

import csv
import json
from pathlib import Path

import cv2
import numpy as np

cv2.setNumThreads(2)
R = Path(__file__).resolve().parents[1]
NAMES = ['red_light', 'light_off', 'left_yellow', 'right_yellow']
PROPOSALS = {
    int(q['frame_id']): q
    for q in csv.DictReader((R / 'manifests/strip_proposals.csv').open())
}
BRIGHT = {
    int(q['frame_id']): q
    for q in csv.DictReader((R / 'manifests/proposals.csv').open())
}
for fid in [1, 31, 61, 91]:
    q = BRIGHT[fid]
    x, y, w, h = [int(q[k]) for k in ['x', 'y', 'w', 'h']]
    PROPOSALS[fid].update(
        x_min=str(x - 2), y_min=str(y - 2), x_max=str(x + w + 2), y_max=str(y + h + 2)
    )
# Keyframes checked against contact sheets and full-resolution details by the assistant.
REVIEWED = [
    1,
    31,
    61,
    91,
    541,
    571,
    601,
    631,
    1141,
    1171,
    1201,
    1381,
    1621,
    1651,
    1681,
    1711,
    1741,
    1771,
    1801,
    1921,
    1951,
    2011,
    2041,
    2131,
    2161,
    2191,
    2221,
    2251,
    2371,
    2401,
    2581,
    2611,
    2641,
    2791,
    2851,
    2881,
    3151,
    3181,
    3241,
    3481,
    3511,
    3541,
    3751,
    3781,
    4291,
    4321,
    4351,
    4381,
]
NEGATIVE = [(180, 425), (780, 1035), (1470, 1550), (3855, 4215)]
OFF_EPISODES = [
    (2055, 2290),
    (3768, 3820),
]  # visible gray housing confirmed, not inferred from absence


def load(fid):
    return cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))


def bbox(fid):
    q = PROPOSALS.get(fid, {})
    return (
        np.array([int(q[k]) for k in ['x_min', 'y_min', 'x_max', 'y_max']], float)
        if q.get('x_min')
        else None
    )


def refine(im, box):
    x1, y1, x2, y2 = np.rint(box).astype(int)
    x1 = max(0, x1)
    y1 = max(0, y1)
    x2 = min(640, x2)
    y2 = min(480, y2)
    patch = im[y1:y2, x1:x2]
    if patch.size == 0:
        return box
    h, s, v = cv2.split(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV))
    red = ((h < 12) | (h > 170)) & (s > 90) & (v > 120)
    if red.mean() > 0.08:
        yy, xx = np.where(red)
        return np.array(
            [
                max(x1, x1 + int(np.quantile(xx, 0.02)) - 2),
                max(y1, y1 + int(np.quantile(yy, 0.02)) - 2),
                min(x2, x1 + int(np.quantile(xx, 0.98)) + 3),
                min(y2, y1 + int(np.quantile(yy, 0.98)) + 3),
            ],
            float,
        )
    eligible = (
        ((s < 110) & (v > 90))
        | (((h < 12) | (h > 170)) & (s > 85) & (v > 110))
        | ((h > 12) & (h < 48) & (v > 150))
    )
    profile = eligible.mean(1)
    active = profile > max(0.35, profile.max() * 0.63)
    if not active.any():
        return box
    peak = int(np.argmax(profile))
    lo = peak
    hi = peak
    while lo > 0 and active[lo - 1]:
        lo -= 1
    while hi + 1 < len(active) and active[hi + 1]:
        hi += 1
    if hi - lo >= 3:
        y1, y2 = max(y1, y1 + lo - 1), min(y2, y1 + hi - lo + 3)
    return np.array([x1, y1, x2, y2], float)


def classify(im, box, fid):
    x1, y1, x2, y2 = np.rint(box).astype(int)
    patch = im[y1 + 1 : y2 - 1, x1 + 1 : x2 - 1]
    if patch.size == 0:
        return 'unknown', 0.0, False
    h, s, v = cv2.split(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV))
    b, g, r = cv2.split(patch)
    red = ((h < 12) | (h > 170)) & (s > 90) & (v > 120)
    fraction = float(red.mean())
    over = float((v >= 248).mean()) > 0.15
    if fraction > 0.08:
        return 'red_light', min(0.98, 0.78 + fraction * 0.2), over
    width = v.shape[1]
    left = v[:, : width // 2].mean()
    right = v[:, width // 2 :].mean()
    diff = float(left - right)
    if (
        np.quantile(v, 0.85) > 210
        and abs(diff) > 30
        and (box[2] - box[0]) / (box[3] - box[1]) >= 2.7
    ):
        return (
            'left_yellow' if diff > 0 else 'right_yellow',
            min(0.96, 0.68 + abs(diff) / 260),
            over,
        )
    if (
        any(a <= fid <= b for a, b in OFF_EPISODES)
        and np.quantile(v, 0.95) < 200
        and fraction < 0.04
    ):
        return 'light_off', 0.90, False
    return 'unknown', 0.2, over


def flow(previous, current, box):
    gray0 = cv2.cvtColor(previous, cv2.COLOR_BGR2GRAY)
    gray1 = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY)
    x1, y1, x2, y2 = np.rint(box).astype(int)
    mask = np.zeros_like(gray0)
    mask[max(0, y1 - 7) : min(480, y2 + 7), max(0, x1 - 7) : min(640, x2 + 7)] = 255
    points = cv2.goodFeaturesToTrack(gray0, 60, 0.015, 3, mask=mask)
    if points is None or len(points) < 4:
        return None, 0.0
    nxt, st, _ = cv2.calcOpticalFlowPyrLK(
        gray0, gray1, points, None, winSize=(21, 21), maxLevel=3
    )
    back, st2, _ = cv2.calcOpticalFlowPyrLK(
        gray1, gray0, nxt, None, winSize=(21, 21), maxLevel=3
    )
    valid = (
        (st[:, 0] > 0)
        & (st2[:, 0] > 0)
        & (np.linalg.norm(back - points, axis=2)[:, 0] < 1.2)
    )
    if valid.sum() < 4:
        return None, 0.0
    matrix, inliers = cv2.estimateAffinePartial2D(
        points[valid], nxt[valid], method=cv2.RANSAC, ransacReprojThreshold=2
    )
    if matrix is None:
        return None, 0.0
    scale = np.linalg.norm(matrix[:, :2], axis=0).mean()
    if not 0.8 < scale < 1.25:
        return None, 0.0
    corners = (
        np.array([[x1, y1, 1], [x2, y1, 1], [x2, y2, 1], [x1, y2, 1]], float) @ matrix.T
    )
    new = np.r_[corners.min(0), corners.max(0)]
    return new, float(valid.mean())


def iou(a, b):
    inter = np.maximum(0, np.minimum(a[2:], b[2:]) - np.maximum(a[:2], b[:2])).prod()
    return inter / (
        np.maximum(0, a[2:] - a[:2]).prod()
        + np.maximum(0, b[2:] - b[:2]).prod()
        - inter
        + 1e-6
    )


annotations = {}
seeds = []
for fid in REVIEWED:
    im = load(fid)
    box = refine(im, bbox(fid))
    state, conf, over = classify(im, box, fid)
    if state == 'unknown':
        continue
    seeds.append(
        dict(
            frame_id=fid,
            box=box.tolist(),
            light_class=state,
            source='assistant_visual_review',
        )
    )
    for direction in [-1, 1]:
        previous = im
        lastbox = box.copy()
        for offset in range(0, 31):
            idx = fid + direction * offset
            if not 1 <= idx <= 4455:
                break
            current = load(idx)
            if offset:
                predicted, quality = flow(previous, current, lastbox)
                if predicted is None:
                    break
                candidate = bbox(idx)
                if candidate is not None:
                    candidate = refine(current, candidate)
                    if iou(candidate, predicted) > 0.48:
                        predicted = candidate
                if iou(predicted, box) < 0.1 and offset < 3:
                    break
                lastbox = predicted
            w, h = lastbox[2:] - lastbox[:2]
            if not 1.8 < w / h < 7.5 or w < 14 or h < 5:
                break
            observed, confidence, overexposed = classify(current, lastbox, idx)
            if observed != 'unknown':
                confidence *= 1.0 - 0.003 * offset
                if (
                    idx not in annotations
                    or confidence > annotations[idx]['confidence']
                ):
                    annotations[idx] = {
                        'frame_id': idx,
                        'x_min': round(lastbox[0], 1),
                        'y_min': round(lastbox[1], 1),
                        'x_max': round(lastbox[2], 1),
                        'y_max': round(lastbox[3], 1),
                        'light_class': observed,
                        'confidence': round(confidence, 4),
                        'annotation_source': 'reviewed_seed'
                        if offset == 0
                        else 'opencv_lk_forward_backward',
                        'review_status': 'assistant_visual_review'
                        if offset == 0
                        else 'auto_propagated',
                        'overexposed': overexposed,
                        'seed_frame_id': fid,
                    }
            previous = current
# Write rows for every frame; an unlabelled frame is not automatically a negative.
fields = [
    'frame_id',
    'x_min',
    'y_min',
    'x_max',
    'y_max',
    'light_class',
    'confidence',
    'annotation_source',
    'review_status',
    'overexposed',
    'seed_frame_id',
]
with (R / 'manifests/light_bbox.csv').open('w') as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(annotations[k] for k in sorted(annotations))
(R / 'manifests/reviewed_seeds.json').write_text(json.dumps(seeds, indent=2) + '\n')
with (R / 'manifests/frame_inventory.csv').open('w') as f:
    w = csv.DictWriter(
        f,
        fieldnames=[
            'frame_id',
            'timestamp',
            'visibility',
            'observed_light_state',
            'confidence',
        ],
    )
    w.writeheader()
    for fid in range(1, 4456):
        a = annotations.get(fid)
        negative = any(lo <= fid <= hi for lo, hi in NEGATIVE)
        w.writerow(
            dict(
                frame_id=fid,
                timestamp=round((fid - 1) / 15, 6),
                visibility='visible'
                if a
                else 'not_visible'
                if negative
                else 'unresolved',
                observed_light_state=a['light_class']
                if a
                else 'no_tail'
                if negative
                else 'unknown',
                confidence=a['confidence'] if a else 0.9 if negative else 0,
            )
        )
print('seeds', len(seeds), 'annotations', len(annotations))
from collections import Counter

print(Counter(a['light_class'] for a in annotations.values()))
# Review tiles always include the entire annotated strip and local housing.
ids = sorted(annotations)[::12]
for page in range((len(ids) + 47) // 48):
    canvas = np.full((6 * 100, 8 * 190, 3), 30, np.uint8)
    for j, fid in enumerate(ids[page * 48 : (page + 1) * 48]):
        a = annotations[fid]
        im = load(fid)
        box = np.array([a[k] for k in ['x_min', 'y_min', 'x_max', 'y_max']])
        x1, y1, x2, y2 = np.rint(box).astype(int)
        cv2.rectangle(im, (x1, y1), (x2, y2), (0, 255, 0), 1)
        pad = max(8, (x2 - x1) // 5)
        crop = im[max(0, y1 - pad) : y2 + pad, max(0, x1 - pad) : x2 + pad]
        scale = min(185 / crop.shape[1], 75 / crop.shape[0])
        crop = cv2.resize(crop, None, fx=scale, fy=scale)
        xx = j % 8 * 190
        yy = j // 8 * 100
        canvas[yy : yy + crop.shape[0], xx : xx + crop.shape[1]] = crop
        cv2.putText(
            canvas,
            f'{fid} {a["light_class"]}',
            (xx + 2, yy + 94),
            0,
            0.36,
            (0, 255, 255),
            1,
        )
    cv2.imwrite(str(R / f'preview/annotations_{page}.jpg'), canvas)
