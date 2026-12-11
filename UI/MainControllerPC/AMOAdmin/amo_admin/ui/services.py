"""Present IF-03 request phases separately from raw vehicle telemetry."""

from amo_admin.model import Request, Vehicle
from amo_admin.ui import labels

NAMES = {'ONE_WAY': '택시', 'RENT': '렌터카', 'CARGO': '화물'}
RENT = {
    'TO_PICKUP': '인수지 이동',
    'WAIT_BOARDING': '차량 인수 대기',
    'TO_DEST': '대여 중',
    'STOPPED_WAIT': '반납 확인 중',
    'RETURN_WAIT': '반납 대기',
}
CARGO = {
    'TO_CARGO_DEPOT': '상차장 이동',
    'COUPLE_WAIT': '카트 연결 대기',
    'TO_PICKUP': '수거지 이동',
    'WAIT_HANDOFF': '화물 수거 대기',
    'IN_TRANSIT': '화물 운송 중',
    'DELIVERING': '화물 인계 중',
    'TO_DECOUPLE': '하차장 이동',
    'DECOUPLE_WAIT': '카트 분리 대기',
}


def name(ride: Request) -> str:
    """Keep unrecognized codes visible instead of assuming every ride is a taxi."""
    return NAMES.get(ride.service_type, ride.service_type or '유형 미확인')


def phase(ride: Request) -> str:
    """Use the active service phase when available, falling back to request status."""
    if ride.status not in {'ASSIGNED', 'IN_PROGRESS'} or not ride.service_phase:
        return labels.REQUESTS.get(ride.status, ride.status)
    code = ride.service_phase
    terms = {'RENT': RENT, 'CARGO': CARGO}.get(ride.service_type, {})
    return terms.get(code, labels.REQUESTS.get(code, labels.state(code)))


def activity(car: Vehicle, ride: Request | None) -> str:
    """Use the service-specific wording only for the current assignment."""
    if ride and ride.service_phase:
        return phase(ride)
    return labels.state(car.status)


def stops(ride: Request) -> tuple[str, str]:
    """Name the two customer stops, distinct from the cart and charging facilities."""
    if ride.service_type == 'CARGO':
        return '수거', '인계'
    if ride.service_type == 'RENT':
        return '인수', '반납'
    return '승차', '하차'
