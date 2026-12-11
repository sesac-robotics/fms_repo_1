"""Assemble the F-18 lane graph (the F-17 roads without depot, parking and cargo)."""

from __future__ import annotations

from amode_map.f17_loop import add_loop
from amode_map.f17_roads import add_roads
from amode_map.lanes import Registry

MAP_ID, VERSION = 'amode-f18', '0.4.0'  # 0.4: city blocks with ten stops


def build() -> Registry:
    reg = Registry()
    add_loop(reg)
    add_roads(reg)
    return reg
