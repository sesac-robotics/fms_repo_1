import json
import os
import shutil
from pathlib import Path

R = Path(__file__).resolve().parents[1]
os.environ['YOLO_CONFIG_DIR'] = str(R / '.config/Ultralytics')
import onnx
from ultralytics import YOLO

source = Path(
    os.environ.get(
        'PINKY_EXPORT_CHECKPOINT', str(R / 'training/yolov8n_640/weights/best.pt')
    )
)
if not source.exists():
    source = R / 'models/pinky_light.pt'
if source.resolve() != (R / 'models/pinky_light.pt').resolve():
    shutil.copy2(source, R / 'models/pinky_light.pt')
model = YOLO(str(R / 'models/pinky_light.pt'))
model.export(
    format='onnx',
    imgsz=640,
    batch=1,
    dynamic=False,
    simplify=False,
    opset=17,
    device='cpu',
    half=False,
)
graph = onnx.load(str(R / 'models/pinky_light.onnx'))
onnx.checker.check_model(graph)
(R / 'evaluation/export.json').write_text(
    json.dumps(
        {
            'checkpoint': str(source.relative_to(R)),
            'onnx_opset': graph.opset_import[0].version,
            'input': [
                d.dim_value for d in graph.graph.input[0].type.tensor_type.shape.dim
            ],
            'output': [
                d.dim_value for d in graph.graph.output[0].type.tensor_type.shape.dim
            ],
            'onnx_checker': 'passed',
        },
        indent=2,
    )
    + '\n'
)
