"""Tail-strip proposals inside visually reviewed orientation episodes (not labels)."""

import csv
from pathlib import Path

import cv2
import numpy as np

cv2.setNumThreads(2)
R = Path(__file__).resolve().parents[1]
bg = cv2.imread(str(R / 'preview/background.jpg'))
# Broad search windows established from contact-sheet inspection. Side boundaries
# remain provisional and are excluded later unless the housing is resolvable.
WINDOWS = [
    (1, 150, 35, 125),
    (475, 735, 55, 145),
    (1080, 1440, 90, 158),
    (1580, 2320, 110, 180),
    (2330, 2505, 130, 185),
    (2560, 2950, 140, 190),
    (3000, 3370, 145, 195),
    (3480, 3810, 150, 205),
    (4260, 4455, 160, 210),
]
rows = []
for fid in range(1, 4456):
    im = cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    b, g, r = cv2.split(im)
    window = next((q for q in WINDOWS if q[0] <= fid <= q[1]), None)
    choices = []
    if window:
        low, high = window[2:]
        diff = np.max(cv2.absdiff(im, bg), axis=2) > 18
        chroma = (r > g.astype(float) * 1.35) & (r > b.astype(float) * 1.25) & (r > 100)
        gray = (s < 110) & (v > 85)
        yellow = (h > 12) & (h < 48) & (s > 40) & (v > 120)
        mask = np.uint8(diff & (chroma | gray | yellow)) * 255
        mask[:low] = 0
        mask[high:] = 0
        mask[:, :65] = 0
        mask[:, 555:] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
        for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, hh = cv2.boundingRect(c)
            a = cv2.contourArea(c)
            ratio = w / hh
            if (
                not 1.7 < ratio < 7.8
                or w < 11
                or hh < 4
                or w > 190
                or hh > 55
                or a / (w * hh) < 0.42
            ):
                continue
            # A dark immediate surround supports a physical strip rather than bare light.
            x0 = max(0, x - 3)
            x1 = min(640, x + w + 3)
            y0 = max(0, y - 3)
            y1 = min(480, y + hh + 3)
            ring = im[y0:y1, x0:x1]
            surround = float(np.median(cv2.cvtColor(ring, cv2.COLOR_BGR2GRAY)))
            choices.append((a * (1 + min(ratio, 4) / 4), x, y, w, hh))
        choices.sort(reverse=True)
    row = {'frame_id': fid, 'candidate_count': len(choices)}
    if choices:
        _, x, y, w, hh = choices[0]
        row.update(x_min=x - 1, y_min=y - 1, x_max=x + w, y_max=y + hh)
    rows.append(row)
with (R / 'manifests/strip_proposals.csv').open('w') as f:
    w = csv.DictWriter(
        f,
        fieldnames=['frame_id', 'candidate_count', 'x_min', 'y_min', 'x_max', 'y_max'],
    )
    w.writeheader()
    w.writerows(rows)
sel = [
    i
    for i, r in enumerate(rows)
    if i % 30 == 0 and any(q[0] <= i + 1 <= q[1] for q in WINDOWS)
]
for page in range((len(sel) + 47) // 48):
    canvas = np.full((6 * 110, 8 * 190, 3), 35, np.uint8)
    for j, i in enumerate(sel[page * 48 : (page + 1) * 48]):
        row = rows[i]
        fid = i + 1
        im = cv2.imread(str(R / f'raw/frames/frame_{fid:08}.jpg'))
        q = next(q for q in WINDOWS if q[0] <= fid <= q[1])
        y0 = max(0, q[2] - 20)
        y1 = q[3] + 20
        if 'x_min' in row:
            x0 = max(0, (row['x_min'] + row['x_max']) // 2 - 95)
            cv2.rectangle(
                im,
                (row['x_min'], row['y_min']),
                (row['x_max'], row['y_max']),
                (0, 255, 0),
                1,
            )
        else:
            x0 = 180
        crop = im[y0:y1, x0 : x0 + 190]
        scale = min(190 / crop.shape[1], 90 / crop.shape[0])
        crop = cv2.resize(crop, None, fx=scale, fy=scale)
        xx = j % 8 * 190
        yy = j // 8 * 110
        canvas[yy : yy + crop.shape[0], xx : xx + crop.shape[1]] = crop
        cv2.putText(canvas, str(fid), (xx + 3, yy + 105), 0, 0.5, (0, 255, 255), 1)
    cv2.imwrite(str(R / f'preview/strip_review_{page}.jpg'), canvas)
print('candidates', sum('x_min' in row for row in rows), 'keyframes', len(sel))
