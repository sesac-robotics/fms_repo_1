#!/usr/bin/env python3
"""Re-run AMoDE localization on stored MuJoCo sensor data and score against ground truth."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
from time import perf_counter
from xml.etree import ElementTree

import cv2
import numpy as np
import yaml

from amode_sim.global_paint_pose import GlobalPaintPose
from amode_sim.road_image_localisation import RoadImageAlignment
from amode_sim.scene import MapGeometry
from amode_sim.visual_goal_navigation import CameraWheelLocalisation
from autodrive_vision.aruco_map_pose import Calibration
from autodrive_vision.visual_map_pose import VisualMapPose


def image_at(path):
    image = cv2.imread(str(path))
    if image is None:
        raise FileNotFoundError(path)
    return image


def alignment_at(path, scene_camera, geometry, calibration):
    board = image_at(path)
    height = float(scene_camera.attrib['pos'].split()[2])
    fovy_rad = math.radians(float(scene_camera.attrib['fovy']))
    scale = board.shape[0] / (2 * height * math.tan(fovy_rad / 2))
    return RoadImageAlignment(board, [geometry.width / 2, geometry.height / 2], scale, calibration), board


def score(pose, truth):
    if pose is None:
        return {'pose': None, 'position_error_cm': None, 'heading_error_deg': None, 'outcome': 'withheld'}
    x, y, yaw = map(float, pose)
    error = 100 * math.dist((x, y), truth[:2])
    heading = math.degrees(abs(math.remainder(yaw - truth[2], math.tau)))
    return {'pose': [x, y, yaw], 'position_error_cm': error, 'heading_error_deg': heading,
            'outcome': 'correct' if error <= 3 and heading <= 5 else 'incorrect'}


def summarize(rows):
    counts = Counter(row['outcome'] for row in rows)
    localized = [row for row in rows if row['outcome'] != 'withheld']
    total = len(rows)
    correct = counts['correct']

    def percentile(field):
        values = [row[field] for row in localized]
        return {f'p{p}': float(np.percentile(values, p)) for p in (50, 95, 100)} if values else None

    return {'total': total, 'correct': correct, 'incorrect': counts['incorrect'],
            'withheld': counts['withheld'], 'coverage_pct': 100 * len(localized) / total,
            'correct_of_all_pct': 100 * correct / total,
            'correct_when_reported_pct': 100 * correct / len(localized) if localized else None,
            'position_error_cm': percentile('position_error_cm'), 'heading_error_deg': percentile('heading_error_deg'),
            'thresholds_of_all_pct': {
                f'{cm}cm_5deg': 100 * sum(row['position_error_cm'] <= cm and row['heading_error_deg'] <= 5
                                         for row in localized) / total for cm in (1, 2, 3, 5)
            }}


def save_rows(path, rows):
    with path.open('w') as output:
        for row in rows:
            output.write(json.dumps(row) + '\n')


def tracking(fixtures, out, geometry, scene_camera):
    source = fixtures / 'tracking'
    atlas = VisualMapPose(fixtures / 'atlas/course.yaml', geometry.id, (geometry.width, geometry.height))
    alignment, _ = alignment_at(source / 'localisation_colour_map.png', scene_camera, geometry, atlas.calibration)
    estimator = CameraWheelLocalisation(atlas, alignment)
    capture = cv2.VideoCapture(str(source / 'camera_lossless.mkv'))
    rows = []
    try:
        with (source / 'observations.jsonl').open() as records:
            for index, line in enumerate(records, 1):
                event = json.loads(line)
                ok, frame = capture.read()
                if not ok:
                    raise ValueError('Missing camera frame for an odometry sample')
                estimate, _ = estimator.sample(frame, np.asarray(event['wheel_odom'], float), event['stamp_ns'] / 1e9)
                # Ground truth is read only to score the already-produced estimate.
                truth = event['truth']
                rows.append({'frame': index, 'mission': event['mission'], 't_s': event['t_s'],
                             'mode': estimate['mode'], 'truth_for_scoring_only': truth,
                             **score(estimate['pose'], truth)})
                if index % 250 == 0:
                    print(f'Replayed {index} camera and wheel samples', flush=True)
        if capture.read()[0]:
            raise ValueError('Extra camera frames without wheel samples')
    finally:
        capture.release()
    save_rows(out / 'tracking_frames.jsonl', rows)
    return summarize(rows) | {
        'input': 'Saved MuJoCo camera frames and synchronized wheel odometry, using the registered map atlas',
        'atlas_references': len(atlas.refs), 'modes': dict(Counter(row['mode'] for row in rows)),
        'missions': {str(m): summarize([row for row in rows if row['mission'] == m])
                     for m in sorted({row['mission'] for row in rows})},
    }


def cold_start(fixtures, out, scene_camera):
    atlas = yaml.safe_load((fixtures / 'atlas/course.yaml').read_text())
    calibration = Calibration.from_config(atlas['camera'])
    results = {}
    all_rows = []
    for name in ('base', 'offset', 'opposing'):
        folder = fixtures / 'cold' / name
        geometry = MapGeometry(folder / 'routes.yaml')
        alignment, board = alignment_at(folder / 'localisation_colour_map.png', scene_camera, geometry, calibration)
        matcher = GlobalPaintPose(alignment, geometry, board)
        rows = []
        previous = json.loads((folder / 'summary.json').read_text())
        for saved in previous['results']:
            frame = image_at(folder / (saved['name'] + '.jpg'))
            matcher.reset()
            # This archived stationary test stores one image per position. Replay
            # that image for the normal three-confirmation protocol.
            for stamp in (1., 1.1, 1.2):
                estimate, _ = matcher.observe(frame, stamp)
            truth = saved['truth_evaluation_only']
            rows.append({'group': name, 'sample': saved['name'], 'state': estimate['state'],
                         'truth_for_scoring_only': truth, **score(estimate['pose'], truth)})
        matcher.reset()
        blank, _ = matcher.observe(np.zeros_like(frame), 1.)
        assert blank['pose'] is None
        results[name] = summarize(rows)
        all_rows.extend(rows)
        print(f'Replayed {len(rows)} stationary {name} poses', flush=True)
    save_rows(out / 'cold_start_samples.jsonl', all_rows)
    return summarize(all_rows) | {
        'input': 'Previously captured stationary MuJoCo JPEGs, no initial pose and no wheel odometry',
        'confirmations': 'Three repeats of each archived image',
        'blank_rejected': True, 'groups': results,
        'states': dict(Counter(row['state'] for row in all_rows)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures', type=Path, default=Path('/fixtures'))
    parser.add_argument('--out', type=Path, default=Path('/results'))
    parser.add_argument('--mode', choices=('tracking', 'cold_start', 'all'), default='all')
    args = parser.parse_args()
    cv2.setNumThreads(2)
    args.out.mkdir(parents=True, exist_ok=True)
    xml = ElementTree.parse(args.fixtures / 'scene.xml')
    scene_camera = xml.find(".//camera[@name='map_preview']")
    if scene_camera is None:
        raise ValueError('Map camera was not found in the MuJoCo scene')
    start = perf_counter()
    if args.mode in ('tracking', 'all'):
        geom = MapGeometry(args.fixtures / 'map.yaml')
        result = tracking(args.fixtures, args.out, geom, scene_camera)
        (args.out / 'tracking_summary.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
    if args.mode in ('cold_start', 'all'):
        result = cold_start(args.fixtures, args.out, scene_camera)
        (args.out / 'cold_start_summary.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result, indent=2))
    print(f'Elapsed {perf_counter() - start:.2f} s')


if __name__ == '__main__':
    main()
