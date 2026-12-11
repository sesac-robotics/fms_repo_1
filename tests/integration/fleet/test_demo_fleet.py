"""Verify the extra demo cars are live participants in the same simulated fleet."""

from contextlib import ExitStack

import pytest
from live import demo_runtime


@pytest.mark.parametrize('count', [5, 8])
def test_extra_taxis(count: int) -> None:
    """Each mock reports its own point and the reported assignment follows the taxi."""
    with ExitStack() as resources:
        runtime = demo_runtime(resources, 'test session', count)
        cars = runtime.staff.operations()['vehicles']
        assert len({(car['xM'], car['yM']) for car in cars}) == len(cars) == count
        assert all(car['connection'] == 'CONNECTED' for car in cars)
        runtime.fleet.rides.request_ride(1, 'demo', 'S1', 'S2')
        runtime.simulator.step(0.2)
        view = runtime.staff.operations()
        assigned = view['requests'][0]['vehicleNo']
        moving = [
            car['vehicleNo'] for car in view['vehicles'] if car['status'] == 'TO_PICKUP'
        ]
        assert moving == [assigned]
