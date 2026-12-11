"""Drive mission JSON through the existing F-17 simulator without any motor I/O."""

import json
from collections.abc import Iterator
from time import time_ns

from amode_map.export import to_dict

from amode_drive.brain import Brain
from amode_drive.commands import parse
from amode_drive.plan import DriveMap
from amode_drive.sim.world import World


def run_mission(raw: str) -> Iterator[str]:
    """Yield measured departure and stopped arrival as JSON in map metres.

    A simulated leg starts at its source access point. Reject map mismatches,
    collision or failure to reach the destination in 180 simulated seconds.
    """
    road = DriveMap(to_dict())
    doc = json.loads(raw)
    if doc['mapId'] != road.graph.map_id or doc['mapVersion'] != road.graph.version:
        raise ValueError('Mission map mismatch')
    mission = parse(raw, frozenset(road.graph.lanes))
    if mission.cmd != 'start' or len(mission.stops) != 2:
        raise ValueError('Expected one drive leg')
    world = World(road)
    car = world.add_brain(mission.name, Brain(road), mission.stops, place_error=False)
    departed = False
    while world.t < 180:
        world.step()
        if world.collisions:
            raise RuntimeError('Simulated collision')
        if not car.last:
            continue
        done = car.brain.mission.done and car.v < 0.002 and car.last.state == 'arrived'
        if done or (not departed and car.v > 0.002 and car.last.state == 'drive'):
            yield json.dumps(
                dict(
                    mission=car.brain.mission.name,
                    state=car.last.state,
                    v=car.last.v,
                    odom_stale=False,
                    xM=car.pose[0],
                    yM=car.pose[1],
                    speedMps=car.v,
                    yawRad=car.pose[2],
                    observedNs=time_ns(),
                    mapId=road.graph.map_id,
                    mapVersion=road.graph.version,
                )
            )
            departed = True
        if done:
            return
    raise TimeoutError('Simulation did not reach the commanded stop')
