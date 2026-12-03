"""Compare four methods; select operating thresholds using validation only."""

import csv
import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / 'temporal'))
from metrics import evaluate, match_frame
from onnx_detector import OnnxDetector
from opencv_baseline import OpenCVBaseline
from photometry import NAMES
from pipeline import LightPipeline

cv2.setNumThreads(2)
METHODS = ['opencv', 'yolo', 'fusion', 'temporal']
manifest = {
    int(q['frame_id']): q
    for q in csv.DictReader((R / 'manifests/split_manifest.csv').open())
}
annotations = {
    int(q['frame_id']): q
    for q in csv.DictReader((R / 'manifests/light_bbox.csv').open())
}
truth = {s: {} for s in ['val', 'test']}
for fid, q in manifest.items():
    if q['split'] in truth and q['selected'] == 'True':
        a = annotations.get(fid)
        truth[q['split']][fid] = (
            [
                {
                    'box': [float(a[k]) for k in ['x_min', 'y_min', 'x_max', 'y_max']],
                    'class_id': NAMES.index(a['light_class']),
                }
            ]
            if a
            else []
        )


class Cached:
    def __init__(self):
        self.items = []

    def predict(self, image):
        return [dict(i) for i in self.items]


cache = Cached()
detector = OnnxDetector(device='cuda', confidence=0.001)
baseline = OpenCVBaseline()
base_predictions = {m: {} for m in METHODS}
temporal_states = {}
timings = {m: [] for m in METHODS}
raw = []
pipes = {
    m: LightPipeline(
        cache, fusion=m in ['fusion', 'temporal'], temporal=m == 'temporal'
    )
    for m in ['fusion', 'temporal']
}
# Iterate all original 15 FPS frames inside each held-out block, not just 5 FPS samples.
selected_ids = [fid for fid, q in manifest.items() if q['split'] in ['val', 'test']]
last_fid = -100
for fid in selected_ids:
    if fid != last_fid + 1:
        pipes = {
            m: LightPipeline(cache, fusion=True, temporal=m == 'temporal')
            for m in ['fusion', 'temporal']
        }
    image = cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))
    timestamp = (fid - 1) / 15
    start = time.perf_counter()
    yp = detector.predict(image)
    yt = time.perf_counter() - start
    start = time.perf_counter()
    bp = baseline.predict(image)
    bt = time.perf_counter() - start
    base_predictions['yolo'][fid] = yp
    base_predictions['opencv'][fid] = bp
    timings['yolo'].append(yt)
    timings['opencv'].append(bt)
    for method in ['fusion', 'temporal']:
        # Same low-score pool for AP; the state machine independently requires
        # confidence >= .45 before a detection can refresh its state.
        cache.items = yp
        start = time.perf_counter()
        result = pipes[method].process(image, timestamp)
        dt = time.perf_counter() - start
        base_predictions[method][fid] = result['detections']
        timings[method].append(yt + dt)
        if method == 'temporal':
            temporal_states[fid] = result
    raw.append(
        {
            'frame_id': fid,
            'timestamp': timestamp,
            'split': manifest[fid]['split'],
            'opencv': bp,
            'yolo': yp,
            'fusion': base_predictions['fusion'][fid],
            'temporal': temporal_states[fid],
        }
    )
    last_fid = fid
with (R / 'evaluation/heldout_predictions.jsonl').open('w') as f:
    for q in raw:
        f.write(json.dumps(q) + '\n')
all_results = {}
thresholds = {}
for method in METHODS:
    candidates = [
        evaluate(truth['val'], base_predictions[method], t)
        for t in [0.15, 0.25, 0.35, 0.5]
    ]
    best = max(candidates, key=lambda m: m['macro_f1'])
    thresholds[method] = best['confidence_threshold']
    result = evaluate(truth['test'], base_predictions[method], thresholds[method])
    result['validation_macro_f1'] = best['macro_f1']
    ms = np.array(timings[method]) * 1000
    result['timing_gpu_or_cpu_baseline'] = {
        'mean_ms': float(ms.mean()),
        'p50_ms': float(np.median(ms)),
        'p95_ms': float(np.quantile(ms, 0.95)),
        'frames_measured': len(ms),
        'includes': 'preprocess/inference/postprocess; excludes image decode and drawing',
        'yolo_provider': detector.session.get_providers(),
        'baseline_device': 'CPU',
    }
    subsets = {}
    for name in ['overexposed', 'small_pixel_target']:
        subset = {}
        for fid, gt in truth['test'].items():
            if not gt:
                continue
            a = annotations[fid]
            box = gt[0]['box']
            small = (
                box[2] - box[0] < 40 or (box[2] - box[0]) * (box[3] - box[1]) < 32**2
            )
            if (a['overexposed'] == 'True') if name == 'overexposed' else small:
                subset[fid] = gt
        subsets[name] = (
            evaluate(subset, base_predictions[method], thresholds[method])
            if subset
            else {'ground_truth_objects': 0, 'status': 'not_measurable'}
        )
    result['subsets'] = subsets
    all_results[method] = result
(R / 'evaluation/comparison.json').write_text(json.dumps(all_results, indent=2) + '\n')
(R / 'evaluation/validation_thresholds.json').write_text(
    json.dumps(thresholds, indent=2) + '\n'
)
# Choose using validation, then speed for an exact F1 tie. Test does not choose the winner.
winner = max(
    METHODS,
    key=lambda m: (
        all_results[m]['validation_macro_f1'],
        -all_results[m]['timing_gpu_or_cpu_baseline']['mean_ms'],
    ),
)
(R / 'evaluation/selected_method.json').write_text(
    json.dumps(
        {
            'method': winner,
            'selection': 'validation macro-F1, lower mean runtime breaks ties',
            'confidence': thresholds[winner],
            'test_not_used_for_selection': True,
        },
        indent=2,
    )
    + '\n'
)
# Failures use held-out ground-truth frames only and keep a complete JSON record.
failures = []
for fid, gt in truth['test'].items():
    pairs = match_frame(gt, base_predictions[winner].get(fid, []), thresholds[winner])
    if any(a != p for a, p, _ in pairs):
        failures.append(
            {
                'frame_id': fid,
                'pairs': [(a, p) for a, p, _ in pairs],
                'ground_truth': gt,
                'predictions': base_predictions[winner].get(fid, []),
            }
        )
        image = cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))
        for g in gt:
            x1, y1, x2, y2 = map(round, g['box'])
            cv2.rectangle(image, (x1, y1), (x2, y2), (255, 180, 0), 2)
        for p in base_predictions[winner].get(fid, []):
            if p['confidence'] < thresholds[winner]:
                continue
            x1, y1, x2, y2 = map(round, p['box'])
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 0, 255), 1)
            cv2.putText(
                image, p['state'], (x1, max(12, y1 - 4)), 0, 0.35, (0, 0, 255), 1
            )
        folder = R / 'evaluation/failures'
        folder.mkdir(exist_ok=True)
        cv2.imwrite(str(folder / f'frame_{fid:08}.jpg'), image)
(R / 'evaluation/failures.json').write_text(json.dumps(failures, indent=2) + '\n')
# State stability is reported with coverage; abstention cannot masquerade as stability.
state_report = {}
for method in METHODS:
    correct = total = covered = flips = stable_pairs = 0
    delays = []
    active = {
        fid: annotations[fid]['light_class']
        for fid in selected_ids
        if fid in annotations and manifest[fid]['split'] == 'test'
    }

    def predicted(fid):
        pp = [
            p
            for p in base_predictions[method].get(fid, [])
            if p['confidence'] >= thresholds[method]
        ]
        if not pp:
            return 'unknown'
        p = max(pp, key=lambda p: p['confidence'])
        return (
            p.get('temporal_state', p['state']) if method == 'temporal' else p['state']
        )

    previous = None
    for fid, state in active.items():
        pred = predicted(fid)
        total += 1
        covered += pred != 'unknown'
        correct += pred == state
        if previous:
            prev, old = previous
            if fid - prev <= 3:
                if state == old:
                    stable_pairs += 1
                    flips += predicted(prev) != pred
                else:
                    for candidate in range(fid, min(fid + 31, 4456)):
                        if candidate not in active or active[candidate] != state:
                            break
                        if predicted(candidate) == state:
                            delays.append((candidate - fid) / 15)
                            break
        previous = (fid, state)
    state_report[method] = {
        'labelled_test_15fps_frames': total,
        'state_accuracy': correct / max(total, 1),
        'state_coverage': covered / max(total, 1),
        'spurious_change_pairs': flips,
        'constant_ground_truth_pairs': stable_pairs,
        'spurious_change_rate': flips / max(stable_pairs, 1),
        'matched_switch_events': len(delays),
        'switch_delay_s': delays,
        'mean_switch_delay_s': float(np.mean(delays)) if delays else None,
        'reference': 'automatic annotations, not controller logs; timestamps reconstructed',
    }
(R / 'evaluation/temporal_metrics.json').write_text(
    json.dumps(state_report, indent=2) + '\n'
)
print(
    json.dumps(
        {
            'selected': winner,
            'comparison': {
                m: {
                    k: v
                    for k, v in r.items()
                    if k in ['macro_f1', 'mAP50', 'mAP50_95', 'validation_macro_f1']
                }
                for m, r in all_results.items()
            },
        },
        indent=2,
    )
)
