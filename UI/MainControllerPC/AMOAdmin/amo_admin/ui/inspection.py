"""Read-only vehicle details from IF-03. Never infer eligibility from location."""

from datetime import UTC, datetime

from amo_admin.model import Bay, Request, Snapshot, Vehicle
from amo_admin.ui import labels, services
from amo_admin.ui.style import STALE_S

Rows = list[tuple[str, str]]
LEVELS = {'OK': '정상', 'LOW': '부족', 'CRITICAL': '매우 부족', 'UNKNOWN': '미확인'}
BAY_STATES = {
    'RESERVED': '예약',
    'OCCUPIED': '입차 확인',
    'CHARGING': '충전 중',
    'ENDED': '충전 종료 · 출차 대기',
    'FAULT': '충전 오류',
}
MISSING = '—'


def _time(stamp: datetime | None) -> str:
    return stamp.astimezone().strftime('%Y-%m-%d %H:%M:%S %Z') if stamp else MISSING


def _value(number: float | None, unit: str) -> str:
    return f'{number:.3f} {unit}' if number is not None else MISSING


def _duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return MISSING
    minutes, rest = divmod(round(seconds), 60)
    return f'{minutes}분 {rest}초' if minutes else f'{rest}초'


def current_ride(snapshot: Snapshot, car: Vehicle) -> Request | None:
    """Join a car to an active assignment only."""
    return next(
        (
            r
            for r in snapshot.requests
            if r.vehicle_no == car.number and r.status in {'ASSIGNED', 'IN_PROGRESS'}
        ),
        None,
    )


def bay_summary(bay: Bay) -> str:
    """Name the allocated place and last confirmed charger or parking status."""
    purpose = {'CHARGE': '충전', 'PARK': '주차'}.get(
        bay.purpose, bay.purpose or MISSING
    )
    status = BAY_STATES.get(bay.status, bay.status or '미확인')
    return f'{purpose} 칸 {labels.place(bay.place)}  ·  {status}'


def warning(car: Vehicle) -> str:
    """List current alerts independently of the historical event log."""
    issues = []
    if car.charger_fault:
        issues.append('충전 오류')
    if car.needs_operator:
        issues.append('운영자 확인 필요')
    if car.stopped:
        issues.append(
            '정지 · ' + labels.STOP_REASONS.get(car.stop_reason, car.stop_reason)
        )
    if car.battery_level in ('LOW', 'CRITICAL'):
        issues.append('배터리 ' + LEVELS[car.battery_level])
    return '  ·  '.join(issues)


def telemetry(car: Vehicle, now: datetime) -> Rows:
    """Show the last pose in map metres, separate from the last communication."""
    position = MISSING
    if car.x_m is not None and car.y_m is not None:
        position = f'X {car.x_m:.4f} m    Y {car.y_m:.4f} m'
        if (
            car.connection != 'CONNECTED'
            or not car.position_at
            or (now - car.position_at).total_seconds() > STALE_S
        ):
            position += '  ·  최근값 확인 필요'
    level = LEVELS.get(car.battery_level, car.battery_level or MISSING)
    speed = _value(car.speed_mps, 'm/s')
    yaw = _value(car.yaw_rad, 'rad')
    charge = (
        f'{car.battery_percent:.1f}%' if car.battery_percent is not None else MISSING
    )
    return [
        ('위치', position),
        ('속도 · 방향', f'{speed}    {yaw}'),
        ('배터리', f'{charge}  ·  {_value(car.battery_voltage_v, "V")}  ·  {level}'),
        ('최근 보고', f'{_time(car.last_report_at)}  ·  {labels.age(car.age_s(now))}'),
        ('위치 수신', _time(car.position_at)),
        ('관제 상태', labels.state(car.status)),
        ('차량 보고 상태', labels.state(car.reported_state or MISSING)),
        ('상태 시작', _time(car.state_since)),
        (
            '정지 사유',
            labels.STOP_REASONS.get(car.stop_reason, car.stop_reason or MISSING),
        ),
        ('재출발 승인', '필요' if car.needs_operator else '요청 없음'),
        ('차량 ID', str(car.id)),
    ]


def assignment(car: Vehicle, ride: Request | None) -> Rows:
    """Report request and depot evidence without treating an ETA as a countdown."""
    reason = labels.unavailable(car.unavailable_reason) or '보고된 사유 없음'
    if (
        car.unavailable_reason == 'PAUSED'
        and car.bay
        and not (car.needs_operator or car.stopped)
    ):
        reason = (
            '충전 칸 해제 대기' if car.bay.purpose == 'CHARGE' else '주차 칸 해제 대기'
        )
    rows = [
        ('배차 설정', '켜짐' if car.dispatch_enabled else '꺼짐'),
        ('배차 제한', reason),
    ]
    if ride is None:
        rows.append(('현재 운행', '배정된 호출 없음'))
    else:
        rows.extend(
            [
                (
                    '서비스',
                    f'{services.name(ride)}  ·  {services.phase(ride)}',
                ),
                ('고객', ride.passenger_name or MISSING),
                ('구간', labels.route(ride)),
                ('호출 · 배차 ID', f'{ride.id}  ·  {ride.dispatch_id or MISSING}'),
                ('호출 접수', _time(ride.received_at)),
                ('차량 배정', _time(ride.assigned_at)),
                (
                    '배정 시 예상',
                    f'{services.stops(ride)[0]} 지점까지 {_duration(ride.pickup_eta_s)}',
                ),
            ]
        )
        if ride.service_type == 'RENT':
            rows.append(('대여 시간', _duration(ride.rental_duration_s)))
            if ride.rental_remaining_s is not None:
                rows.append(('남은 시간', _duration(ride.rental_remaining_s)))
    bay = car.bay
    rows.append(('차고', bay_summary(bay) if bay else '배정 정보 없음'))
    if bay:
        rows.extend(
            [('칸 예약', _time(bay.allocated_at)), ('입차 확인', _time(bay.entered_at))]
        )
    return rows


def history(snapshot: Snapshot, number: str) -> Rows:
    """Merge this car's commands and events, newest first in local time."""
    entries = []
    for event in snapshot.events:
        if event.vehicle != number:
            continue
        title = labels.EVENTS.get(event.type, event.type)
        detail = labels.EVENT_DETAILS.get(event.detail, event.detail or MISSING)
        ride = f' · 호출 #{event.request_id}' if event.request_id else ''
        entries.append((event.time, event.id, f'{title}  ·  {detail}{ride}'))
    for command in snapshot.commands:
        if command.vehicle != number:
            continue
        name = labels.COMMANDS.get(command.type, command.type)
        target = labels.target(command.target) if command.target else ''
        result = labels.command_status(command.status, command.outcome)
        text = f'명령 #{command.id}  ·  {name} {target}  ·  {result}'
        if command.settled_at:
            text += f'\n처리 {_time(command.settled_at)}'
        entries.append((command.issued_at, command.id, text))
    oldest = datetime.min.replace(tzinfo=UTC)
    entries.sort(key=lambda e: (e[0] or oldest, e[1]), reverse=True)
    return [
        (_time(stamp).replace(' ', '\n', 1), text) for stamp, _, text in entries
    ] or [('최근 기록', '이 차량의 수신 기록이 없습니다.')]
