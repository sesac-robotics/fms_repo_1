"""Verify the curated dataset, portable model files, and snapshot checksums."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path


def main() -> None:
    """Raise on missing data, invalid labels, split leakage, or changed files."""
    root = Path(__file__).resolve().parents[1]
    manifest = list(csv.DictReader((root / 'manifests/split_manifest.csv').open()))
    selected = {int(q['frame_id']): q for q in manifest if q['selected'] == 'True'}
    summary = json.loads((root / 'evaluation/dataset_summary.json').read_text())
    counts = Counter()
    seen: set[int] = set()
    for image in (root / 'dataset/images').glob('*/*.jpg'):
        frame = int(image.stem.split('_')[-1])
        split = image.parent.name
        if frame in seen or frame not in selected:
            raise ValueError(f'Duplicate or unlisted frame: {image.name}')
        seen.add(frame)
        if selected[frame]['split'] != split:
            raise ValueError(f'Incorrect split: {image.name}')
        label = root / 'dataset/labels' / split / (image.stem + '.txt')
        text = label.read_text().strip()
        if selected[frame]['light_class'] == 'no_tail':
            if text:
                raise ValueError(f'Negative image has a target: {image.name}')
        else:
            fields = text.split()
            if len(fields) != 5 or int(fields[0]) not in range(4):
                raise ValueError(f'Invalid label: {label.name}')
            cx, cy, width, height = map(float, fields[1:])
            if not (0 < width <= 1 and 0 < height <= 1):
                raise ValueError(f'Invalid dimensions: {label.name}')
            if not (0 <= cx - width / 2 <= cx + width / 2 <= 1):
                raise ValueError(f'Invalid horizontal bounds: {label.name}')
            if not (0 <= cy - height / 2 <= cy + height / 2 <= 1):
                raise ValueError(f'Invalid vertical bounds: {label.name}')
        counts[split] += 1
    if seen != set(selected) or dict(counts) != summary['selected']:
        raise ValueError('Dataset differs from the frozen selected manifest')
    for name in ['pinky_light.pt', 'pinky_light.onnx']:
        if (root / 'models' / name).stat().st_size < 1_000_000:
            raise ValueError(f'Model missing or an unresolved LFS pointer: {name}')
    checksum_file = root / 'SHA256SUMS'
    checked = 0
    if checksum_file.exists():
        for row in checksum_file.read_text().splitlines():
            digest, relative = row.split('  ', 1)
            path = (root / relative).resolve()
            if not path.is_relative_to(root):
                raise ValueError('Checksum path escapes the project')
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(f'Checksum mismatch: {relative}')
            checked += 1
    print(
        json.dumps(
            {
                'passed': True,
                'selected_images': len(seen),
                'splits': dict(counts),
                'checksum_files_checked': checked,
            },
            indent=2,
        )
    )


if __name__ == '__main__':
    main()
