"""Import the original private capture locally; raw files remain Git-ignored."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from zipfile import ZipFile


def main() -> None:
    """Validate the capture hash and extract only recognized frame basenames."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip_path', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    provenance = json.loads((root / 'manifests/source.json').read_text())
    actual = hashlib.sha256(args.zip_path.read_bytes()).hexdigest()
    if actual != provenance['sha256']:
        raise ValueError('Capture checksum differs from the recorded source')
    output = root / 'raw/frames'
    output.mkdir(parents=True, exist_ok=True)
    count = 0
    with ZipFile(args.zip_path) as archive:
        for entry in archive.infolist():
            name = Path(entry.filename).name
            if not re.fullmatch(r'frame_\d{8}\.jpg', name):
                continue
            payload = archive.read(entry)
            target = output / name
            if target.exists() and target.read_bytes() != payload:
                raise ValueError(f'Existing local frame differs: {name}')
            target.write_bytes(payload)
            count += 1
    if count != provenance['frame_count']:
        raise ValueError(f'Expected {provenance["frame_count"]} frames; got {count}')
    destination = root / 'raw/source.zip'
    if args.zip_path.resolve() != destination.resolve():
        shutil.copy2(args.zip_path, destination)
    print(f'Imported {count} original frames into Git-ignored raw/')


if __name__ == '__main__':
    main()
