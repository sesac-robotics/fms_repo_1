"""Private, non-actuating ROS network and bounded waits for one fleet trial."""

import asyncio
import os
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event

from builtin_interfaces.msg import Time
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node


def stamp() -> Time:
    """Return the current UTC time as ROS seconds and nanoseconds."""
    sec, ns = divmod(time.time_ns(), 10**9)
    return Time(sec=sec, nanosec=ns)


class Network:
    """Keep each vehicle, the depot and SignalKit on separate test domains."""

    def __init__(self, stack: ExitStack):
        if os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') != 'LOCALHOST':
            raise RuntimeError('Use localhost discovery only')
        self.executors = []
        self.workers = []
        self.namespace = f'/trial_{uuid.uuid4().hex}'
        self.controls = {}
        self.cars = []
        for i in range(1, 5):
            control, car = self._pair(stack, 90 + i, 'vehicle')
            self.controls[f'TEST-{i:02}'] = control
            self.cars.append(car)
        self.depot_control, self.depot = self._pair(stack, 95, 'depot')
        self.signal_control, self.board = self._pair(stack, 96, 'signal')

    def _pair(self, stack: ExitStack, domain: int, name: str) -> tuple[Node, Node]:
        ctx = Context()
        ctx.init(args=[], domain_id=domain)
        stack.callback(ctx.shutdown)
        executor = SingleThreadedExecutor(context=ctx)
        self.executors.append(executor)
        stack.callback(executor.shutdown)
        namespace = self.namespace if name == 'signal' else self.namespace + '/amo'

        def node(label: str) -> Node:
            n = Node(
                f'{label}_{domain}',
                namespace=namespace,
                context=ctx,
                use_global_arguments=False,
            )
            stack.callback(n.destroy_node)
            executor.add_node(n)
            stack.callback(executor.remove_node, n)
            return n

        return node('control'), node(name)

    def start(self, stack: ExitStack) -> None:
        """Spin one thread per domain. Stop workers before releasing any node."""
        stop = Event()

        def spin(executor: SingleThreadedExecutor):
            while not stop.is_set():
                executor.spin_once(timeout_sec=0.03)

        pool = stack.enter_context(ThreadPoolExecutor(max_workers=len(self.executors)))
        self.workers = [pool.submit(spin, executor) for executor in self.executors]

        def finish():
            stop.set()
            for job in self.workers:
                job.result(timeout=6)

        stack.callback(finish)

    async def until(
        self, done: Callable[[], bool], reason: str, seconds: float = 6
    ) -> None:
        """Spin without blocking HTTP and TCP. On timeout name the missing evidence."""
        end = time.monotonic() + seconds
        while not done():
            if time.monotonic() >= end:
                raise TimeoutError(reason)
            for task in self.workers:
                if task.done():
                    task.result()
            await asyncio.sleep(0.01)
