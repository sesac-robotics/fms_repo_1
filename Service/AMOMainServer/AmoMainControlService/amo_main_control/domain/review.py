"""Pure, isolated replay of the classroom taxi cases from Scenario and ReviewProgress."""

from copy import deepcopy
from datetime import datetime

from amo_main_control.domain.review_evidence import STOPS, evidence, position

_OUTCOMES = {'TAXI_APPLIED': 'ROUTE_APPLIED', 'TAXI_APPLY_FAILED': 'ROUTE_FAILED'}
_BEFORE = (
    'INITIAL_OCCUPY',
    'INITIAL_CHARGE',
    'INITIAL_READY',
    'INITIAL_VACATE',
    'CALL',
    'QUOTE',
    'PREPAY',
    'ASSIGN',
    'PICKUP_STOP',
    'BOARD',
    'DEPART',
    'STOP_WAIT',
    'CHANGE_PROPOSE',
    'CHANGE_ACCEPT',
    'ROUTE_ISSUE',
    'ROUTE_ACK',
)
_AFTER = (
    'REDEPART',
    'DESTINATION_STOP',
    'ALIGHT',
    'RETURN_ORDER',
    'RETURN_ARRIVAL',
    'RETURN_OCCUPY',
    'RETURN_CHARGE',
    'RETURN_READY',
    'RETURN_VACATE',
)


def plans() -> list[dict]:
    """List ordered checkpoints. All choices use simulated input, including faults."""
    return [
        {'id': plan, 'steps': [*_BEFORE, outcome, *_AFTER], 'manualSteps': []}
        for plan, outcome in _OUTCOMES.items()
    ]


def start(run_id: str, plan: str) -> dict:
    """Create a review at the F-17 depot. Reject a missing ID or unknown plan."""
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError('SCENARIO_RUN_NOT_FOUND')
    if not isinstance(plan, str) or plan not in _OUTCOMES:
        raise ValueError('SCENARIO_PLAN_UNKNOWN')
    x, y = STOPS['DEPOT']
    return {
        'id': run_id,
        'plan': plan,
        'nextStep': _BEFORE[0],
        'availableSteps': [_BEFORE[0]],
        'completed': False,
        'closed': False,
        'destination': None,
        'status': 'INITIAL',
        'vehicleNo': 'REVIEW-01',
        'events': [],
        'xM': x,
        'yM': y,
    }


def _progress(plan: str, played: set[str]) -> tuple[str | None, list[str]]:
    if 'LINK_LOST' in played and 'LINK_RESTORED' not in played:
        return 'LINK_RESTORED', ['LINK_RESTORED']
    if 'LINK_RESTORED' in played and 'RESUME_APPROVED' not in played:
        return 'RESUME_APPROVED', ['RESUME_APPROVED']
    choice = next((s for s in _OUTCOMES.values() if s in played), _OUTCOMES[plan])
    step = next((s for s in (*_BEFORE, choice, *_AFTER) if s not in played), None)
    if step is None:
        return None, []
    if step in _OUTCOMES.values():
        return step, list(_OUTCOMES.values())
    if step == 'PREPAY' and 'PREPAY_DECLINED' not in played:
        return step, [step, 'PREPAY_DECLINED']
    if step == 'STOP_WAIT' and 'LINK_LOST' not in played:
        return step, [step, 'LINK_LOST']
    return step, [step]


def advance(run: dict, step: str, manual: bool, at: str) -> dict:
    """Return a fresh run with one simulated observation at an aware ISO 8601 time.

    Duplicate clicks preserve the original evidence. Closed runs, manual input,
    malformed timestamps and unavailable actions raise ValueError.
    """
    if not isinstance(run, dict) or run.get('plan') not in _OUTCOMES:
        raise ValueError('SCENARIO_PLAN_UNKNOWN')
    if not isinstance(step, str) or not isinstance(run.get('events'), list):
        raise ValueError('SCENARIO_STEP_OUT_OF_ORDER')
    played = {entry['step'] for entry in run['events']}
    if step in played:
        return deepcopy(run)
    if run.get('closed'):
        raise ValueError('SCENARIO_RUN_SUPERSEDED')
    if step not in _progress(run['plan'], played)[1]:
        raise ValueError('SCENARIO_STEP_OUT_OF_ORDER')
    if manual is not False:
        raise ValueError('SCENARIO_MANUAL_INPUT_UNSUPPORTED')
    if not isinstance(at, str) or datetime.fromisoformat(at).tzinfo is None:
        raise ValueError('SCENARIO_INVALID_TIME')

    updated = deepcopy(run)
    if step == 'CALL':
        updated['destination'] = 'S2'
    elif step == 'ROUTE_APPLIED':
        updated['destination'] = 'S4'
    destination = updated['destination']
    expected, status, result = evidence(step, destination)
    updated['events'].append(
        {
            'step': step,
            'expected': expected,
            'result': result,
            'time': at,
            'manual': False,
        }
    )
    updated['status'] = status
    updated['xM'], updated['yM'] = position(step, destination, (run['xM'], run['yM']))
    upcoming, available = _progress(run['plan'], played | {step})
    updated.update(
        nextStep=upcoming, availableSteps=available, completed=upcoming is None
    )
    return updated
