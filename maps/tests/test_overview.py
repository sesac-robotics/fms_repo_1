"""One map edit must reach every view without exposing the navigation graph."""

import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree.ElementTree import fromstring

from amode_map import f17_features
from amode_map.city import main, mobile
from amode_map.city_art import svg
from amode_map.export import to_dict
from amode_map.overview import metadata, overview

ANDROID = '{http://schemas.android.com/apk/res/android}'


def _cli(option: str) -> str:
    with (
        patch.object(sys, 'argv', ['city', option]),
        redirect_stdout(StringIO()) as out,
    ):
        main()
    return out.getvalue().strip()


class OverviewTest(unittest.TestCase):
    def test_clients_share_one_light_street_view_and_only_marker_data(self) -> None:
        board = to_dict()
        sites = json.loads(_cli('--metadata'))
        self.assertEqual(set(sites), {'map_id', 'version', 'frame', 'places'})
        for key in ('map_id', 'version', 'frame'):
            self.assertEqual(sites[key], board[key])
        self.assertEqual(
            sites['places'],
            [
                {k: p[k] for k in ('id', 'kind', 'point')}
                for p in board['places']
                if p['kind'] != 'parking_bay'
            ],
        )
        with TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / 'res/drawable'
            target.mkdir(parents=True)
            retired = target / 'city_map_cargo.xml'
            retired.write_text('obsolete')
            mobile(root / 'assets', root / 'res')
            self.assertFalse(retired.exists())
            self.assertEqual(
                json.loads((root / 'assets/roads.json').read_text()), sites
            )
            native = fromstring((target / 'city_map.xml').read_bytes())
            web = fromstring(_cli('--overview'))
            w, h = (n * 1000 for n in board['frame']['board_m'])
            self.assertEqual(web.get('viewBox'), f'0 0 {w} {h}')
            self.assertEqual(float(native.get(ANDROID + 'viewportWidth')), w)
            self.assertEqual(float(native.get(ANDROID + 'viewportHeight')), h)
            self.assertEqual(len(web), len(native))
            for path, item in zip(web, native, strict=True):
                self.assertEqual(path.get('d'), item.get(ANDROID + 'pathData'))
                for style, attr in [
                    ('stroke', 'strokeColor'),
                    ('stroke-width', 'strokeWidth'),
                    ('stroke-linecap', 'strokeLineCap'),
                ]:
                    self.assertEqual(path.get(style), item.get(ANDROID + attr))
                if not path.get('stroke'):
                    self.assertEqual(path.get('fill'), item.get(ANDROID + 'fillColor'))

    def test_changing_one_stop_reaches_navigation_web_and_android(self) -> None:
        original = next(p for p in to_dict()['places'] if p['id'] == 'S1')
        places = tuple(
            (key, kind, (point[0] + 25, point[1]) if key == 'S1' else point, lane)
            for key, kind, point, lane in f17_features.PLACES
        )
        with (
            patch.object(f17_features, 'PLACES', places),
            TemporaryDirectory() as folder,
        ):
            root = Path(folder)
            mobile(root / 'assets', root / 'res')
            phone = json.loads((root / 'assets/roads.json').read_text())
            for view in (to_dict(), json.loads(_cli('--metadata')), phone):
                stop = next(p for p in view['places'] if p['id'] == 'S1')
                self.assertAlmostEqual(stop['point'][0], original['point'][0] + 0.025)

    def test_streets_follow_roads_without_cargo_guides_or_operational_layers(
        self,
    ) -> None:
        board = to_dict()
        original = svg(overview(board))
        for key in ('crosswalks', 'signals', 'stop_lines', 'zones', 'walls'):
            self.assertTrue(board.pop(key))
        board['lanelets'] = [
            lane for lane in board['lanelets'] if lane['access'] == 'all'
        ]
        self.assertEqual(svg(overview(board)), original)
        board['lanelets'][0]['points'][0][0] += 0.01
        self.assertNotEqual(svg(overview(board)), original)
        board['version'] = 'next'
        self.assertEqual(metadata(board)['version'], 'next')
