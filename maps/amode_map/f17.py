"""Assemble the F-17 lane graph."""

from __future__ import annotations

from amode_map.f17_features import MAP_ID, VERSION
from amode_map.f17_loop import add_loop
from amode_map.f17_roads import add_roads
from amode_map.lanes import Registry

__all__ = ['MAP_ID', 'VERSION', 'build']


def build() -> Registry:
    """Assemble a fresh navigation graph from the shared F-17 measurements."""
    reg = Registry()
    add_loop(reg)
    add_roads(reg)
    return reg
