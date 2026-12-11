"""Projection, layer controls and compatibility with alternate operator maps."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from PyQt6.QtSvgWidgets import QGraphicsSvgItem
from samples import SNAPSHOT

from amo_admin.model import parse
from amo_admin.road_map import load
from amo_admin.ui.city_map import MapCaption
from amo_admin.ui.fleet_map import FleetMap


def test_illustrations_fit_the_live_vehicle_frame(qtbot) -> None:
    road = load()
    view = FleetMap(road)
    qtbot.addWidget(view)
    assert not view.layers['lanes'].isVisible()
    for name in ('road', 'props', 'zones'):
        group = view.layers[name]
        (art,) = [
            item for item in group.childItems() if isinstance(item, QGraphicsSvgItem)
        ]
        assert art.renderer().isValid()
        assert art.sceneBoundingRect().topRight() == view.to_scene(*road.board)
        assert art.sceneBoundingRect().bottomLeft() == view.to_scene(0, 0)
        view.set_layer(name, False)
        assert not art.isVisible()
        view.set_layer(name, True)
        assert art.isVisible()


@pytest.mark.parametrize(
    'change', [{'map_id': 'local'}, {'version': '0.4'}, {'board': (3, 3)}]
)
def test_different_boards_use_the_supplied_lanes(qtbot, change) -> None:
    view = FleetMap(replace(load(), **change))
    qtbot.addWidget(view)
    assert not any(isinstance(i, QGraphicsSvgItem) for i in view.scene().items())
    assert view.layers['lanes'].isVisible()
    assert len(view.layers['road'].childItems()) == len(view.road.lanes) + 1


def test_parked_cars_show_four_clear_markers_with_hover_details(qtbot) -> None:
    road = load()
    view = FleetMap(road)
    qtbot.addWidget(view)
    now = datetime.now(UTC)
    vehicles = []
    for index in range(1, 5):
        x, y = road.place_points()[f'P{index}']
        vehicles.append(
            dict(
                SNAPSHOT['vehicles'][0],
                id=index,
                vehicleNo=f'PINKY-{index:02}',
                status='CHARGING',
                xM=x,
                yM=y,
                lastReportAt=now.isoformat(),
            )
        )
    view.show_snapshot(parse(dict(SNAPSHOT, vehicles=vehicles), now), None, now)
    markers = [i for i in view.scene().items() if i.data(0) and i.toolTip()]
    assert {i.data(0) for i in markers} == {1, 2, 3, 4}
    assert not any(
        isinstance(i, MapCaption) and i.data(0) for i in view.scene().items()
    )


def test_guides_follow_only_the_assigned_cargo_return(qtbot) -> None:
    """A completed job in history must never restore the yard markings."""
    from amo_admin.model import Request

    view = FleetMap(load())
    qtbot.addWidget(view)
    now = datetime.now(UTC)
    fleet = parse(SNAPSHOT, now)
    ride = Request(
        7,
        'S1',
        'S2',
        'IN_PROGRESS',
        vehicle_no=fleet.vehicles[0].number,
        service_type='CARGO',
        service_phase='TO_DECOUPLE',
    )
    assert view.yard is not None
    assert not view.yard.isVisible()
    for phase in ('TO_DECOUPLE', 'DECOUPLE_WAIT'):
        view.show_snapshot(
            replace(fleet, requests=(replace(ride, service_phase=phase),)), None, now
        )
        assert view.yard.isVisible()
    view.set_layer('zones', False)
    assert not view.yard.isVisible()
    view.set_layer('zones', True)
    assert view.yard.isVisible()
    for other in (
        replace(ride, service_phase='DELIVERING'),
        replace(ride, service_type='ONE_WAY'),
        replace(ride, status='COMPLETED'),
        replace(ride, vehicle_no='UNKNOWN'),
    ):
        view.show_snapshot(replace(fleet, requests=(other,)), None, now)
        assert not view.yard.isVisible()
    captions = {
        i.toPlainText() for i in view.scene().items() if isinstance(i, MapCaption)
    }
    assert not {'하차', '하차 정렬', '하차 이탈', 'TL-W', 'P1'} & captions


def test_route_badges_replace_only_the_matching_stop_names(qtbot) -> None:
    view = FleetMap(load())
    qtbot.addWidget(view)
    names = {i.data(2): i for i in view.layers['places'].childItems() if i.data(2)}
    assert set(names) == {'S1', 'S2', 'S3', 'S4'}
    view.set_badged_stops({'S1', 'S2'})
    assert {key for key, item in names.items() if item.isVisible()} == {'S3', 'S4'}
    view.set_badged_stops(set())
    assert all(item.isVisible() for item in names.values())
