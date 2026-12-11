"""Fictional observations for the independent taxi review. No fleet or payment I/O."""

# F-17 0.3.0, metres from bottom left. Transit checkpoints are lane samples.
STOPS = {
    'DEPOT': (0.78, 1.67),
    'S1': (0.8, 1.0225),
    'S2': (0.3325, 1.405),
    'S4': (1.76, 0.8275),
}
_WAYPOINTS = {
    'ASSIGN': (1.2825, 1.57875),
    'PICKUP_STOP': STOPS['S1'],
    'DEPART': (0.61, 1.0225),
    'RETURN_ARRIVAL': STOPS['DEPOT'],
}


def position(
    step: str, destination: str | None, current: tuple[float, float]
) -> tuple[float, float]:
    """Project only simulated movement. A proposal or ACK never changes position."""
    if step == 'DESTINATION_STOP':
        return STOPS[destination]
    if step == 'REDEPART':
        return (0.90035, 1.8925) if destination == 'S4' else (0.43756, 1.06776)
    if step == 'RETURN_ORDER':
        return (0.52668, 0.14341) if destination == 'S4' else (0.47991, 1.87120)
    return _WAYPOINTS.get(step, current)


# Expected check, observed status and evidence for the exercise log.
_OBSERVATIONS = {
    'OCCUPY': ('Confirm bay occupancy', 'OCCUPIED', 'Bay occupied'),
    'CHARGE': ('Start charging in the occupied bay', 'CHARGING', 'Charging started'),
    'READY': (
        'Meet the 70% battery threshold',
        'WAITING',
        '70% reached, bay still occupied',
    ),
    'VACATE': ('Release the bay before dispatch', 'VACATED', 'Bay released'),
    'CALL': (
        'Record a taxi request',
        'RECEIVED',
        'S1 pickup and S2 destination recorded',
    ),
    'QUOTE': ('Quote the original route', 'QUOTED', 'Mock fare quoted for S1 to S2'),
    'PREPAY': ('Accept a mock prepayment', 'SUCCEEDED', 'Mock payment accepted'),
    'PREPAY_DECLINED': (
        'Block assignment after a decline',
        'FAILED',
        'Mock payment declined, retry required',
    ),
    'ASSIGN': ('Assign the review taxi', 'ASSIGNED', 'REVIEW-01 assigned to S1'),
    'PICKUP_STOP': ('Confirm a stop at S1', 'PICKUP_CONFIRMED', 'Stopped at S1'),
    'BOARD': ('Verify the passenger', 'BOARDED', 'Boarding confirmed'),
    'DEPART': ('Depart after boarding', 'ON_TRIP', 'Departed for S2'),
    'LINK_LOST': (
        'Hold the vehicle on link loss',
        'STOPPED',
        'Simulated link lost, movement blocked',
    ),
    'LINK_RESTORED': (
        'Keep the hold after reconnecting',
        'AWAITING_APPROVAL',
        'Simulated link restored, awaiting approval',
    ),
    'RESUME_APPROVED': (
        'Require operator approval',
        'RESUMED',
        'Simulated restart approved',
    ),
    'STOP_WAIT': (
        'Stop before changing the route',
        'STOPPED_WAIT',
        'Stopped for the route review',
    ),
    'CHANGE_PROPOSE': (
        'Quote a change to S4',
        'PROPOSED',
        'S4 proposed, S2 still active',
    ),
    'CHANGE_ACCEPT': (
        'Accept the mock fare difference',
        'ACCEPTED',
        'Mock difference accepted, S2 still active',
    ),
    'ROUTE_ISSUE': (
        'Issue a simulated route change',
        'ISSUED',
        'Change issued, S2 still active',
    ),
    'ROUTE_ACK': (
        'Keep the original route until applied',
        'ACKNOWLEDGED',
        'Acknowledged, S2 still active',
    ),
    'ROUTE_APPLIED': (
        'Activate the revised route',
        'APPLIED',
        'Destination changed to S4',
    ),
    'ROUTE_FAILED': (
        'Retain the original route on failure',
        'FAILED',
        'Change failed, S2 retained',
    ),
    'REDEPART': ('Resume the effective route', 'ON_TRIP', 'Departed for {stop}'),
    'DESTINATION_STOP': (
        'Stop at the effective destination',
        'ARRIVED',
        'Stopped at {stop}',
    ),
    'ALIGHT': (
        'Verify alighting before settlement',
        'COMPLETED',
        'Alighted at {stop}, mock receipt finalized',
    ),
    'RETURN_ORDER': ('Order a depot return', 'RETURNING', 'Returning to the depot'),
    'RETURN_ARRIVAL': (
        'Confirm arrival before occupying a bay',
        'ARRIVED',
        'Depot arrival confirmed',
    ),
}


def evidence(step: str, destination: str | None) -> tuple[str, str, str]:
    """Return an English check, status code and simulated result for a known step."""
    key = step.split('_', 1)[1] if step.startswith(('INITIAL_', 'RETURN_')) else step
    expected, status, result = _OBSERVATIONS[key if key in _OBSERVATIONS else step]
    return expected, status, result.format(stop=destination)
