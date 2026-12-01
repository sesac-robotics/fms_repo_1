"""Start Nav2 (AMCL, RPP) on the AMoDE map with the package parameters."""

from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchContext, LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    OpaqueFunction,
)
from launch.launch_description_sources import AnyLaunchDescriptionSource
from launch.logging import get_logger
from launch.substitutions import LaunchConfiguration
from launch_ros.substitutions import FindPackageShare

from amode_driving.nav2_params import build_params_file

GENERATED_PARAMS = Path('/tmp/amode_nav2.yaml')


def _include_nav2(context: LaunchContext) -> list[IncludeLaunchDescription]:
    # Packages are resolved here, at launch time, so --show-args works off the robot.
    nav = Path(get_package_share_directory('pinky_navigation'))
    share = Path(get_package_share_directory('amode_driving'))
    params_file = LaunchConfiguration('params_file').perform(context)
    if not params_file:
        # Pinky defaults plus the AMoDE overrides, rebuilt on every launch.
        generated, skipped = build_params_file(
            nav / 'params' / 'nav2_params.yaml',
            share / 'config' / 'amode_nav2_overrides.yaml',
            GENERATED_PARAMS,
        )
        params_file = str(generated)
        if skipped:
            # The Pinky defaults may have changed; warn but keep launching.
            names = ', '.join('.'.join(path) for path in skipped)
            get_logger('amode_nav').warning(
                f'Nav2 keys to delete were not in the defaults: {names}'
            )
    # Composition hangs on the Pi; run the Nav2 servers as separate processes.
    return [
        IncludeLaunchDescription(
            AnyLaunchDescriptionSource(str(nav / 'launch' / 'bringup_launch.xml')),
            launch_arguments={
                'map': LaunchConfiguration('map').perform(context),
                'params_file': params_file,
                'use_composition': 'False',
            }.items(),
        )
    ]


def generate_launch_description() -> LaunchDescription:
    share = FindPackageShare('amode_driving')
    map_arg = DeclareLaunchArgument(
        'map',
        default_value=[share, '/config/maps/test_map/map.yaml'],
    )
    params_arg = DeclareLaunchArgument(
        'params_file',
        default_value='',
        description='Nav2 params; empty builds /tmp/amode_nav2.yaml from defaults',
    )
    return LaunchDescription(
        [map_arg, params_arg, OpaqueFunction(function=_include_nav2)]
    )
