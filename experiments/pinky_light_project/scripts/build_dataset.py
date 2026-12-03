"""Time-block split, boundary embargo, conservative deduplication, YOLO export."""

import csv
import json
import os
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

R = Path(__file__).resolve().parents[1]
NAMES = ['red_light', 'light_off', 'left_yellow', 'right_yellow']
for directory in ['dataset/images', 'dataset/labels']:
    for old in (R / directory).glob('*/*'):
        if old.suffix in ['.jpg', '.txt']:
            old.unlink()
annotations = {
    int(q['frame_id']): q
    for q in csv.DictReader((R / 'manifests/light_bbox.csv').open())
}
frames = list(csv.DictReader((R / 'manifests/frame_inventory.csv').open()))
# 30 contiguous 150-frame blocks: nominal 70/20/10 before exclusions.
TEST = {23, 25, 28}
VAL = {0, 2, 8, 11, 15, 17}


def split(fid):
    block = (fid - 1) // 150
    if 2200 <= fid <= 2400:
        return 'val'
    return 'test' if block in TEST else 'val' if block in VAL else 'train'


BOUNDARIES = [fid for fid in range(2, 4456) if split(fid) != split(fid - 1)]
# No shared external manifest was present. All split decisions precede training.
manifest = []
selected = {s: [] for s in ['train', 'val', 'test']}
last = {}
counts = {s: Counter() for s in selected}
last_state = None
for row in frames:
    fid = int(row['frame_id'])
    a = annotations.get(fid)
    s = split(fid)
    state = row['observed_light_state']
    reason = 'not_selected_15fps'
    boundary = min([abs(fid - b) for b in BOUNDARIES] or [9999])
    eligible = a is not None or state == 'no_tail'
    choose = fid % 3 == 1
    transition = state != last_state and a is not None
    if transition:
        choose = True
    last_state = state
    if not eligible:
        reason = 'unresolved_review'
    elif boundary < 15:
        reason = 'temporal_embargo_1s_each_side'
    elif choose:
        raw = R / f'raw/frames/frame_{fid:08}.jpg'
        im = cv2.imread(str(raw))
        gray = cv2.resize(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (64, 48))
        signature = cv2.resize(gray, (9, 8))
        dh = (signature[:, 1:] > signature[:, :-1]).reshape(-1)
        prev = last.get((s, state))
        duplicate = (
            prev is not None
            and np.count_nonzero(dh != prev[0]) <= 1
            and np.mean(cv2.absdiff(gray, prev[1])) < 0.75
        )
        if duplicate and not transition:
            reason = 'near_duplicate'
        else:
            reason = 'selected_transition' if transition else 'selected_5fps'
            last[s, state] = (dh, gray)
            image = R / f'dataset/images/{s}' / raw.name
            image.parent.mkdir(parents=True, exist_ok=True)
            if not image.exists():
                os.link(raw, image)
            label = R / f'dataset/labels/{s}' / (raw.stem + '.txt')
            label.parent.mkdir(parents=True, exist_ok=True)
            text = ''
            if a:
                x1, y1, x2, y2 = [
                    float(a[k]) for k in ['x_min', 'y_min', 'x_max', 'y_max']
                ]
                text = f'{NAMES.index(state)} {(x1 + x2) / 1280:.7f} {(y1 + y2) / 960:.7f} {(x2 - x1) / 640:.7f} {(y2 - y1) / 480:.7f}\n'
            label.write_text(text)
            selected[s].append(image)
            counts[s][state] += 1
    manifest.append(
        {
            'frame_id': fid,
            'timestamp': row['timestamp'],
            'sequence': 'e039_15fps_20261203_160626',
            'temporal_block': (fid - 1) // 150,
            'split': s,
            'selected': reason.startswith('selected'),
            'selection_reason': reason,
            'light_class': state,
            'annotation_review': a['review_status']
            if a
            else 'visual_orientation_negative'
            if state == 'no_tail'
            else 'needs_review',
        }
    )
fields = list(manifest[0])
with (R / 'manifests/split_manifest.csv').open('w') as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(manifest)
for s, paths in selected.items():
    (R / f'dataset/{s}.txt').write_text(
        '\n'.join(str(p.relative_to(R / 'dataset')) for p in paths) + '\n'
    )
# YAML relative to the dataset path is portable; runtime script resolves the root.
(R / 'dataset/data.yaml').write_text(
    'train: images/train\nval: images/val\ntest: images/test\nnames:\n'
    + ''.join(f'  {i}: {n}\n' for i, n in enumerate(NAMES))
)
summary = {
    'nominal_frame_split': {'train': 0.7, 'val': 0.2, 'test': 0.1},
    'block_size_frames': 150,
    'embargo_frames_each_side': 15,
    'counts': {s: dict(c) for s, c in counts.items()},
    'selected': {s: len(v) for s, v in selected.items()},
    'selection_reasons': dict(Counter(q['selection_reason'] for q in manifest)),
    'evaluation_scope': 'same-source video internal test; automatic labels, assistant-reviewed seeds; no independent human-labelled scenario',
    'source_manifest_from_computer_a': False,
    'class_balance_adjustment': 'off episode train/val boundary moved to frame 2200; temporal embargo retained; split frozen before final training',
}
(R / 'evaluation/dataset_summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary, indent=2))
with (R / 'review/uncertain_frames.csv').open('w') as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(q for q in manifest if q['selection_reason'] == 'unresolved_review')
# Physical review links preserve bytes without duplicating originals.
for q in manifest:
    if q['selection_reason'] == 'unresolved_review' and q['frame_id'] % 15 == 1:
        src = R / f'raw/frames/frame_{q["frame_id"]:08}.jpg'
        dst = R / 'review' / src.name
        if not dst.exists():
            os.link(src, dst)
