"""Transient staff state for one presentation. Only observed points are replayed."""

from collections import OrderedDict
from dataclasses import replace
from datetime import UTC, datetime

from amode_map.f17 import MAP_ID, VERSION

from amo_main_control.adapters.mock.accounts import MemoryAccounts
from amo_main_control.application.administration import Conflict, Row, Search, approval
from amo_main_control.application.auth import Principal
from amo_main_control.application.ports import OperationsReader

_LABELS = {
    'overview': ('운영 현황', 'Operations', '运营概览'),
    'trips': ('운행 이력', 'Trip history', '行程记录'),
    'customers': ('고객별 이용 현황', 'Customers', '客户活动'),
    'members': ('회원·권한', 'Members and roles', '成员与权限'),
    'codes': ('운영 코드', 'Operation codes', '运营代码'),
    'tests': ('시험 결과', 'Test results', '测试结果'),
    'logs': ('운영·감사 이력', 'Operations and audit', '运营与审计'),
    'scenarioReview': ('시나리오 검토', 'Scenario review', '场景回放'),
    'menu': ('메뉴 관리', 'Menu management', '菜单管理'),
    'settings': ('설정', 'Settings', '设置'),
}


class DemoAdministration:
    """One account lock protects related sessions, audit, menu and replay data."""

    def __init__(self, accounts: MemoryAccounts, operations: OperationsReader) -> None:
        self.accounts = accounts
        self.operations = operations
        self._menu = {
            key: dict(
                key=key,
                labelKo=ko,
                labelEn=en,
                labelZh=zh,
                visible=True,
                position=i * 10,
            )
            for i, (key, (ko, en, zh)) in enumerate(_LABELS.items(), 1)
        }
        self._audit: list[Row] = []
        self._paths: OrderedDict[int, list[Row]] = OrderedDict()

    def member(self, account_id: int) -> Row:
        with self.accounts.lock:
            a = self.accounts.accounts.get(account_id)
            if not a:
                raise Conflict
            return dict(
                id=a.id,
                email=a.email,
                name=a.name,
                role=a.role,
                status=a.status,
                googleLinked=False,
                hasOperator=False,
            )

    def register(self, email: str, name: str, password: str) -> Row:
        with self.accounts.lock:
            if self.accounts.find_by_email(email):
                raise Conflict
            return self.member(
                self.accounts.add(email, name, 'OPERATOR', password, 'PENDING').id
            )

    def members(self, query: Search, newest: bool) -> list[Row]:
        with self.accounts.lock:
            rows = [self.member(i) for i in self.accounts.accounts]
        rows = [
            r for r in rows if query.q.lower() in ' '.join(map(str, r.values())).lower()
        ]
        rows.sort(key=lambda r: -r['id'] if newest else r['name'].lower())
        return rows[query.offset : query.offset + query.limit + 1]

    def _record(self, actor: Principal, target: int | None, action: str) -> None:
        self._audit.append(
            dict(
                id=len(self._audit) + 1,
                time=datetime.now(UTC).isoformat(),
                actor=self.member(actor.account_id)['name'],
                member=self.member(target)['name'] if target else None,
                action=action,
            )
        )

    def approve(
        self, actor: Principal, target: int, approved: bool, role: str | None
    ) -> None:
        with self.accounts.lock:
            status, role = approval(actor, self.member(target), approved, role)
            accounts = self.accounts.accounts
            accounts[target] = replace(accounts[target], status=status, role=role)
            for key, (account_id, _, _) in self.accounts.sessions.items():
                if account_id == target:
                    self.accounts.revoke(key, datetime.now(UTC))
            self._record(actor, target, f'{status} {role}')

    def menu(self) -> list[Row]:
        with self.accounts.lock:
            return sorted(self._menu.values(), key=lambda r: r['position'])

    def update_menu(self, actor: Principal, item: Row) -> None:
        with self.accounts.lock:
            if item['key'] not in self._menu:
                raise Conflict
            self._menu[item['key']] = item
            self._record(actor, None, 'MENU_UPDATED ' + item['key'])

    def history(self, kind: str, query: Search) -> Row:
        source = 'requests' if kind == 'trip-history' else kind
        with self.accounts.lock:
            rows = (
                self._audit[::-1]
                if kind == 'audit'
                else self.operations().get(source, [])
            )
        matches = []
        for row in rows:
            if query.service and row.get('serviceType') != query.service:
                continue
            if query.q.lower() not in ' '.join(map(str, row.values())).lower():
                continue
            if query.start or query.end:
                time = datetime.fromisoformat(
                    row.get('time') or row.get('receivedAt') or row['issuedAt']
                )
                if (query.start and time < query.start) or (
                    query.end and time >= query.end
                ):
                    continue
            matches.append(row)
        return {
            'rows': matches[query.offset : query.offset + query.limit],
            'matching': len(matches),
        }

    def overview(self) -> Row:
        snapshot = self.operations()
        vehicles = {v['vehicleNo']: v for v in snapshot.get('vehicles', [])}
        with self.accounts.lock:
            for ride in snapshot.get('requests', []):
                v = vehicles.get(ride['vehicleNo'])
                if v and v.get('xM') is not None and v.get('yM') is not None:
                    points = self._paths.setdefault(ride['id'], [])
                    point = {'xM': v['xM'], 'yM': v['yM']}
                    if len(points) < 2001 and (not points or points[-1] != point):
                        points.append(point)
                    if len(self._paths) > 100:
                        self._paths.popitem(last=False)
        return {'demo': True, 'tests': [], 'vision': [], **snapshot}

    def route(self, request_id: int) -> Row:
        view = self.operations()
        events = [r for r in view.get('events', []) if r.get('requestId') == request_id]
        with self.accounts.lock:
            points = list(self._paths.get(request_id, []))
        if not points and not any(
            r['id'] == request_id for r in view.get('requests', [])
        ):
            raise LookupError
        return dict(
            requestId=request_id,
            mapVersion=VERSION,
            frameId=MAP_ID,
            segments=[points[:2000]] if points else [],
            events=events[::-1],
            truncated=len(points) > 2000,
        )
