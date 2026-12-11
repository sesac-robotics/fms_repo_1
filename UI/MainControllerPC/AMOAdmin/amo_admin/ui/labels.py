"""Korean screen text for the codes the server sends.

Unknown codes are shown as they are, so a new server value is never hidden.
"""

from __future__ import annotations

from amo_admin.model import Request

STATES = {
    'CHARGING': '충전',
    'IDLE': '대기',
    'TO_PICKUP': '승차지 이동',
    'WAIT_BOARDING': '탑승 대기',
    'TO_DEST': '목적지 이동',
    'STOPPED_WAIT': '하차 대기',
    'TO_DEPOT': '차고 복귀',
    'OFF_DUTY': '운행 종료',
    'RETURN_WAIT': '반납 대기',
    'PARKING': '주차 중',
    'PARK_WAIT': '주차 대기',
    'TO_CARGO_DEPOT': '화물차고 이동',
    'COUPLE_WAIT': '체결 대기',
    'DECOUPLE_WAIT': '해지 대기',
    'UNKNOWN': '미확인',
}
CONNECTIONS = {'CONNECTED': '연결', 'DISCONNECTED': '끊김', 'UNKNOWN': '미등록'}
STOP_REASONS = {
    'NONE': '이유 없음',
    'OBSTACLE': '장애물',
    'COMM_LOSS': '통신 끊김',
    'OPERATOR': '운영자 정지',
    'INTERSECTION_WAIT': '교차로 대기',
    'ROUTE_BLOCKED': '경로 막힘',
}
UNAVAILABLE = {
    'DISPATCH_DISABLED': '배차 꺼짐',
    'NOT_CONNECTED': '연결 끊김',
    'PAUSED': '정지·승인 대기',
    'BATTERY_UNKNOWN': '배터리 미확인',
    'BATTERY_LOW': '배터리 부족',
    'NOT_REGISTERED': '미등록',
}
REQUESTS = {
    'RECEIVED': '접수',
    'ON_HOLD': '보류',
    'WAITING_DISPATCH': '배차 대기',
    'ASSIGNED': '배차됨',
    'IN_PROGRESS': '운행 중',
    'COMPLETED': '완료',
    'CANCELLED': '취소',
}
EVENT_DETAILS = {
    'APPLIED': '반영됨',
    'MAIN_CONTROL': '관제 서버',
    'COMMAND_REJECTED': '명령 거부',
}
EVENTS = {
    'PASSENGER_BOARDING': '승차 판정',
    'PASSENGER_ALIGHTING': '하차 판정',
    'RENTAL_STARTED': '대여 시작',
    'RENTAL_RETURNED': '반납 완료',
    'RENTAL_EXPIRED': '시간 만료',
    'CARGO_LOADED': '상차 완료',
    'CART_COUPLED': '카트 연결',
    'LOADED_PROFILE_SET': '운송 준비',
    'CARGO_PICKED_UP': '수거 완료',
    'CARGO_DELIVERED': '인계 완료',
    'CART_DECOUPLED': '카트 분리',
    'NORMAL_PROFILE_SET': '일반 주행',
    'CONNECTED': '연결됨',
    'DISCONNECTED': '연결 끊김',
    'ARRIVED': '도착',
    'DEPARTED': '출발',
    'STATE_CHANGED': '상태 변경',
    'COMMAND_RESULT': '명령 결과',
    'REQUEST_RECEIVED': '호출 접수',
    'DISPATCH_ASSIGNED': '차량 배정',
    'REQUEST_COMPLETED': '운행 완료',
    'NEEDS_OPERATOR': '운영자 확인',
    'LINK_LOST': '연결 끊김',
    'STATE_MISMATCH': '상태 불일치',
    'EMERGENCY_STOP': '비상 정지',
    'COMMAND_NO_ACK': '응답 없음',
    'COMMAND_SEND_FAILED': '전송 실패',
    'STATE_ADOPTED': '상태 반영',
    'SLOT_OCCUPIED': '입차 확인',
    'SLOT_CHARGE_STARTED': '충전 시작',
    'SLOT_CHARGE_ENDED': '충전 종료',
    'SLOT_CHARGE_ERROR': '충전 오류',
    'SLOT_RELEASED': '출차 확인',
    'DISPATCH_ENDED': '배차 종료',
    'OPERATOR_COMMAND': '관제 명령',
    'RESTART_APPROVED': '재출발 승인',
}
COMMANDS = {
    'MOVE_TO': '이동',
    'STOP': '정지',
    'RESUME': '재개',
    'PARK': '주차',
    'ENTER_WAIT': '대기',
    'END_OPERATION': '운행 종료',
}
COMMAND_STATUS = {
    'ISSUED': '보냄 · 응답 대기',
    'ACCEPTED': '수락',
    'COMPLETED': '완료',
    'REJECTED': '거절',
    'FAILED': '실패',
    'EXPIRED': '만료',
}
ACTIONS = {
    'stop': '정지',
    'resume': '재개',
    'restart-approval': '재출발 승인',
    'recall': '회수',
    'dispatch-enabled': '배차 설정',
}
# Refusals (409) and other answers to a command or sign-in.
DETAILS = {
    'VEHICLE_NOT_CONNECTED': '차량 연결이 끊겨 있습니다. 다시 연결된 뒤에 하세요.',
    'NOTHING_TO_APPROVE': '승인을 기다리는 차량이 아닙니다.',
    'RESTART_APPROVAL_REQUIRED': '정지가 아니라 승인 대기입니다. 재출발 승인을 하세요.',
    'NOT_STOPPED': '멈춰 있는 차량이 아닙니다.',
    'CARGO_RECOVERY_REQUIRED': '화물 배차 중에는 카트 상태를 확인해야 하므로 일반 회수를 할 수 없습니다.',
    'PASSENGER_ON_BOARD': '승객이 타고 있어 회수할 수 없습니다.',
    'VEHICLE_LINK_NOT_READY': '서버에 차량 연결이 없습니다(시뮬레이션 또는 ROS 2 필요).',
    'NOT_FOUND': '없는 차량입니다.',
    'UNAUTHORIZED': '이메일 또는 비밀번호가 맞지 않습니다.',
    'DATABASE_UNAVAILABLE': '서버가 DB에 연결하지 못했습니다.',
    'NO_ANSWER': '서버가 응답하지 않습니다. 주소와 서버 실행을 확인하세요.',
}


PLACES = {
    'S1': '역·상가',
    'S2': '병원',
    'S3': '학교',
    'S4': '주택가',
    'DEPOT': '차고',
    'CARGO_LOAD': '상차장',
    'CARGO_UNLOAD': '하차장',
}


def place(key: str | None) -> str:
    """Use the Android stop names and retain unrecognized map identifiers."""
    return PLACES.get(key, key) if key else '—'


def route(ride: Request) -> str:
    """Show both ends of the route, even before a vehicle is assigned."""
    if ride.service_type == 'RENT' and not ride.destination:
        return f'{place(ride.pickup)} 인수'
    return f'{place(ride.pickup)} → {place(ride.destination)}'


def target(value: str | None) -> str:
    """Translate known map keys without hiding other command targets."""
    if not value:
        return '—'
    key = value.split(' ')[-1]
    return PLACES.get(key, value)


def state(code: str) -> str:
    return STATES.get(code, code)


def unavailable(code: str | None) -> str:
    if code is None:
        return ''
    if code.startswith('STATE_'):
        return state(code.removeprefix('STATE_'))
    return UNAVAILABLE.get(code, code)


def detail(code: str) -> str:
    return DETAILS.get(code, code)


def command_status(status: str, outcome: str | None) -> str:
    text = COMMAND_STATUS.get(status, status)
    return f'{text} ({outcome})' if outcome else text


def age(seconds: float | None) -> str:
    if seconds is None:
        return '보고 없음'
    if seconds < 120:
        return f'{seconds:.0f}초 전'
    if seconds < 7200:
        return f'{seconds / 60:.0f}분 전'
    return '오래전'
