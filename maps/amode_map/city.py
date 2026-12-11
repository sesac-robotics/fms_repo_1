"""Generate FMS floor markings or a shared Android and Admin Web overview."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from amode_map.city_art import Artwork, drawable, svg
from amode_map.city_landmarks import landmarks
from amode_map.city_roads import crossings, streets
from amode_map.export import to_dict
from amode_map.overview import metadata, overview


def layers(*, cargo: bool = False) -> dict[str, Artwork]:
    """Build switchable layers. Set cargo only during the unloading manoeuvre."""
    return {'road': streets(cargo), 'props': landmarks(), 'zones': crossings()}


def mobile(assets: Path, resources: Path) -> None:
    """Write compact marker metadata, logos and one street view to Gradle outputs."""
    assets.mkdir(parents=True, exist_ok=True)
    document = to_dict()
    (assets / 'roads.json').write_text(json.dumps(metadata(document)), encoding='utf-8')
    for source in Path(__file__).resolve().parents[1].glob('amo-logo-*.png'):
        shutil.copyfile(source, assets / source.name)
    target = resources / 'drawable'
    target.mkdir(parents=True, exist_ok=True)
    (target / 'city_map.xml').write_text(drawable(overview(document)), encoding='utf-8')
    # Remove only the obsolete Gradle-generated variant on incremental upgrades.
    (target / 'city_map_cargo.xml').unlink(missing_ok=True)


def main() -> None:
    """Print one SVG or metadata document, or write Android assets."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--overview', action='store_true', help='simple street SVG')
    mode.add_argument('--metadata', action='store_true', help='display sites and frame')
    mode.add_argument('--android', nargs=2, type=Path, metavar=('ASSETS', 'RES'))
    mode.add_argument(
        '--unloading', action='store_true', help='show unloading markings'
    )
    args = parser.parse_args()
    if args.android:
        mobile(*args.android)
    elif args.overview:
        print(svg(overview(to_dict())))
    elif args.metadata:
        print(json.dumps(metadata(to_dict())))
    else:
        print(svg(*layers(cargo=args.unloading).values()))


if __name__ == '__main__':
    main()
