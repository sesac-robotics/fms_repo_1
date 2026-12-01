"""Package only the deployed IMU and wheel-covariance dependency."""

from setuptools import setup

setup(
    name='amode_driving',
    version='0.1.0',
    packages=['amode_driving'],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/amode_driving']),
        ('share/amode_driving', ['package.xml']),
        ('share/amode_driving/config', ['config/amode_ekf.yaml']),
    ],
    entry_points={
        'console_scripts': [
            'bno055_node=amode_driving.bno055_node:main',
            'wheel_odom_cov=amode_driving.wheel_odom_cov_node:main',
        ]
    },
)
