"""Local IF-04/05 vehicle transport. Startup never provisions or enables vehicles."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from threading import Event

from amo_main_control.application.fms import Fms
from amo_main_control.application.ports import RouteEstimator
from amo_main_control.application.store import Store


def domains(config: str, store: Store) -> dict[str, int]:
    """Require one distinct ROS domain per known database vehicle."""
    result = {}
    for entry in config.split(','):
        number, _, raw = entry.strip().partition(':')
        if not number or not raw.isdecimal() or number in result:
            raise ValueError('Expected comma-separated VEHICLE:DOMAIN pairs')
        domain = int(raw)
        if domain > 232 or domain in result.values():
            raise ValueError('Expected distinct ROS domains in 0..232')
        result[number] = domain
    if set(result) != {v.vehicle_no for v in store.vehicles.values()}:
        raise ValueError('ROS vehicles must match the registered database fleet')
    return result


def start_fleet(
    config: str, store: Store, routes: RouteEstimator, stack: ExitStack
) -> Fms:
    """Own local ROS nodes and workers until the caller closes the stack."""
    mapping = domains(config, store)
    if (
        os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') != 'LOCALHOST'
        or os.environ.get('ROS_STATIC_PEERS')
        or os.environ.get('ROS_DISCOVERY_SERVER')
    ):
        raise ValueError('Use ROS local discovery without remote peers')
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node

    from amo_main_control.adapters.ros.vehicle_link import RosVehicleLink

    nodes, executors = {}, []
    for number, domain in mapping.items():
        context = Context()
        context.init(args=[], domain_id=domain)
        stack.callback(context.shutdown)
        node = Node(
            f'main_control_{domain}',
            namespace='/amo',
            context=context,
            use_global_arguments=False,
        )
        stack.callback(node.destroy_node)
        executor = SingleThreadedExecutor(context=context)
        stack.callback(executor.shutdown)
        executor.add_node(node)
        stack.callback(executor.remove_node, node)
        nodes[number] = node
        executors.append(executor)

    def now() -> datetime:
        return datetime.now(UTC)

    link = RosVehicleLink(nodes, now, timedelta(seconds=2))
    fms = Fms(link, routes, now, store=store)
    link.attach(fms)
    with store.transaction():
        for vehicle in store.vehicles.values():
            vehicle.connected = False
            if vehicle.epoch:
                vehicle.awaiting_restart = True

    stop = Event()

    def spin(worker: SingleThreadedExecutor) -> None:
        while not stop.is_set():
            worker.spin_once(timeout_sec=0.05)

    pool = stack.enter_context(ThreadPoolExecutor(max_workers=len(executors)))
    jobs = [pool.submit(spin, executor) for executor in executors]

    def finish() -> None:
        stop.set()
        for job in jobs:
            job.result(timeout=6)

    stack.callback(finish)
    return fms
