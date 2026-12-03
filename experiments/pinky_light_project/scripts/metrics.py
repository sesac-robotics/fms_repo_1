"""Explicit detection matching, COCO-style 101-point interpolated AP and diagnostics."""

import numpy as np
from photometry import NAMES
from verification import iou


def match_frame(truth, predictions, threshold=0.25):
    predictions = sorted(
        [p for p in predictions if p['confidence'] >= threshold],
        key=lambda p: -p['confidence'],
    )
    used = set()
    pairs = []
    for p in predictions:
        choices = [
            (iou(p['box'], g['box']), j) for j, g in enumerate(truth) if j not in used
        ]
        overlap, j = max(choices, default=(0.0, None))
        if overlap >= 0.5:
            used.add(j)
            pairs.append((truth[j]['class_id'], p['class_id'], p))
        else:
            pairs.append((4, p['class_id'], p))
    pairs.extend((g['class_id'], 4, None) for j, g in enumerate(truth) if j not in used)
    return pairs


def evaluate(truth, predictions, threshold=0.25):
    matrix = np.zeros((5, 5), int)
    for fid, gt in truth.items():
        for actual, predicted, p in match_frame(
            gt, predictions.get(fid, []), threshold
        ):
            matrix[actual, predicted] += 1
    per_class = []
    for cid, name in enumerate(NAMES):
        support = sum(g['class_id'] == cid for gt in truth.values() for g in gt)
        tp = matrix[cid, cid]
        fp = matrix[:, cid].sum() - tp
        fn = matrix[cid, :].sum() - tp
        precision = tp / max(tp + fp, 1)
        recall = tp / max(tp + fn, 1)
        aps = []
        for overlap_threshold in np.arange(0.5, 0.951, 0.05):
            ranked = sorted(
                [
                    (p['confidence'], fid, p)
                    for fid in truth
                    for p in predictions.get(fid, [])
                    if p['class_id'] == cid
                ],
                key=lambda x: -x[0],
            )
            used = set()
            correct = []
            for confidence, fid, p in ranked:
                options = [
                    (iou(p['box'], g['box']), j)
                    for j, g in enumerate(truth[fid])
                    if g['class_id'] == cid and (fid, j) not in used
                ]
                overlap, j = max(options, default=(0, None))
                ok = overlap >= overlap_threshold
                if ok:
                    used.add((fid, j))
                correct.append(ok)
            if support and correct:
                cumulative = np.cumsum(correct)
                rr = cumulative / support
                pp = cumulative / np.arange(1, len(correct) + 1)
                aps.append(
                    float(
                        np.mean(
                            [
                                pp[rr >= t].max() if np.any(rr >= t) else 0.0
                                for t in np.linspace(0, 1, 101)
                            ]
                        )
                    )
                )
            else:
                aps.append(0.0)
        per_class.append(
            {
                'class': name,
                'support': support,
                'tp': int(tp),
                'fp': int(fp),
                'fn': int(fn),
                'precision': float(precision),
                'recall': float(recall),
                'f1': float(2 * precision * recall / max(precision + recall, 1e-10)),
                'ap50': aps[0],
                'ap50_95': float(np.mean(aps)),
            }
        )
    yellow = matrix[2:4, :].sum()
    colored = matrix[[0, 2, 3], :].sum()
    return {
        'confidence_threshold': threshold,
        'iou_match_threshold': 0.5,
        'frames': len(truth),
        'ground_truth_objects': sum(len(g) for g in truth.values()),
        'per_class': per_class,
        'macro_f1': float(np.mean([p['f1'] for p in per_class])),
        'mAP50': float(np.mean([p['ap50'] for p in per_class])),
        'mAP50_95': float(np.mean([p['ap50_95'] for p in per_class])),
        'confusion_matrix': matrix.tolist(),
        'matrix_axes': 'rows=true, columns=predicted; red_light/light_off/left_yellow/right_yellow/background',
        'left_right_confusion': {
            'wrong': int(matrix[2, 3] + matrix[3, 2]),
            'denominator_all_true_yellow': int(yellow),
            'rate': float((matrix[2, 3] + matrix[3, 2]) / max(yellow, 1)),
        },
        'red_yellow_confusion': {
            'wrong': int(matrix[0, 2:4].sum() + matrix[2:4, 0].sum()),
            'denominator_all_true_colored': int(colored),
            'rate': float(
                (matrix[0, 2:4].sum() + matrix[2:4, 0].sum()) / max(colored, 1)
            ),
        },
    }
