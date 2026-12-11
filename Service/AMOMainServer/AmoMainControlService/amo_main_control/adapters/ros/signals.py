"""One IF-11 SignalKit connection per board. Use a caller-owned Jazzy node."""

import threading
import time
from datetime import UTC, datetime

from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

from amo_main_control.adapters.db.signals import BoardState, SignalRecords
from amo_main_control.domain.signals import Pending, check_command


class SignalLink:
    def __init__(self, node: Node, number: int, records: SignalRecords):
        if number not in range(1, 5):
            raise ValueError('Expected board 1 to 4')
        self.board = f'SIG-{number:02}'
        self.records = records
        self.pending: Pending | None = None
        self._lock = threading.Lock()
        self._log = node.get_logger()
        prefix = f'traffic_light_{number}/'
        self.publisher = node.create_publisher(String, prefix + 'cmd', 10)
        node.create_subscription(
            String,
            prefix + 'state',
            self._receive,
            QoSProfile(depth=5, reliability=ReliabilityPolicy.BEST_EFFORT),
        )
        node.create_timer(0.2, self._tick)

    def send(self, command: str, account_id: int) -> int:
        """Queue one authorized command. The echoed result is separate from phase."""
        check_command(command)
        with self._lock:
            if self.pending or not self.publisher.get_subscription_count():
                raise ConnectionError('Board busy or unavailable')
            ident = self.records.request(
                self.board, command, account_id, datetime.now(UTC)
            )
            self.pending = Pending(ident, command, time.monotonic())
            self.publisher.publish(String(data=command))
            return ident

    def _receive(self, msg: String) -> None:
        with self._lock:
            now = datetime.now(UTC)
            try:
                state = BoardState.model_validate_json(msg.data)
                if state.signalId != self.board or not self.records.save(state, now):
                    return
            except ValueError:
                self._log.warning('Rejected signal sample')
                return
            p = self.pending
            if p and time.monotonic() - p.start >= 10:
                self.records.finish(p.id, 'TIMEOUT', now)
                self.pending = None
            elif p and state.lastCommand == p.command and state.commandResult != 'NONE':
                self.records.finish(p.id, state.commandResult, now)
                self.pending = None

    def _tick(self) -> None:
        with self._lock:
            if not self.pending:
                return
            action = self.pending.poll(time.monotonic())
            if action == 'TIMEOUT':
                self.records.finish(self.pending.id, action, datetime.now(UTC))
                self.pending = None
            elif action == 'SEND':
                self.publisher.publish(String(data=self.pending.command))
