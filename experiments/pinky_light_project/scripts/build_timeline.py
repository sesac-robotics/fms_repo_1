import csv
import json
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R / 'temporal'))
from light_state_machine import LightStateMachine

machine = LightStateMachine()
rows = []
for q in csv.DictReader((R / 'manifests/frame_inventory.csv').open()):
    state = machine.update(
        float(q['timestamp']),
        q['observed_light_state'],
        float(q['confidence']),
        q['visibility'] == 'visible',
    )
    rows.append(dict(q, temporal_state=state))
with (R / 'manifests/light_timeline.csv').open('w') as f:
    w = csv.DictWriter(
        f,
        fieldnames=[
            'frame_id',
            'timestamp',
            'observed_light_state',
            'temporal_state',
            'confidence',
            'visibility',
        ],
    )
    w.writeheader()
    w.writerows(rows)
intervals = []
for q in rows:
    if not intervals or q['observed_light_state'] != intervals[-1]['state']:
        intervals.append(
            {
                'start_frame': int(q['frame_id']),
                'end_frame': int(q['frame_id']),
                'start_time_s': float(q['timestamp']),
                'end_time_s': float(q['timestamp']),
                'state': q['observed_light_state'],
                'frames': 1,
            }
        )
    else:
        intervals[-1]['end_frame'] = int(q['frame_id'])
        intervals[-1]['end_time_s'] = float(q['timestamp'])
        intervals[-1]['frames'] += 1
with (R / 'manifests/state_intervals.csv').open('w') as f:
    w = csv.DictWriter(f, fieldnames=list(intervals[0]))
    w.writeheader()
    w.writerows(intervals)
(R / 'evaluation/temporal_config.json').write_text(
    json.dumps(
        {
            'confirm_s': 0.1,
            'expiry_s': 0.6,
            'allow_blink_hold': False,
            'reason': 'no verified repeated blink cycle in the conservatively labelled intervals; no synthetic blinking created',
            'timestamp_source': '(frame_id-1)/15, reconstructed rather than hardware timestamps',
        },
        indent=2,
    )
    + '\n'
)
