"""Forward an existing Vision passenger verdict. Never infer identity from a frame."""

import json
from datetime import datetime
from http.client import HTTPConnection


def report_check(
    port: int,
    key: str,
    *,
    vehicle_id: int,
    trip_id: int,
    user_id: int,
    frame: str,
    observed: datetime,
    checked: datetime,
    check: str,
    result: str,
    result_key: str,
) -> None:
    """Send one local IF-09 observation with aware timestamps. Retry with the same keys.

    Raise ValueError on missing time zones, OSError on network or API failure.
    The caller owns recognition, frame retention and retry policy.
    """
    if observed.utcoffset() is None or checked.utcoffset() is None:
        raise ValueError('Require aware source times')
    body = dict(
        kind='BOARDING',
        vehicleId=vehicle_id,
        tripId=trip_id,
        profileUserId=user_id,
        checkKind=check,
        result=result,
        resultKey=result_key,
        observationKey=frame,
        observedAt=observed.isoformat(),
        checkedAt=checked.isoformat(),
    )
    conn = HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        conn.request(
            'POST',
            '/internal/vision/observations',
            json.dumps(body),
            {'Content-Type': 'application/json', 'X-AMO-Vision-Key': key},
        )
        with conn.getresponse() as response:
            if response.status != 204:
                raise OSError(f'Vision observation refused ({response.status})')
    finally:
        conn.close()
