"""Install the physical graph-following trial and RViz configuration."""

from glob import glob

from setuptools import find_packages, setup

setup(
    name='amode_manual_trial',
    version='0.1.0',
    packages=find_packages(),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/amode_manual_trial']),
        ('share/amode_manual_trial', ['package.xml']),
        ('share/amode_manual_trial/launch', glob('launch/*.py')),
        ('share/amode_manual_trial/config', glob('config/*.rviz')),
    ],
    install_requires=['setuptools'],
    entry_points={
        'console_scripts': [
            'trial_manager = amode_manual_trial.manager_node:main',
            'trial_guard = amode_manual_trial.guard_node:main',
            'trial_base = amode_manual_trial.base_watchdog:main',
            'trial_stop = amode_manual_trial.stop_command:main',
        ]
    },
)
