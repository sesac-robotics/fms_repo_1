"""IF-04/05 topics on caller-owned Jazzy nodes. No actuator publishers."""

from collections.abc import Callable
from datetime import datetime, timedelta

from amo_msgs.msg import CommandResult, VehicleCommand, VehicleEvent, VehicleStatus
from amo_msgs.srv import RegisterVehicle
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy

from amo_main_control.adapters.ros import vehicle_wire as wire
from amo_main_control.application import messages
from amo_main_control.application.fms import Fms

STATUS = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)


class RosVehicleLink:
    """One node per vehicle number. Bind the fleet before spinning the executors."""

    def __init__(
        self, nodes: dict[str, Node], now: Callable[[], datetime], max_age: timedelta
    ):
        if max_age <= timedelta(0):
            raise ValueError('Expected positive report age')
        self.nodes, self.now, self.max_age = dict(nodes), now, max_age
        self._commands = {}

    def attach(self, fms: Fms) -> None:
        """Bind known vehicles only. Topics are relative to the node namespace."""
        if self._commands or not fms.store.vehicles:
            raise ValueError('Attach once with a nonempty fleet')

        vehicles = list(fms.store.vehicles.values())
        if set(self.nodes) != {v.vehicle_no for v in vehicles} or len(
            {node.context.get_domain_id() for node in self.nodes.values()}
        ) != len(vehicles):
            raise ValueError('Require one distinct ROS domain per configured vehicle')
        for car in vehicles:
            self._bind(self.nodes[car.vehicle_no], car.id, car.vehicle_no, fms)
        self.nodes[vehicles[0].vehicle_no].create_timer(1.0, fms.tick)

    def _bind(self, node: Node, vehicle_id: int, number: str, fms: Fms) -> None:
        def register(request, response):
            if request.vehicle_no != number:
                return response
            return wire.register_vehicle(request, fms.links)

        node.create_service(RegisterVehicle, 'register', register)
        reports = fms.reports
        prefix = f'vehicle_{vehicle_id}/'
        self._commands[vehicle_id] = node.create_publisher(
            VehicleCommand, prefix + 'cmd', 10
        )

        def subscribe(cls, topic, qos, decode, handle):
            def receive(msg):
                if msg.vehicle_id != vehicle_id:
                    node.get_logger().warning('Wrong vehicle on ' + topic)
                    return
                try:
                    report = decode(msg, now=self.now(), max_age=self.max_age)
                except ValueError as error:
                    node.get_logger().warning(f'Rejected {topic}: {error}')
                    return
                handle(report)

            node.create_subscription(cls, prefix + topic, receive, qos)

        subscribe(
            CommandResult,
            'cmd_result',
            10,
            wire.result_report,
            reports.on_command_result,
        )
        subscribe(VehicleEvent, 'event', 50, wire.event_report, reports.on_event)
        subscribe(
            VehicleStatus, 'status', STATUS, wire.status_report, reports.on_status
        )

    def send(self, command: messages.VehicleCommand) -> None:
        """Publish one valid command or fail the FMS send on unknown links."""
        publisher = self._commands[command.vehicle_id]
        if not publisher.get_subscription_count():
            raise ConnectionError('Vehicle listener unavailable')
        publisher.publish(wire.command_message(command, now=self.now()))
