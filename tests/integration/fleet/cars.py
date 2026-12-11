"""Four test registrations with separate command queues and report streams."""

import json
import time
from collections import deque

from amo_main_control.adapters.ros.vehicle_link import STATUS
from amo_msgs.msg import CommandResult, VehicleCommand, VehicleEvent, VehicleStatus
from amo_msgs.srv import RegisterVehicle
from amode_drive.ros.taxi import Taxi
from amode_drive.sim.taxi import run_mission
from amode_map.graph import RoadGraph
from rclpy.node import Node
from transport import Network, stamp


class Car:
    def __init__(
        self,
        node: Node,
        graph: RoadGraph,
        identity: RegisterVehicle.Response,
        place: str,
    ):
        self.taxi = Taxi(graph, identity.vehicle_id, identity.epoch, place)
        self.prefix = f'vehicle_{identity.vehicle_id}/'
        self.queue = deque()
        self.events = node.create_publisher(VehicleEvent, self.prefix + 'event', 50)
        self.results = node.create_publisher(
            CommandResult, self.prefix + 'cmd_result', 10
        )
        self.status = node.create_publisher(
            VehicleStatus, self.prefix + 'status', STATUS
        )
        self.commands = node.create_subscription(
            VehicleCommand, self.prefix + 'cmd', lambda msg: self.queue.append(msg), 10
        )
        self.sample = self.result_seq = 0
        lane, s = graph.access(place)
        self.pose = graph.lanes[lane].at(s)
        self.dispatch = 0
        self.speed = 0.0
        node.create_timer(1.0, self.report)

    def report(self) -> None:
        """Publish measured position and synthetic battery level for this test car."""
        self.sample += 1
        x, y, yaw = self.pose
        self.status.publish(
            VehicleStatus(
                vehicle_id=self.taxi.vehicle,
                epoch=self.taxi.epoch,
                seq=self.sample,
                observed_at=stamp(),
                state=self.taxi.state,
                dispatch_id=self.dispatch,
                battery_pct=90.0,
                x_m=x,
                y_m=y,
                yaw_rad=yaw,
                speed_mps=self.speed,
            )
        )

    def _reply(self, c: VehicleCommand, result: str) -> None:
        self.result_seq += 1
        self.results.publish(
            CommandResult(
                vehicle_id=self.taxi.vehicle,
                epoch=self.taxi.epoch,
                command_id=c.command_id,
                result=result,
                stamp=stamp(),
                seq=self.result_seq,
            )
        )

    def execute(self, target: str) -> int:
        """Exercise the JSON adapter and the driving brain for one command."""
        cmd = self.queue.popleft()
        assert (cmd.target_place_key or cmd.wait_mode) == target
        mission = self.taxi.accept(cmd, time.time_ns())
        self.dispatch = cmd.dispatch_id
        self._reply(cmd, 'ACCEPTED')
        if mission is None:
            self.events.publish(self.taxi.waiting(stamp()))
        else:
            for raw in run_mission(mission):
                doc = json.loads(raw)
                self.pose = (doc['xM'], doc['yM'], doc['yawRad'])
                self.speed = doc['speedMps']
                for event in self.taxi.observe(raw, time.time_ns()):
                    self.events.publish(event)
            assert self.taxi.arrived
        self._reply(cmd, 'COMPLETED')
        self.report()
        return cmd.command_id

    def change(self, state: str) -> None:
        """Report a simulated facility transition independently of the slot sensor."""
        self.taxi.sequence += 1
        self.events.publish(
            VehicleEvent(
                vehicle_id=self.taxi.vehicle,
                epoch=self.taxi.epoch,
                seq=self.taxi.sequence,
                type='STATE_CHANGED',
                event_key='bay-' + state,
                state_from=self.taxi.state,
                state_to=state,
                occurred_at=stamp(),
            )
        )
        self.taxi.state = state
        self.report()


async def register(net: Network, graph: RoadGraph) -> list[Car]:
    """Register four simulation vehicles and wait for all topic matches."""
    cars = []
    for i, (node, place) in enumerate(
        zip(net.cars, ('S3', 'S4', 'S2', 'DEPOT'), strict=True), 1
    ):
        client = node.create_client(RegisterVehicle, 'register')
        await net.until(client.service_is_ready, 'registration service')
        wrong = client.call_async(
            RegisterVehicle.Request(vehicle_no=f'TEST-{i % 4 + 1:02}', state='IDLE')
        )
        await net.until(wrong.done, 'wrong-domain rejection')
        assert wrong.result().vehicle_id == 0 and not wrong.result().epoch
        future = client.call_async(
            RegisterVehicle.Request(vehicle_no=f'TEST-{i:02}', state='IDLE')
        )
        await net.until(future.done, 'registration response')
        identity = future.result()
        assert identity.vehicle_id and identity.epoch
        car = Car(node, graph, identity, place)
        cars.append(car)
        await net.until(
            lambda car=car: car.commands.get_publisher_count()
            and all(
                p.get_subscription_count()
                for p in (car.results, car.events, car.status)
            ),
            'vehicle topics',
        )
        car.report()
    return cars
