"""Build Nav2 parameters from the Pinky defaults and AMoDE overrides (no ROS)."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

KeyPath = Sequence[str]
# A deletion path that was not found, as a hashable tuple of keys.
SkippedPath = tuple[str, ...]


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of base with override merged in.

    Nested mappings are merged key by key. Any other value, including a list,
    replaces the base value. Neither input is modified.
    """
    merged = copy.deepcopy(dict(base))
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            merged[key] = deep_merge(current, value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def delete_keys(
    params: Mapping[str, Any], paths: Iterable[KeyPath]
) -> tuple[dict[str, Any], list[SkippedPath]]:
    """Return a copy of params without the keys at the given paths.

    Also returns the paths that were not found, in input order, so the caller
    can report them. A missing path is not an error. The input is not modified.
    """
    result = copy.deepcopy(dict(params))
    skipped: list[SkippedPath] = []
    for path in paths:
        if not path:
            raise ValueError('a key path must not be empty')
        parent: Any = result
        for key in path[:-1]:
            parent = parent.get(key) if isinstance(parent, dict) else None
        if isinstance(parent, dict) and path[-1] in parent:
            del parent[path[-1]]
        else:
            skipped.append(tuple(path))
    return result, skipped


def apply_overrides(
    defaults: Mapping[str, Any], overrides: Mapping[str, Any]
) -> tuple[dict[str, Any], list[SkippedPath]]:
    """Remove overrides['delete'] paths, then deep-merge overrides['override'].

    Returns the merged parameters and the deletion paths that were not found.
    """
    trimmed, skipped = delete_keys(defaults, overrides.get('delete') or [])
    return deep_merge(trimmed, overrides.get('override') or {}), skipped


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML mapping; an empty file gives an empty mapping."""
    with path.open(encoding='utf-8') as stream:
        data = yaml.safe_load(stream) or {}
    if not isinstance(data, dict):
        raise ValueError(f'{path} must contain a YAML mapping')
    return data


def build_params_file(
    defaults_path: Path, overrides_path: Path, out_path: Path
) -> tuple[Path, list[SkippedPath]]:
    """Write the merged parameters to out_path.

    Returns out_path and the deletion paths that were not found in the defaults.
    """
    merged, skipped = apply_overrides(
        load_yaml(defaults_path), load_yaml(overrides_path)
    )
    with out_path.open('w', encoding='utf-8') as stream:
        yaml.safe_dump(merged, stream, sort_keys=False, allow_unicode=True)
    return out_path, skipped
