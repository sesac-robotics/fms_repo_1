"""Tests for merging the Pinky Nav2 defaults with the AMoDE overrides."""

import os
from pathlib import Path

import pytest

from amode_driving.nav2_params import (
    apply_overrides,
    build_params_file,
    deep_merge,
    delete_keys,
    load_yaml,
)

PACKAGE = Path(__file__).resolve().parents[1]
OVERRIDES = PACKAGE / 'config' / 'amode_nav2_overrides.yaml'
# The full files are not in the repository; point these at local copies.
DEFAULTS = Path(
    os.environ.get('AMODE_NAV2_DEFAULTS', '/tmp/pinky_default_nav2.yaml')
).expanduser()
EXPECTED = Path(
    os.environ.get('AMODE_NAV2_EXPECTED', '/tmp/amode_nav2_expected.yaml')
).expanduser()


def test_deep_merge_merges_nested_mappings_and_replaces_lists():
    base = {'a': {'x': 1, 'y': [1, 2]}, 'b': 2}
    merged = deep_merge(base, {'a': {'y': [3], 'z': 4}})
    assert merged == {'a': {'x': 1, 'y': [3], 'z': 4}, 'b': 2}
    assert base == {'a': {'x': 1, 'y': [1, 2]}, 'b': 2}


def test_deep_merge_replaces_scalar_with_mapping():
    merged = deep_merge({'pose': [0, 0, 0]}, {'pose': {'x': 0.2}})
    assert merged == {'pose': {'x': 0.2}}


def test_delete_keys_removes_paths_and_reports_missing():
    params = {'a': {'b': {'c': 1, 'd': 2}}}
    paths = [['a', 'b', 'c'], ['a', 'missing', 'x'], ['z'], ['a', 'b', 'c']]
    result, skipped = delete_keys(params, paths)
    assert result == {'a': {'b': {'d': 2}}}
    assert skipped == [('a', 'missing', 'x'), ('z',), ('a', 'b', 'c')]
    assert params == {'a': {'b': {'c': 1, 'd': 2}}}


def test_delete_keys_reports_nothing_when_all_found():
    assert delete_keys({'a': {'b': 1}}, [['a', 'b']]) == ({'a': {}}, [])


def test_delete_keys_rejects_empty_path():
    with pytest.raises(ValueError):
        delete_keys({'a': 1}, [[]])


def test_apply_overrides_deletes_before_merging():
    overrides = {'delete': [['a', 'old'], ['gone']], 'override': {'a': {'new': 1}}}
    merged, skipped = apply_overrides({'a': {'old': 0, 'keep': 2}}, overrides)
    assert merged == {'a': {'keep': 2, 'new': 1}}
    assert skipped == [('gone',)]


def test_overrides_file_shape():
    overrides = load_yaml(OVERRIDES)
    assert set(overrides) == {'delete', 'override'}
    assert all(isinstance(path, list) and path for path in overrides['delete'])
    assert isinstance(overrides['override'], dict)


@pytest.mark.skipif(
    not (DEFAULTS.is_file() and EXPECTED.is_file()),
    reason='set AMODE_NAV2_DEFAULTS and AMODE_NAV2_EXPECTED to compare full files',
)
def test_merged_defaults_match_previous_amode_nav2(tmp_path):
    out, skipped = build_params_file(DEFAULTS, OVERRIDES, tmp_path / 'amode_nav2.yaml')
    assert skipped == []
    assert load_yaml(out) == load_yaml(EXPECTED)
