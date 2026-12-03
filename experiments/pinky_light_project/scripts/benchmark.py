"""Synchronized ORT provider benchmarks, clean-runtime smoke, and synthetic occlusion stress."""

import csv
import json
import time
from pathlib import Path

import cv2
import numpy as np
from metrics import evaluate
from onnx_detector import OnnxDetector
from photometry import NAMES

R = Path(__file__).resolve().parents[1]
cv2.setNumThreads(2)
rows = list(csv.DictReader((R / 'manifests/split_manifest.csv').open()))
ids = [
    int(q['frame_id']) for q in rows if q['split'] == 'test' and q['selected'] == 'True'
]
images = [cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg')) for fid in ids[:30]]
records = {}
runners = {}
for device in ['cpu', 'cuda']:
    try:
        detector = OnnxDetector(device=device)
    except Exception as error:
        records[device] = {'status': 'unavailable', 'error': str(error)}
        continue
    for image in images[:10]:
        detector.predict(image)
    durations = []
    for i in range(100):
        start = time.perf_counter()
        detector.predict(images[i % len(images)])
        durations.append((time.perf_counter() - start) * 1000)
    records[device] = {
        'provider': detector.session.get_providers(),
        'samples': len(durations),
        'mean_ms': float(np.mean(durations)),
        'p50_ms': float(np.median(durations)),
        'p95_ms': float(np.quantile(durations, 0.95)),
        'fps_from_mean': 1000 / float(np.mean(durations)),
        'input': '1x3x640x640 FP32',
        'scope': 'preprocess + blocking session.run + postprocess, excluding disk IO/drawing',
    }
    runners[device] = detector
runner = runners.get('cuda', runners['cpu'])
annotations = {
    int(q['frame_id']): q
    for q in csv.DictReader((R / 'manifests/light_bbox.csv').open())
}
truth = {}
predictions = {}
stress_dir = R / 'evaluation/body_occlusion_stress'
stress_dir.mkdir(exist_ok=True)
for fid in ids:
    if fid not in annotations:
        continue
    a = annotations[fid]
    box = [float(a[k]) for k in ['x_min', 'y_min', 'x_max', 'y_max']]
    image = cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))
    x1, y1, x2, y2 = np.rint(box).astype(int)
    pad = 6
    canvas = np.zeros_like(image)
    canvas[max(0, y1 - pad) : y2 + pad, max(0, x1 - pad) : x2 + pad] = image[
        max(0, y1 - pad) : y2 + pad, max(0, x1 - pad) : x2 + pad
    ]
    predictions[fid] = runner.predict(canvas)
    truth[fid] = [{'box': box, 'class_id': NAMES.index(a['light_class'])}]
    cv2.imwrite(str(stress_dir / f'frame_{fid:08}.jpg'), canvas)
records['body_occlusion_stress'] = {
    'synthetic': True,
    'procedure': 'zero all pixels outside tail bbox plus six-pixel margin; no images added to training',
    'metrics': evaluate(truth, predictions, 0.25),
}
(R / 'evaluation/benchmark.json').write_text(json.dumps(records, indent=2) + '\n')
print(json.dumps(records, indent=2))
