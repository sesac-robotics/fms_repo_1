"""Compare exported raw output with the original PyTorch checkpoint on actual images."""

import json
from pathlib import Path

import cv2
import numpy as np
import torch
from onnx_detector import OnnxDetector
from ultralytics import YOLO

R = Path(__file__).resolve().parents[1]
torch.set_num_threads(2)
cv2.setNumThreads(2)
model = YOLO(str(R / 'models/pinky_light.pt')).model.cpu().float().eval()
ort = OnnxDetector(device='cpu')
rows = []
for fid in [569, 1141, 1651, 2191, 4351]:
    image = cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))
    canvas = np.full((640, 640, 3), 114, np.uint8)
    canvas[80:560] = image
    tensor = (
        np.ascontiguousarray(
            canvas[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32
        )
        / 255.0
    )
    with torch.no_grad():
        expected = model(torch.from_numpy(tensor))[0].numpy()
    actual = ort.session.run(None, {ort.input.name: tensor})[0]
    error = np.abs(expected - actual)
    assert np.allclose(expected, actual, atol=0.003, rtol=0.0001), (
        fid,
        float(error.max()),
    )
    rows.append(
        {
            'frame_id': fid,
            'max_abs_error': float(error.max()),
            'mean_abs_error': float(error.mean()),
            'finite': bool(np.isfinite(actual).all()),
        }
    )
(R / 'evaluation/onnx_parity.json').write_text(
    json.dumps(
        {'passed': True, 'atol': 0.003, 'rtol': 0.0001, 'images': rows}, indent=2
    )
    + '\n'
)
print(json.dumps(rows, indent=2))
