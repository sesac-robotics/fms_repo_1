"""Inventory, background-aware light proposals, and proposal contact sheets."""

import csv
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
frames = sorted((ROOT / 'raw/frames').glob('*.jpg'))
bg = np.median(
    np.stack(
        [
            cv2.imread(str(frames[i]))
            for i in np.linspace(0, len(frames) - 1, 70).astype(int)
        ]
    ),
    axis=0,
).astype(np.uint8)
cv2.imwrite(str(ROOT / 'preview/background.jpg'), bg)
rows = []
for j, p in enumerate(frames):
    im = cv2.imread(str(p))
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    b, g, r = cv2.split(im)
    foreground = np.max(cv2.absdiff(im, bg), axis=2) > 32
    color = (
        (
            (r.astype(float) > g.astype(float) * 1.35)
            & (r > b.astype(float) * 1.3)
            & (r > 125)
        )
        | ((h > 14) & (h < 45) & (s > 50) & (v > 145))
        | ((s < 100) & (v > 175))
    )
    mask = np.uint8(foreground & color) * 255
    mask[:32] = 0
    mask[255:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    choices = []
    for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, hh = cv2.boundingRect(c)
        area = cv2.contourArea(c)
        if w < 8 or hh < 3 or not 1.6 < w / hh < 12 or area < 15 or w > 220 or hh > 65:
            continue
        density = area / (w * hh)
        score = area * density
        choices.append((score, x, y, w, hh))
    choices.sort(reverse=True)
    row = {
        'frame_id': j + 1,
        'path': str(p.relative_to(ROOT)),
        'proposal_count': len(choices),
    }
    if choices:
        score, x, y, w, hh = choices[0]
        row.update(x=x, y=y, w=w, h=hh, score=round(score, 2))
    rows.append(row)
with (ROOT / 'manifests/proposals.csv').open('w') as f:
    writer = csv.DictWriter(
        f,
        fieldnames=['frame_id', 'path', 'proposal_count', 'x', 'y', 'w', 'h', 'score'],
    )
    writer.writeheader()
    writer.writerows(rows)
selected = list(range(0, len(frames), 30))
for page in range((len(selected) + 35) // 36):
    canvas = np.full((6 * 160, 6 * 240, 3), 28, np.uint8)
    for slot, idx in enumerate(selected[page * 36 : (page + 1) * 36]):
        row = rows[idx]
        im = cv2.imread(str(frames[idx]))
        if 'x' in row:
            x, y, w, hh = [row[k] for k in ['x', 'y', 'w', 'h']]
            cv2.rectangle(im, (x, y), (x + w, y + hh), (0, 255, 0), 2)
        im = cv2.resize(im, (240, 180))[:160]
        yy = slot // 6 * 160
        xx = slot % 6 * 240
        canvas[yy : yy + 160, xx : xx + 240] = im
        cv2.rectangle(canvas, (xx, yy), (xx + 74, yy + 21), (0, 0, 0), -1)
        cv2.putText(canvas, str(idx + 1), (xx + 3, yy + 16), 0, 0.5, (0, 255, 255), 1)
    cv2.imwrite(str(ROOT / f'preview/proposals_{page}.jpg'), canvas)
print('wrote proposals', len(rows), 'frames')
