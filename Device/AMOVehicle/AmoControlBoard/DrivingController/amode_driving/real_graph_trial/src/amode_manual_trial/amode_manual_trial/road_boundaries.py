"""Texture-free drawing road boundaries in metres; not measured wall geometry."""

from pathlib import Path

import numpy as np
from PIL import Image


def _runs(flags: np.ndarray) -> list[tuple[int, int]]:
    padded = np.r_[False, flags, False].astype(np.int8)
    transitions = np.diff(padded)
    return list(
        zip(
            np.flatnonzero(transitions == 1),
            np.flatnonzero(transitions == -1),
            strict=True,
        )
    )


def road_boundary_segments(
    path: Path,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Trace merged free/non-road transitions on a uniform 488 by 445 grid."""
    resolution = 0.005
    with Image.open(path) as source:
        image = source.convert('L').resize((488, 445), Image.Resampling.NEAREST)
        free = np.asarray(image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)) > 127
    vertical = np.pad(free, ((0, 0), (1, 1)), constant_values=False)
    vertical = vertical[:, 1:] != vertical[:, :-1]
    horizontal = np.pad(free, ((1, 1), (0, 0)), constant_values=False)
    horizontal = horizontal[1:, :] != horizontal[:-1, :]
    segments = []
    for y, flags in enumerate(horizontal):
        for start, end in _runs(flags):
            segments.append(
                (
                    (float(start) * resolution, y * resolution),
                    (float(end) * resolution, y * resolution),
                )
            )
    for x, flags in enumerate(vertical.T):
        for start, end in _runs(flags):
            segments.append(
                (
                    (x * resolution, float(start) * resolution),
                    (x * resolution, float(end) * resolution),
                )
            )
    return segments
