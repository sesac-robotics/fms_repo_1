"""Start the manual-pose trial; physical output remains opt-in."""

import tempfile
from pathlib import Path

from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    EmitEvent,
    IncludeLaunchDescription,
    OpaqueFunction,
)
from launch.conditions import IfCondition
from launch.events import Shutdown
from launch.launch_description_sources import AnyLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare

from amode_manual_trial.nav_config import build_config
from amode_manual_trial.runtime_graph import write_runtime_geojson


def start(context):
    maps = Path(LaunchConfiguration('maps_dir').perform(context))
    directory = Path(tempfile.mkdtemp(prefix='amode-trial-launch-'))
    params = build_config(maps, directory / 'real_nav2.yaml')
    graph = directory / 'initial.geojson'
    write_runtime_geojson(
        maps / 'all_lanes_drawing_odom.geojson', graph, set(), frame='track_map'
    )
    shutdown = [EmitEvent(event=Shutdown(reason='Trial component exited'))]
    enabled = ParameterValue(LaunchConfiguration('motion_enabled'), value_type=bool)
    unrestricted = ParameterValue(
        LaunchConfiguration('unrestricted_goals'), value_type=bool
    )
    direct = ParameterValue(LaunchConfiguration('direct_trial'), value_type=bool)
    nodes = [
        IncludeLaunchDescription(
            AnyLaunchDescriptionSource(
                [FindPackageShare('amode_manual_trial'), '/launch/hardware.launch.py']
            ),
            condition=IfCondition(LaunchConfiguration('hardware_bringup')),
        ),
        Node(
            package='nav2_route',
            executable='route_server',
            name='route_server',
            namespace='amode_trial',
            parameters=[str(params), {'graph_filepath': str(graph)}],
            on_exit=shutdown,
            output='screen',
        ),
        Node(
            package='nav2_controller',
            executable='controller_server',
            name='controller_server',
            namespace='amode_trial',
            parameters=[str(params)],
            remappings=[('cmd_vel', '/amode/cmd_vel_nav')],
            on_exit=shutdown,
        ),
        Node(
            package='nav2_velocity_smoother',
            executable='velocity_smoother',
            name='velocity_smoother',
            namespace='amode_trial',
            parameters=[str(params)],
            remappings=[
                ('cmd_vel', '/amode/cmd_vel_nav'),
                ('cmd_vel_smoothed', '/amode/cmd_vel_smoothed'),
            ],
            on_exit=shutdown,
        ),
        Node(
            package='nav2_collision_monitor',
            executable='collision_monitor',
            name='collision_monitor',
            namespace='amode_trial',
            parameters=[str(params)],
            on_exit=shutdown,
        ),
        Node(
            package='nav2_lifecycle_manager',
            executable='lifecycle_manager',
            name='lifecycle_manager',
            namespace='amode_trial',
            parameters=[
                {
                    'autostart': False,
                    'use_sim_time': False,
                    'node_names': [
                        'route_server',
                        'controller_server',
                        'velocity_smoother',
                        'collision_monitor',
                    ],
                }
            ],
        ),
        Node(
            package='amode_manual_trial',
            executable='trial_guard',
            parameters=[{'motion_enabled': enabled}],
            on_exit=shutdown,
            output='screen',
        ),
        Node(
            package='amode_manual_trial',
            executable='trial_manager',
            parameters=[
                {
                    'motion_enabled': enabled,
                    'maps_dir': str(maps),
                    'unrestricted_goals': unrestricted,
                    'direct_trial': direct,
                }
            ],
            # Direct trial keeps only the original graph segments.
            on_exit=shutdown,
            output='screen',
        ),
    ]
    return nodes


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                'maps_dir', default_value=str(Path.home() / 'amode_maps/amode_20261201')
            ),
            DeclareLaunchArgument('motion_enabled', default_value='false'),
            DeclareLaunchArgument('unrestricted_goals', default_value='false'),
            DeclareLaunchArgument('direct_trial', default_value='false'),
            DeclareLaunchArgument('hardware_bringup', default_value='false'),
            OpaqueFunction(function=start),
        ]
    )
