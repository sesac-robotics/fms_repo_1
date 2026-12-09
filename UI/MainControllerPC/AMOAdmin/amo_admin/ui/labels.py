"""Korean screen text for the codes the server sends.

Unknown codes are shown as they are, so a new server value is never hidden.
"""

from __future__ import annotations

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
    'PASSENGER_ON_BOARD': '승객이 타고 있어 회수할 수 없습니다.',
    'VEHICLE_LINK_NOT_READY': '서버에 차량 연결이 없습니다(시뮬레이션 또는 ROS 2 필요).',
    'NOT_FOUND': '없는 차량입니다.',
    'UNAUTHORIZED': '이메일 또는 비밀번호가 맞지 않습니다.',
    'DATABASE_UNAVAILABLE': '서버가 DB에 연결하지 못했습니다.',
    'NO_ANSWER': '서버가 응답하지 않습니다. 주소와 서버 실행을 확인하세요.',
}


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
