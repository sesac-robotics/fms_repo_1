"""Derive real-hardware Nav2 parameters from the published simulation settings."""

from pathlib import Path

import yaml


def build_config(maps: Path, output: Path) -> Path:
    config = yaml.safe_load((maps / 'nav2_simulation_reference.yaml').read_text())

    def real_time(value: dict) -> None:
        for key, child in value.items():
            if key == 'use_sim_time':
                value[key] = False
            elif isinstance(child, dict):
                real_time(child)

    real_time(config)
    route = config['route_server']['ros__parameters']
    route.update(route_frame='track_map', global_frame='track_map')
    controller = config['controller_server']['ros__parameters']
    controller['odom_topic'] = '/odom'
    controller['failure_tolerance'] = 0.0
    controller['FollowPath']['desired_linear_vel'] = 0.05
    controller['FollowPath']['regulated_linear_scaling_min_speed'] = 0.02
    controller['FollowPath']['min_approach_linear_velocity'] = 0.01
    controller['FollowPath']['use_collision_detection'] = True
    controller['goal_checker']['xy_goal_tolerance'] = 0.02
    costmap = config['local_costmap']['local_costmap']['ros__parameters']
    costmap['global_frame'] = 'track_map'
    costmap['footprint'] = '[[0.06,0.06],[0.06,-0.06],[-0.076,-0.06],[-0.076,0.06]]'
    costmap['footprint_padding'] = 0.005
    smoother = config['velocity_smoother']['ros__parameters']
    smoother.update(
        max_velocity=[0.05, 0.0, 0.6],
        min_velocity=[0.0, 0.0, -0.6],
        odom_topic='/odom',
        velocity_timeout=0.25,
    )
    monitor = config['collision_monitor']['ros__parameters']
    monitor.update(
        cmd_vel_in_topic='/amode/cmd_vel_smoothed',
        cmd_vel_out_topic='/amode/cmd_vel_safe',
        source_timeout=0.5,
        stop_pub_timeout=1.0,
        state_topic='/amode/collision_monitor_state',
    )
    monitor['scan']['topic'] = '/scan'
    monitor['StopZone']['points'] = (
        '[[0.13,0.08],[0.13,-0.08],[-0.09,-0.08],[-0.09,0.08]]'
    )
    output.write_text(yaml.safe_dump({'amode_trial': config}))
    return output
