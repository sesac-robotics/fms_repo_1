"""Independent tail detection, optional photometry, verification and per-track time states."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'temporal'))
from light_state_machine import LightStateMachine
from photometry import NAMES, observe
from strip_tracker import StripTracker
from verification import TailLightVerifier


class LightPipeline:
    def __init__(self, detector, fusion=True, temporal=True, allow_blink_hold=False):
        self.detector = detector
        self.fusion = fusion
        self.temporal = temporal
        self.allow_blink_hold = allow_blink_hold
        self.verifier = TailLightVerifier()
        self.strip_tracker = StripTracker()
        self.states = {}

    def process(self, image, timestamp, vehicle_boxes=None, traffic_boxes=None):
        detections = self.detector.predict(image)
        if self.fusion:
            detections = self.strip_tracker.update(image, detections, timestamp)
        for item in detections:
            if self.fusion:
                state, conf, features = observe(
                    image, item['box'], housing_visible=item['state'] == 'light_off'
                )
                item['photometry'] = features
                if state != 'unknown' and conf >= 0.82:
                    item['yolo_state'] = item['state']
                    item['state'] = state
                    item['class_id'] = NAMES.index(state)
                    item['confidence'] = float((item['confidence'] + conf) / 2)
        if not self.fusion and not self.temporal:
            for item in detections:
                item.update(
                    track_id=None,
                    observed_light_state=item['state'],
                    temporal_state=item['state'],
                    vehicle_confirmed=False,
                    tail_evidence='candidate',
                )
            return {
                'timestamp': timestamp,
                'detections': detections,
                'unobserved_tracks': [],
                'vehicle_confirmed': False,
            }
        verified = self.verifier.verify(
            image, detections, timestamp, vehicle_boxes, traffic_boxes
        )
        for item in verified:
            track = item['track_id']
            if track not in self.states:
                self.states[track] = LightStateMachine(
                    allow_blink_hold=self.allow_blink_hold
                )
            item['observed_light_state'] = item['state']
            item['temporal_state'] = (
                self.states[track].update(
                    timestamp, item['state'], item['confidence'], True
                )
                if self.temporal
                else item['state']
            )
        seen = {item['track_id'] for item in verified}
        expired = []
        for track, machine in list(self.states.items()):
            if track not in seen:
                state = machine.update(timestamp)
                expired.append(
                    {
                        'track_id': track,
                        'temporal_state': state,
                        'visibility': 'not_observed',
                        'confidence': 0.0,
                    }
                )
                if timestamp - machine.last_seen > 2:
                    del self.states[track]
        return {
            'timestamp': timestamp,
            'detections': verified,
            'unobserved_tracks': expired,
            'vehicle_confirmed': any(i['vehicle_confirmed'] for i in verified),
        }
