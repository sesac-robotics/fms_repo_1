"""Unchanged AMoDE sensors/EKF plus a base with command and motor watchdogs."""

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import EmitEvent, IncludeLaunchDescription
from launch.events import Shutdown
from launch.launch_description_sources import AnyLaunchDescriptionSource
from launch_ros.actions import Node


def generate_launch_description():
    description = get_package_share_directory('pinky_description')
    lidar = get_package_share_directory('sllidar_ros2')
    driving = get_package_share_directory('amode_driving')
    base = get_package_share_directory('pinky_bringup')
    stop = [EmitEvent(event=Shutdown(reason='Hardware component exited'))]
    return LaunchDescription(
        [
            IncludeLaunchDescription(
                AnyLaunchDescriptionSource(
                    description + '/launch/upload_robot.launch.py'
                )
            ),
            IncludeLaunchDescription(
                AnyLaunchDescriptionSource(lidar + '/launch/sllidar_c1_launch.py'),
                launch_arguments={
                    'serial_port': '/dev/ttyAMA0',
                    'frame_id': 'rplidar_link',
                    'inverted': 'false',
                    'angle_compensate': 'true',
                    'scan_mode': 'DenseBoost',
                }.items(),
            ),
            Node(
                package='amode_manual_trial',
                executable='trial_base',
                parameters=[base + '/config/pinky_params.yaml'],
                remappings=[('/tf', '/tf_wheel_unused'), ('/odom', '/wheel/odom')],
                on_exit=stop,
                output='screen',
            ),
            Node(
                package='pinky_bringup',
                executable='battery_publisher',
                additional_env={'PYTHONNOUSERSITE': ''},
            ),
            Node(
                package='amode_driving',
                executable='bno055_node',
                on_exit=stop,
                output='screen',
            ),
            Node(package='amode_driving', executable='wheel_odom_cov', on_exit=stop),
            Node(
                package='robot_localization',
                executable='ekf_node',
                name='ekf_filter_node',
                parameters=[driving + '/config/amode_ekf.yaml'],
                remappings=[('odometry/filtered', '/odom')],
                on_exit=stop,
            ),
        ]
    )
