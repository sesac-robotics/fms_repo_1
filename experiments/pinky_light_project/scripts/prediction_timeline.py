"""Flat per-frame/per-detection CSVs for computer A, alongside the original annotations."""

import csv
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1]
source = R / 'preview/full_sequence/detections.jsonl'
rows = []
boxes = []
rewritten = []
for line in source.open():
    item = json.loads(line)
    fid = item['frame_index'] + 1
    item.update(frame_id=fid, frame_id_source='original_filename')
    rewritten.append(json.dumps(item))
    detections = item['detections']
    best = max(detections, key=lambda q: q['confidence']) if detections else None
    stale = [q for q in item['unobserved_tracks'] if q['temporal_state'] != 'unknown']
    rows.append(
        {
            'frame_id': fid,
            'timestamp': item['timestamp'],
            'observed_light_state': best['observed_light_state'] if best else 'unknown',
            'temporal_state': best['temporal_state']
            if best
            else stale[0]['temporal_state']
            if len(stale) == 1
            else 'unknown',
            'confidence': best['confidence'] if best else 0.0,
            'visibility': 'detected' if best else 'not_observed',
            'track_id': best['track_id'] if best else '',
        }
    )
    for q in detections:
        x1, y1, x2, y2 = q['box']
        boxes.append(
            {
                'frame_id': fid,
                'timestamp': item['timestamp'],
                'x_min': x1,
                'y_min': y1,
                'x_max': x2,
                'y_max': y2,
                'light_class': q['observed_light_state'],
                'temporal_state': q['temporal_state'],
                'confidence': q['confidence'],
                'track_id': q['track_id'],
                'vehicle_confirmed': q['vehicle_confirmed'],
                'detection_source': q.get('detection_source', 'yolo'),
            }
        )
source.write_text('\n'.join(rewritten) + '\n')
for name, data in [
    ('predicted_light_timeline.csv', rows),
    ('predicted_light_bbox.csv', boxes),
]:
    with (R / 'evaluation' / name).open('w') as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
print('Prediction timeline frames:', len(rows), 'boxes:', len(boxes))
