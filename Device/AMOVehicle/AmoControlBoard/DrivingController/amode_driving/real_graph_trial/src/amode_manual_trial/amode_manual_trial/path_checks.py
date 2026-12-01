"""Check dense server paths against the complete ordered directed graph route."""

import math

import numpy as np

from .graph import LaneGraph, Route


def validate_dense_path(
    graph: LaneGraph,
    route: Route,
    points: np.ndarray,
    max_step: float = 0.0065,
    tolerance: float = 0.004,
) -> None:
    """Reject skipped loops, wrong branches, backwards travel and discontinuities.

    Each pose projects only near the preceding directed route station. Global
    nearest-point matching would accept shortcuts at repeated XY intersections.
    """
    graph.validate_route(route)
    poses = np.asarray(points, dtype=float)
    if poses.ndim != 2 or poses.shape[1] != 3 or len(poses) < 2:
        raise ValueError('Dense path requires at least two x/y/yaw poses')
    if not np.isfinite(poses).all():
        raise ValueError('Dense path contains nonfinite poses')
    if not all(math.isfinite(v) and v > 0 for v in (max_step, tolerance)):
        raise ValueError('Dense path limits must be finite and positive')
    if len(route.node_ids) < 2:
        raise ValueError('Dense path requires a moving graph route')
    polyline = np.array(
        [[graph.nodes[i]['x'], graph.nodes[i]['y']] for i in route.node_ids],
        dtype=float,
    )
    vectors = np.diff(polyline, axis=0)
    lengths = np.linalg.norm(vectors, axis=1)
    station = np.r_[0.0, np.cumsum(lengths)]
    if np.any(lengths <= 0):
        raise ValueError('Graph route contains a degenerate segment')
    if (
        np.linalg.norm(poses[0, :2] - polyline[0]) > tolerance
        or np.linalg.norm(poses[-1, :2] - polyline[-1]) > tolerance
    ):
        raise ValueError('Dense path endpoints differ from the graph route')
    steps = np.linalg.norm(np.diff(poses[:, :2], axis=0), axis=1)
    if np.any(steps > max_step + 1e-9):
        raise ValueError('Dense path has a discontinuity or excessive step')
    progress = 0.0
    for pose in poses:
        lower = max(0.0, progress - tolerance)
        upper = min(station[-1], progress + max_step + 2 * tolerance)
        begin = max(0, int(np.searchsorted(station, lower, side='right')) - 1)
        end = min(len(lengths), int(np.searchsorted(station, upper)) + 1)
        starts, delta = polyline[begin:end], vectors[begin:end]
        segment_lengths = lengths[begin:end]
        fraction = np.clip(
            np.einsum('ij,ij->i', pose[:2] - starts, delta) / segment_lengths**2,
            0.0,
            1.0,
        )
        projected = starts + fraction[:, None] * delta
        distances = np.linalg.norm(projected - pose[:2], axis=1)
        positions = station[begin:end] + fraction * segment_lengths
        keep = (
            (distances <= tolerance + 1e-9)
            & (positions >= lower - 1e-9)
            & (positions <= upper + 1e-9)
        )
        candidates = np.flatnonzero(keep)
        if not len(candidates):
            raise ValueError('Dense path leaves or reverses the directed graph route')
        # Earliest equally-close occurrence prevents jumping across a small loop.
        order = np.lexsort((positions[candidates], distances[candidates]))
        chosen = int(candidates[order[0]])
        tangent = math.atan2(delta[chosen, 1], delta[chosen, 0])
        heading = pose[2] - tangent
        if abs(math.atan2(math.sin(heading), math.cos(heading))) > math.pi / 2 + 1e-9:
            raise ValueError('Dense path orientation reverses the route direction')
        progress = max(progress, float(positions[chosen]))
    if station[-1] - progress > tolerance + 1e-9:
        raise ValueError('Dense path omitted part of the ordered graph route')
