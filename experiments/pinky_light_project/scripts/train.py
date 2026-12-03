"""Local YOLOv8n training; all cloud/tracking callbacks disabled."""

import argparse
import csv
import json
import os
import platform
from pathlib import Path

R = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--balanced', action='store_true')
parser.add_argument('--small-target', action='store_true')
args = parser.parse_args()
args.balanced = args.balanced or args.small_target
os.environ['YOLO_CONFIG_DIR'] = str(R / '.config/Ultralytics')
os.environ['WANDB_MODE'] = 'disabled'
os.environ['COMET_MODE'] = 'DISABLED'
os.environ['OMP_NUM_THREADS'] = '2'
import cv2
import torch
import ultralytics
import yaml
from ultralytics import YOLO
from ultralytics.utils import SETTINGS

SETTINGS.update(
    {
        k: False
        for k in [
            'sync',
            'clearml',
            'comet',
            'dvc',
            'mlflow',
            'raytune',
            'wandb',
            'tensorboard',
            'vscode_msg',
        ]
    }
)
torch.set_num_threads(2)
cv2.setNumThreads(2)
data = yaml.safe_load((R / 'dataset/data.yaml').read_text())
data['path'] = str(R / 'dataset')
suffix = '_smalltarget' if args.small_target else '_balanced' if args.balanced else ''
if args.balanced:
    manifest = list(csv.DictReader((R / 'manifests/split_manifest.csv').open()))
    repeats = {
        'red_light': 1,
        'light_off': 3,
        'left_yellow': 3,
        'right_yellow': 3,
        'no_tail': 1,
    }
    paths = []
    for row in manifest:
        if row['split'] == 'train' and row['selected'] == 'True':
            paths.extend(
                [str(R / f'dataset/images/train/frame_{int(row["frame_id"]):08}.jpg')]
                * repeats[row['light_class']]
            )
    listing = R / 'manifests/train_balanced.txt'
    listing.write_text('\n'.join(paths) + '\n')
    data['train'] = str(listing)
    (R / 'evaluation/balance_sampling.json').write_text(
        json.dumps(
            {
                'repeats': repeats,
                'effective_training_entries': len(paths),
                'new_unique_frames_added': 0,
            },
            indent=2,
        )
        + '\n'
    )
local = R / f'manifests/data_local{suffix}.yaml'
local.write_text(yaml.safe_dump(data, sort_keys=False))
config = dict(
    data=str(local),
    imgsz=640,
    epochs=100,
    patience=20,
    batch=4,
    amp=True,
    fliplr=0.0,
    flipud=0.0,
    hsv_h=0.0,
    hsv_s=0.1,
    hsv_v=0.15,
    mosaic=0.0,
    mixup=0.0,
    copy_paste=0.0,
    cutmix=0.0,
    degrees=0.0,
    translate=0.03,
    scale=0.15,
    shear=0.0,
    perspective=0.0,
    bgr=0.0,
    workers=0,
    cache=False,
    device=0,
    seed=20261203,
    deterministic=True,
    optimizer='AdamW',
    lr0=0.001,
    project=str(R / 'training'),
    name='yolov8n_640',
    exist_ok=True,
    save=True,
    save_period=10,
    plots=True,
    verbose=False,
)
if args.balanced:
    config.update(epochs=40, patience=10, name='yolov8n_balanced_640', lr0=0.0003)
if args.small_target:
    config.update(name='yolov8n_smalltarget_640', scale=0.5, translate=0.1)
(R / f'evaluation/training_config{suffix}.json').write_text(
    json.dumps(config, indent=2) + '\n'
)
versions = {
    'python': platform.python_version(),
    'torch': torch.__version__,
    'cuda': torch.version.cuda,
    'ultralytics': ultralytics.__version__,
    'cv2': cv2.__version__,
    'gpu': torch.cuda.get_device_name(0),
    'torch_device_properties': str(torch.cuda.get_device_properties(0)),
}
(R / 'evaluation/environment.json').write_text(json.dumps(versions, indent=2) + '\n')
model = YOLO(
    str(
        R / 'training/yolov8n_640/weights/best.pt'
        if args.balanced
        else R / 'models/yolov8n.pt'
    )
)
result = model.train(**config)
(R / f'evaluation/training_complete{suffix}.json').write_text(
    json.dumps(
        {
            'results': result.results_dict,
            'best': str(model.trainer.best),
            'epochs_completed': model.trainer.epoch + 1,
            'cuda_peak_allocated_bytes': torch.cuda.max_memory_allocated(),
        },
        indent=2,
        default=float,
    )
    + '\n'
)
