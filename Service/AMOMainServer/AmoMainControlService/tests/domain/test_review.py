"""The standalone taxi exercise never touches the dispatch or payment services."""

from copy import deepcopy

import pytest
from amode_map.export import to_dict

from amo_main_control.domain import review

AT = '2026-12-11T09:30:00Z'
MAP = {p['id']: p['point'] for p in to_dict()['places']}


def _until(step: str, plan: str = 'TAXI_APPLIED') -> dict:
    run = review.start('test-1', plan)
    for _ in range(32):
        if run['nextStep'] == step:
            return run
        run = review.advance(run, run['nextStep'], False, AT)
    raise AssertionError(f'Never reached {step}')


@pytest.mark.parametrize('plan', ['TAXI_APPLIED', 'TAXI_APPLY_FAILED'])
def test_ordered_catalog_is_isolated_and_uses_f17_stops(plan):
    catalog = next(item for item in review.plans() if item['id'] == plan)
    assert len(catalog['steps']) == 26 and catalog['manualSteps'] == []
    run = review.start('test-1', plan)
    destination = 'S4' if plan == 'TAXI_APPLIED' else 'S2'
    for step in catalog['steps']:
        assert run['nextStep'] == step
        original = deepcopy(run)
        run = review.advance(run, step, False, AT)
        assert original['events'] == run['events'][:-1]
        entry = run['events'][-1]
        assert entry['time'] == AT and entry['step'] == step and not entry['manual']
        assert entry['expected'] and entry['result']
        retry = review.advance(run, step, False, '2026-12-11T09:30:01Z')
        assert retry == run and retry['events'] is not run['events']
        if step in ('INITIAL_OCCUPY', 'RETURN_ARRIVAL'):
            assert [run['xM'], run['yM']] == MAP['DEPOT']
        if step == 'PICKUP_STOP':
            assert [run['xM'], run['yM']] == MAP['S1']
        if step == 'DESTINATION_STOP':
            assert [run['xM'], run['yM']] == MAP[destination]
    assert run['destination'] == destination
    assert run['completed'] and not run['closed']
    assert not run['availableSteps'] and run['nextStep'] is None
    assert run['vehicleNo'] == 'REVIEW-01'


def test_decline_blocks_assignment_until_successful_retry():
    run = _until('PREPAY')
    assert run['availableSteps'] == ['PREPAY', 'PREPAY_DECLINED']
    declined = review.advance(run, 'PREPAY_DECLINED', False, AT)
    assert declined['availableSteps'] == ['PREPAY']
    with pytest.raises(ValueError, match='OUT_OF_ORDER'):
        review.advance(declined, 'ASSIGN', False, AT)
    assert review.advance(declined, 'PREPAY', False, AT)['nextStep'] == 'ASSIGN'


def test_disconnection_blocks_movement_even_after_reconnection():
    original = _until('STOP_WAIT')
    assert original['availableSteps'] == ['STOP_WAIT', 'LINK_LOST']
    run = original
    for step, next_step in (
        ('LINK_LOST', 'LINK_RESTORED'),
        ('LINK_RESTORED', 'RESUME_APPROVED'),
        ('RESUME_APPROVED', 'STOP_WAIT'),
    ):
        run = review.advance(run, step, False, AT)
        assert run['availableSteps'] == [next_step]
        assert [run['xM'], run['yM']] == [original['xM'], original['yM']]
        if next_step != 'STOP_WAIT':
            with pytest.raises(ValueError, match='OUT_OF_ORDER'):
                review.advance(run, 'STOP_WAIT', False, AT)


@pytest.mark.parametrize(
    'choice,destination', [('ROUTE_APPLIED', 'S4'), ('ROUTE_FAILED', 'S2')]
)
def test_report_overrides_default_only_after_ack(choice, destination):
    run = _until('ROUTE_ACK', 'TAXI_APPLY_FAILED')
    assert run['destination'] == 'S2'
    with pytest.raises(ValueError, match='OUT_OF_ORDER'):
        review.advance(run, choice, False, AT)
    acknowledged = review.advance(run, 'ROUTE_ACK', False, AT)
    assert acknowledged['destination'] == 'S2'
    assert acknowledged['nextStep'] == 'ROUTE_FAILED'
    assert acknowledged['availableSteps'] == ['ROUTE_APPLIED', 'ROUTE_FAILED']
    result = review.advance(acknowledged, choice, False, AT)
    assert result['availableSteps'] == ['REDEPART']
    assert result['destination'] == destination


def test_invalid_manual_input_or_closed_run_has_no_effect():
    with pytest.raises(ValueError):
        review.start('', 'TAXI_APPLIED')
    with pytest.raises(ValueError):
        review.start('test-1', 'UNKNOWN')
    run = _until('CALL')
    with pytest.raises(ValueError, match='MANUAL_INPUT_UNSUPPORTED'):
        review.advance(run, 'CALL', True, AT)
    with pytest.raises(ValueError):
        review.advance(run, 'CALL', False, '2026-12-11T09:00:00')
    with pytest.raises(ValueError, match='SUPERSEDED'):
        review.advance({**run, 'closed': True}, 'CALL', False, AT)
    assert run['nextStep'] == 'CALL' and run['destination'] is None
