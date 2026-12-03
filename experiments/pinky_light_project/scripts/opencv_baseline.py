"""Untrained, full-image strip detector; no vehicle box, source map or frame-ID prior."""

import cv2
import numpy as np
from photometry import NAMES, observe


class OpenCVBaseline:
    def predict(self, image):
        h, s, v = cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
        mask = (
            ((s < 100) & (v > 90))
            | (((h < 12) | (h > 170)) & (s > 90) & (v > 125))
            | ((h > 12) & (h < 48) & (s > 40) & (v > 150))
        )
        binary = cv2.morphologyEx(
            np.uint8(mask) * 255, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8)
        )
        results = []
        H, W = image.shape[:2]
        for contour in cv2.findContours(
            binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )[0]:
            x, y, w, hh = cv2.boundingRect(contour)
            if (
                not 1.8 < w / hh < 8
                or w < 12
                or hh < 4
                or w > 220
                or hh > 65
                or cv2.contourArea(contour) / (w * hh) < 0.55
            ):
                continue
            box = [x - 1, y - 1, x + w + 1, y + hh + 1]
            pad = max(3, hh // 2)
            outer = image[
                max(0, y - pad) : min(H, y + hh + pad),
                max(0, x - pad) : min(W, x + w + pad),
            ]
            gray = cv2.cvtColor(outer, cv2.COLOR_BGR2GRAY)
            dark = float((gray < 85).mean())
            edges = float((cv2.Canny(gray, 40, 100) > 0).mean())
            if dark < 0.12 or edges < 0.025:
                continue
            state, conf, features = observe(
                image, box, housing_visible=dark > 0.2 and edges > 0.04
            )
            if state == 'unknown':
                continue
            score = float(conf * min(1.0, 0.7 + dark))
            results.append(
                {
                    'box': box,
                    'class_id': NAMES.index(state),
                    'state': state,
                    'confidence': score,
                    'photometry': features,
                }
            )
        return results
