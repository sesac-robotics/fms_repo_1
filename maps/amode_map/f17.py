"""Assemble the F-17 lane graph."""

from __future__ import annotations

from amode_map.f17_loop import add_loop
from amode_map.f17_roads import add_roads
from amode_map.lanes import Registry

MAP_ID, VERSION = 'amode-f17', '0.3.0'  # 0.3: unloading yard (work in progress)


def build() -> Registry:
    reg = Registry()
    add_loop(reg)
    add_roads(reg)
    return reg
