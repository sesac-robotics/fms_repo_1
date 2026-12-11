"""IF-10 relative ROS topics. The caller owns the node and its executor."""

from datetime import UTC, datetime, timedelta

from amo_msgs.msg import SlotEvent, SlotReserve
from rclpy.node import Node

from amo_main_control.application.depot import Depot


class DepotLink:
    def __init__(self, node: Node, depot: Depot):
        self.depot = depot
        self.publisher = node.create_publisher(SlotReserve, 'depot/reserve', 10)
        self.log = node.get_logger()
        node.create_subscription(SlotEvent, 'depot/slot_event', self._receive, 50)

    def reserve(self, vehicle_id: int, place: str, purpose: str) -> int:
        """Record a reservation then publish it. Never infer sensor confirmation."""
        if not self.publisher.get_subscription_count():
            raise ConnectionError('No depot listener')
        use = self.depot.reserve(vehicle_id, place, purpose)
        self.publisher.publish(
            SlotReserve(
                facility_use_id=use.id,
                place_key=place,
                vehicle_id=vehicle_id,
                purpose=purpose,
            )
        )
        return use.id

    def _receive(self, msg: SlotEvent) -> None:
        t = msg.occurred_at
        try:
            if not 0 <= t.nanosec < 10**9:
                raise ValueError('Invalid nanoseconds')
            at = datetime.fromtimestamp(t.sec, UTC) + timedelta(
                microseconds=t.nanosec // 1000
            )
            self.depot.observe(
                msg.vehicle_id, msg.place_key, msg.event_key, msg.type, at
            )
        except ValueError as error:
            self.log.warning(str(error))
