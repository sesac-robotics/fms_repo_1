"""Audit source inventory, labels, split isolation and review coverage."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

R = Path(__file__).resolve().parents[1]
original = json.loads((R / 'manifests/source.json').read_text())
source = Path(original['source_zip'])
assert hashlib.sha256(source.read_bytes()).hexdigest() == original['sha256']
shapes = Counter()
hashes = defaultdict(list)
manifest = list(csv.DictReader((R / 'manifests/split_manifest.csv').open()))
for p in sorted((R / 'raw/frames').glob('*.jpg')):
    with Image.open(p) as im:
        shapes[str(im.size)] += 1
selected = {int(q['frame_id']): q for q in manifest if q['selected'] == 'True'}
for fid, q in selected.items():
    p = R / f'dataset/images/{q["split"]}/frame_{fid:08}.jpg'
    assert p.exists()
    hashes[hashlib.sha256(p.read_bytes()).hexdigest()].append((fid, q['split']))
    labels = (R / f'dataset/labels/{q["split"]}/frame_{fid:08}.txt').read_text().strip()
    if labels:
        fields = labels.split()
        assert len(fields) == 5 and int(fields[0]) in range(4)
        cx, cy, w, h = map(float, fields[1:])
        assert (
            0 < w <= 1
            and 0 < h <= 1
            and 0 <= cx - w / 2 <= cx + w / 2 <= 1
            and 0 <= cy - h / 2 <= cy + h / 2 <= 1
        )
cross = [v for v in hashes.values() if len({s for f, s in v}) > 1]
assert not cross, 'Exact duplicate content across split boundaries'
nearest = min(
    abs(a - b)
    for a in selected
    for b in selected
    if a != b and selected[a]['split'] != selected[b]['split']
)
record = {
    'zip_unmodified': True,
    'raw_image_dimensions': dict(shapes),
    'all_label_boxes_valid': True,
    'selected_count': len(selected),
    'exact_duplicate_groups_cross_split': cross,
    'minimum_frame_gap_between_different_splits': nearest,
    'minimum_derived_time_gap_s': nearest / 15,
    'review_status_counts': dict(Counter(q['annotation_review'] for q in manifest)),
    'human_independent_ground_truth': False,
}
(R / 'evaluation/dataset_audit.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps(record, indent=2))
review = R / 'review'
items = []
for p in sorted(review.glob('*.jpg')):
    items.append(
        f'<a href="{p.name}"><figure><img loading="lazy" src="{p.name}" width="240"><figcaption>{p.stem}</figcaption></figure></a>'
    )
(review / 'index.html').write_text(
    '<!doctype html><html lang="zh"><meta charset="utf-8"><title>待复核帧</title><style>body{font:16px sans-serif;background:#222;color:white}main{display:flex;flex-wrap:wrap}a{color:#ddd}figure{margin:8px}</style><h1>待复核帧抽样（完整列表见 uncertain_frames.csv）</h1><p>这些图像未强行标为关灯或无目标。点击查看原尺寸。</p><main>'
    + ''.join(items)
    + '</main></html>'
)
