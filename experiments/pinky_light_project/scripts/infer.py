#!/usr/bin/env python3
"""Image, video, original-frame directory and live camera inference. No ROS/PyTorch needed."""

import argparse
import json
import time
from pathlib import Path

import cv2
from onnx_detector import OnnxDetector
from opencv_baseline import OpenCVBaseline
from pipeline import LightPipeline


def main():
    config_path = Path(__file__).resolve().parents[1] / 'models/runtime_config.json'
    settings = json.loads(config_path.read_text()) if config_path.exists() else {}
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', required=True, help='image/video/directory or camera:0')
    p.add_argument('--model')
    p.add_argument('--device', choices=['cpu', 'cuda'], default='cpu')
    p.add_argument(
        '--method',
        choices=['opencv', 'yolo', 'fusion', 'temporal'],
        default=settings.get('method', 'temporal'),
    )
    p.add_argument('--output', default='inference_output')
    p.add_argument('--fps', type=float, default=15.0)
    p.add_argument('--confidence', type=float, default=settings.get('confidence', 0.25))
    p.add_argument('--show', action='store_true')
    p.add_argument('--allow-blink-hold', action='store_true')
    p.add_argument('--limit', type=int, default=0)
    args = p.parse_args()
    cv2.setNumThreads(2)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    detector = (
        OpenCVBaseline()
        if args.method == 'opencv'
        else OnnxDetector(
            args.model,
            args.device,
            0.001 if args.method in ['fusion', 'temporal'] else args.confidence,
        )
    )
    pipeline = LightPipeline(
        detector,
        fusion=args.method in ['fusion', 'temporal'],
        temporal=args.method == 'temporal',
        allow_blink_hold=args.allow_blink_hold,
    )
    source = Path(args.source)
    cap = None
    camera = args.source.startswith('camera:')
    files = None
    if source.is_dir():
        files = sorted(source.glob('*.jpg'))
    elif source.suffix.lower() in ['.jpg', '.jpeg', '.png']:
        files = [source]
    else:
        cap = cv2.VideoCapture(
            int(args.source.split(':')[1]) if camera else args.source
        )
        if not cap.isOpened():
            raise RuntimeError('Cannot open source')
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not camera and fps > 0:
            args.fps = fps
    start = time.monotonic()
    writer = None
    count = 0
    with (out / 'detections.jsonl').open('w') as log:
        while not args.limit or count < args.limit:
            if files is not None:
                if count >= len(files):
                    break
                path = files[count]
                image = cv2.imread(str(path))
                timestamp = (
                    (int(path.stem.split('_')[-1]) - 1) / args.fps
                    if path.stem.startswith('frame_')
                    else count / args.fps
                )
            else:
                ok, image = cap.read()
                if not ok:
                    break
                timestamp = time.monotonic() - start if camera else count / args.fps
            if image is None:
                raise RuntimeError('Unreadable image')
            record = pipeline.process(image, timestamp)
            record['detections'] = [
                item
                for item in record['detections']
                if item['confidence'] >= args.confidence
            ]
            record['frame_index'] = count
            record['frame_id'] = (
                int(files[count].stem.split('_')[-1])
                if files is not None and files[count].stem.startswith('frame_')
                else count
            )
            record['frame_id_source'] = (
                'original_filename'
                if files is not None and files[count].stem.startswith('frame_')
                else 'stream_index'
            )
            log.write(json.dumps(record) + '\n')
            canvas = image.copy()
            for item in record['detections']:
                x1, y1, x2, y2 = map(round, item['box'])
                cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 255, 0), 2)
                text = f'#{item["track_id"]} {item["observed_light_state"]} -> {item["temporal_state"]} {item["confidence"]:.2f}'
                cv2.putText(
                    canvas, text, (max(0, x1), max(15, y1 - 6)), 0, 0.38, (0, 255, 0), 1
                )
            cv2.putText(
                canvas,
                'Tail evidence only | vehicle confirmed: '
                + str(record['vehicle_confirmed']),
                (8, image.shape[0] - 12),
                0,
                0.43,
                (0, 255, 255),
                1,
            )
            if writer is None and (files is None or len(files) > 1):
                writer = cv2.VideoWriter(
                    str(out / 'detections.mp4'),
                    cv2.VideoWriter_fourcc(*'mp4v'),
                    args.fps,
                    (image.shape[1], image.shape[0]),
                )
            if writer:
                writer.write(canvas)
            elif files is not None:
                cv2.imwrite(str(out / 'prediction.jpg'), canvas)
            count += 1
            if args.show:
                cv2.imshow('Pinky tail lights', canvas)
                if cv2.waitKey(1) & 255 in (27, ord('q')):
                    break
    if cap:
        cap.release()
    if writer:
        writer.release()
    if args.show:
        cv2.destroyAllWindows()
    print(
        json.dumps(
            {'frames': count, 'wall_s': time.monotonic() - start, 'output': str(out)},
            indent=2,
        )
    )


if __name__ == '__main__':
    main()
