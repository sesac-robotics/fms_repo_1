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
        (f'share/{PACKAGE}/launch', glob('launch/*.xml')),
        (f'share/{PACKAGE}/config', glob('config/*.yaml')),
    ],
    entry_points={
        'console_scripts': [
            'bno055_node=amode_driving.bno055_node:main',
            'wheel_odom_cov=amode_driving.wheel_odom_cov_node:main',
        ]
    },
)
