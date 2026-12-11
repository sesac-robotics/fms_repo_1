"""Simulated depot and SignalKit sensors on the trial's private ROS topics."""

import json
from collections import deque

from amo_main_control.adapters.ros.depot import DepotLink
from amo_main_control.adapters.ros.signals import SignalLink
from amo_main_control.application.fms import Fms
from amo_msgs.msg import SlotEvent, SlotReserve
from cars import Car
from clients import staff_call
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import String
from transport import Network, stamp


async def check_board(net: Network, link: SignalLink, port: int, token: str) -> None:
    """Verify a staff command, then send a distinct IF-11 sensor report."""
    received = deque()
    node = net.board
    node.create_subscription(
        String, 'traffic_light_1/cmd', lambda msg: received.append(msg), 10
    )
    qos = QoSProfile(depth=5, reliability=ReliabilityPolicy.BEST_EFFORT)
    state = node.create_publisher(String, 'traffic_light_1/state', qos)
    await net.until(
        lambda: state.get_subscription_count()
        and link.publisher.get_subscription_count(),
        'signal discovery',
    )
    reply = await staff_call(
        port, '/api/signals/SIG-01/commands', token, {'command': 'HOLD ALL_RED'}
    )
    assert reply['commandId'] > 0
    await net.until(lambda: bool(received), 'board command')
    cmd = received.popleft().data
    assert cmd == 'HOLD ALL_RED' and link.pending
    state.publish(
        String(
            data=json.dumps(
                dict(
                    signalId='SIG-01',
                    seq=1,
                    phase='ALL_RED',
                    mode='HOLD',
                    holdTarget='ALL_RED',
                    remainingMs=0,
                    uptimeMs=2000,
                    planMs=[10000, 10000, 3000, 2000, 3000, 0],
                    planPending=False,
                    lastCommand=cmd,
                    commandResult='ACCEPTED',
                )
            )
        )
    )
    await net.until(lambda: link.pending is None, 'signal acknowledgement')


async def check_depot(net: Network, fms: Fms, car: Car) -> None:
    """Exercise a sensor sequence independently of the prior depot arrival."""
    vehicle = car.taxi.vehicle
    link = DepotLink(net.depot_control, fms.depot)
    pending = deque()
    net.depot.create_subscription(
        SlotReserve, 'depot/reserve', lambda msg: pending.append(msg), 10
    )
    sensor = net.depot.create_publisher(SlotEvent, 'depot/slot_event', 50)
    await net.until(
        lambda: link.publisher.get_subscription_count()
        and sensor.get_subscription_count(),
        'depot discovery',
    )
    ident = link.reserve(vehicle, 'CHARGE-TEST', 'CHARGE')
    await net.until(lambda: bool(pending), 'reservation')
    reserve = pending.popleft()
    assert (reserve.facility_use_id, reserve.vehicle_id, reserve.purpose) == (
        ident,
        vehicle,
        'CHARGE',
    )
    use = fms.store.allocations[ident]
    assert use.entered is None

    async def send(kind: str, status: str):
        sensor.publish(
            SlotEvent(
                event_key='demo-' + kind,
                place_key=reserve.place_key,
                vehicle_id=vehicle,
                type=kind,
                occurred_at=stamp(),
            )
        )
        await net.until(lambda: use.status == status, kind)

    await send('OCCUPIED', 'OCCUPIED')
    await send('CHARGE_STARTED', 'CHARGING')
    car.change('CHARGING')
    await net.until(lambda: fms.store.vehicles[vehicle].state == 'CHARGING', 'charging')
    await send('CHARGE_ENDED', 'ENDED')
    assert fms.store.current_use(vehicle) is use and use.released is None
    await send('RELEASED', 'RELEASED')
    car.change('IDLE')
    await net.until(
        lambda: fms.store.vehicles[vehicle].state == 'IDLE', 'return to service'
    )
    assert use.allocated < use.entered < use.released
