"""Shared vector primitives in the F-17 drawing frame (millimetres, y down).

SVG and Android VectorDrawable consume the same absolute path commands.
Labels, vehicle positions and traffic lights belong to the live clients.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from xml.etree.ElementTree import Element, SubElement, tostring

from amode_map.shapes import H, Point, W


@dataclass
class Path:
    """Solid fill, or a flat-ended stripe when width is positive, in millimetres."""

    color: str
    width: float
    data: str


class Artwork:
    """Collect ground geometry once per map layer, independent of live updates."""

    def __init__(self, *, round_ends: bool = False) -> None:
        self.round_ends = round_ends
        self.paths: list[Path] = []

    def path(self, data: str, color: str, width: float = 0) -> None:
        """Append an SVG path. Batch consecutive operations without sorting layers."""
        if self.paths:
            last = self.paths[-1]
            if (
                last.color == color
                and last.width == width
                and len(last.data) + len(data) < 7000
            ):
                last.data += ' ' + data
                return
        self.paths.append(Path(color, width, data))

    def line(self, points: Iterable[Point], color: str, width: float) -> None:
        """Stroke an open polyline using rounded joins and flat ends."""
        self.path('M' + ' L'.join(f'{x:.1f},{y:.1f}' for x, y in points), color, width)

    def box(self, x: float, y: float, w: float, h: float, color: str) -> None:
        """Fill an axis-aligned rectangle from its north-west corner."""
        self.path(f'M{x},{y} h{w} v{h} h{-w} Z', color)

    def disk(self, x: float, y: float, r: float, color: str) -> None:
        """Use two semicircles, supported by both SVG and VectorDrawable."""
        self.path(
            f'M{x - r},{y} a{r},{r} 0 1,0 {2 * r},0 a{r},{r} 0 1,0 {-2 * r},0 Z', color
        )

    def dashes(
        self,
        points: Sequence[Point],
        color: str,
        width: float = 12,
        dash: float = 20,
        gap: float = 20,
    ) -> None:
        """Paint regular stripes even on curves, without platform-specific dash APIs."""
        period = dash + gap
        length = 0.0
        for a, b in zip(points, points[1:], strict=False):
            segment = math.dist(a, b)
            if segment == 0:
                continue
            unit = ((b[0] - a[0]) / segment, (b[1] - a[1]) / segment)
            along = 0.0
            while along < segment:
                phase = (length + along) % period
                end = min(segment, along + ((dash if phase < dash else period) - phase))
                if phase < dash:
                    self.line(
                        (
                            (a[0] + unit[0] * k, a[1] + unit[1] * k)
                            for k in (along, end)
                        ),
                        color,
                        width,
                    )
                along = max(along + 0.001, end)
            length += segment


def svg(*layers: Artwork) -> str:
    """Return standalone SVG, sized in board millimetres, without external content."""
    root = Element(
        'svg',
        {
            'xmlns': 'http://www.w3.org/2000/svg',
            'width': str(W),
            'height': str(H),
            'viewBox': f'0 0 {W} {H}',
            'stroke-linejoin': 'round',
            'stroke-linecap': 'butt',
        },
    )
    for layer in layers:
        for item in layer.paths:
            attrs = {'d': item.data, 'fill': item.color}
            if item.width:
                attrs.update(
                    {
                        'fill': 'none',
                        'stroke': item.color,
                        'stroke-width': str(item.width),
                    }
                )
            if item.width and layer.round_ends:
                attrs['stroke-linecap'] = 'round'
            SubElement(root, 'path', attrs)
    return tostring(root, encoding='unicode')


def drawable(*layers: Artwork) -> str:
    """Return Android vector XML in the exact same viewport as the SVG."""
    root = Element(
        'vector',
        {
            'xmlns:android': 'http://schemas.android.com/apk/res/android',
            'android:width': f'{W / 5:g}dp',
            'android:height': f'{H / 5:g}dp',
            'android:viewportWidth': str(W),
            'android:viewportHeight': str(H),
        },
    )
    for layer in layers:
        for item in layer.paths:
            attrs = {'android:pathData': item.data}
            if item.width:
                attrs.update(
                    {
                        'android:strokeWidth': str(item.width),
                        'android:strokeColor': item.color,
                        'android:strokeLineJoin': 'round',
                        'android:strokeLineCap': 'round'
                        if layer.round_ends
                        else 'butt',
                    }
                )
            else:
                attrs['android:fillColor'] = item.color
            SubElement(root, 'path', attrs)
    return tostring(root, encoding='unicode')
