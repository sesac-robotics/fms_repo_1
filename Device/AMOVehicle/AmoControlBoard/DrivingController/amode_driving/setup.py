"""Install the AMoDE driving package, its configs and console entry points."""

from glob import glob

from setuptools import setup

PACKAGE = 'amode_driving'

setup(
    name=PACKAGE,
    version='0.1.0',
    packages=[PACKAGE],
    data_files=[
        ('share/ament_index/resource_index/packages', [f'resource/{PACKAGE}']),
        (f'share/{PACKAGE}', ['package.xml']),
        (f'share/{PACKAGE}/launch', glob('launch/*.xml') + glob('launch/*.py')),
        (f'share/{PACKAGE}/config', glob('config/*.yaml') + glob('config/*.rviz')),
        (f'share/{PACKAGE}/config', glob('config/*.geojson')),
        (f'share/{PACKAGE}/config/maps/test_map', glob('config/maps/test_map/*')),
    ],
    entry_points={
        'console_scripts': [
            'lane_planner=amode_driving.lane_planner_node:main',
            'bno055_node=amode_driving.bno055_node:main',
            'wheel_odom_cov=amode_driving.wheel_odom_cov_node:main',
            'pose_logger=amode_driving.pose_logger_node:main',
            'lane_camera=amode_driving.lane_camera_node:main',
            'imu_bias=amode_driving.imu_bias_node:main',
            'lane_keeper=amode_driving.lane_keeper_node:main',
            'tape_localizer=amode_driving.tape_localizer_node:main',
            'vision_correction=amode_driving.vision_correction_node:main',
            'lane_paint=amode_driving.lane_paint_node:main',
            'laser_odom=amode_driving.laser_odom_node:main',
        ]
    },
)
