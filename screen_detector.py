import base64
import sys
import threading
import time
import traceback
from pathlib import Path

import cv2
import numpy as np
import torch
from ultralytics import YOLO

try:
    from nudenet import NudeDetector
except Exception:
    NudeDetector = None

try:
    import mss
except Exception:
    mss = None


def resource_path(relative_path: str) -> str:
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
    if (exe_dir / relative_path).is_file():
        return str(exe_dir / relative_path)
    base = Path(getattr(sys, '_MEIPASS', exe_dir))
    return str(base / relative_path)


class ScreenDetector:
    WEAPON_THRESHOLDS = {
        'handgun': 0.28,
        'pistol': 0.28,
        'rifle': 0.30,
        'assault rifle': 0.30,
        'shotgun': 0.30,
        'knife': 0.32,
        'blood': 0.34,
        'gore': 0.34,
    }

    DRUG_THRESHOLDS = {
        'syringe': 0.20,
        'needle': 0.20,
        'pills': 0.22,
        'pill bottle': 0.22,
        'drugs': 0.22,
        'cocaine': 0.22,
        'marijuana': 0.22,
        'weed': 0.22,
        'bong': 0.20,
        'joint': 0.22,
        'vape': 0.18,
        'vape pen': 0.18,
        'cigarette': 0.22,
        'lighter': 0.24,
        'alcohol': 0.25,
        'liquor bottle': 0.26,
        'beer bottle': 0.26,
        'wine bottle': 0.26,
        'shot glass': 0.25,
    }

    EXPOSURE_THRESHOLDS = {
        'FEMALE_BREAST_EXPOSED': 0.25,
        'FEMALE_GENITALIA_EXPOSED': 0.22,
        'MALE_GENITALIA_EXPOSED': 0.22,
        'BUTTOCKS_EXPOSED': 0.25,
        'ANUS_EXPOSED': 0.25,
    }

    SAFE_SCREEN_DISTRACTORS = [
        'gameplay',
        'video game',
        'hud',
        'crosshair',
        'menu',
        'text',
        'chat',
        'browser',
        'window',
        'monitor',
        'keyboard',
        'mouse',
    ]

    ALL_SCREEN_PROMPTS = (
        list(WEAPON_THRESHOLDS.keys())
        + list(DRUG_THRESHOLDS.keys())
        + SAFE_SCREEN_DISTRACTORS
    )

    def __init__(
        self,
        risk_manager,
        capture_mode='obs',
        obs_source_name='',
        monitor_index=1,
        model_path='yoloe-11l-seg.pt',
        persist_seconds=1.5,
        fps=3.0,
        detect_weapons=True,
        weapon_threshold=0.30,
        detect_drugs=True,
        detect_exposure=True,
        shared_nude_detector=None,
    ):
        self.risk = risk_manager
        self.capture_mode = (capture_mode or 'obs').lower()
        self.obs_source_name = (obs_source_name or '').strip()
        self.monitor_index = max(1, int(monitor_index or 1))
        self.detect_weapons = bool(detect_weapons)
        self.weapon_threshold = float(weapon_threshold)
        self.detect_drugs = bool(detect_drugs)
        self.detect_exposure = bool(detect_exposure)

        resolved = Path(model_path) if Path(model_path).is_file() else Path(resource_path('yoloe-11l-seg.pt'))
        self.model = YOLO(str(resolved))
        self._configure_screen_prompts()

        self.nude_detector = shared_nude_detector if shared_nude_detector is not None else self._init_nude_detector()
        self.nude_interval = 0.6
        self._last_nude_check = 0.0

        self.persist_seconds = max(0.2, float(persist_seconds))
        self.interval = 1.0 / max(1.0, float(fps))
        self.stopping = threading.Event()
        self.first_seen = {}
        self.last_seen = {}
        self.clean_since = None
        self._last_debug_log = 0.0

    def _configure_screen_prompts(self):
        try:
            cache_path = Path(resource_path('yoloe_screen_pe.pt'))
            if cache_path.is_file():
                cached = torch.load(str(cache_path), map_location='cpu', weights_only=True)
                prompts = cached.get('prompts', self.ALL_SCREEN_PROMPTS)
                pe = cached['pe']
                self.model.set_classes(prompts, pe)
                return

            if hasattr(self.model, 'get_text_pe'):
                pe = self.model.get_text_pe(self.ALL_SCREEN_PROMPTS)
                self.model.set_classes(self.ALL_SCREEN_PROMPTS, pe)
                try:
                    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
                    torch.save({'prompts': self.ALL_SCREEN_PROMPTS, 'pe': pe}, str(exe_dir / 'yoloe_screen_pe.pt'))
                except Exception:
                    pass
            elif hasattr(self.model, 'set_classes'):
                self.model.set_classes(self.ALL_SCREEN_PROMPTS)
        except Exception as exc:
            self.risk.emit(f'SCREEN: Prompt setup warning ({exc})')

    def _init_nude_detector(self):
        if not self.detect_exposure:
            return None
        if NudeDetector is None:
            self.risk.emit('SCREEN: nudenet not installed in Python env — NSFW/exposure guard skipped')
            return None
        try:
            return NudeDetector()
        except Exception as exc:
            self.risk.emit(f'SCREEN: NudeNet init failed ({exc}) — screen exposure guard skipped')
            return None

    def _decode_base64_frame(self, b64_str):
        if not b64_str:
            return None
        if ',' in b64_str:
            b64_str = b64_str.split(',', 1)[1]
        raw = base64.b64decode(b64_str)
        arr = np.frombuffer(raw, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)

    def _grab_screen_frame(self, sct):
        if sct is None:
            return None
        mons = sct.monitors
        if len(mons) <= 1:
            return None
        idx = self.monitor_index if self.monitor_index < len(mons) else 1
        shot = sct.grab(mons[idx])
        frame = np.array(shot, dtype=np.uint8)
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        return cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)

    def _scan_exposure(self, frame):
        if not self.detect_exposure or self.nude_detector is None:
            return {}
        try:
            preds = self.nude_detector.detect(frame)
        except Exception as exc:
            self.risk.emit(f'SCREEN [DEBUG]: NudeNet error -> {exc}')
            return {}

        found = {}
        for item in preds or []:
            label = item.get('class') or item.get('label') or ''
            score = float(item.get('score', 0.0))
            min_conf = self.EXPOSURE_THRESHOLDS.get(label)
            if min_conf is not None and score >= min_conf:
                key = f'exposure:{label}'
                if score > found.get(key, 0.0):
                    found[key] = score
        return found

    def stop(self):
        self.stopping.set()
        if self.obs_source_name:
            self.risk.set_source_censor(self.obs_source_name, False)

    def run(self):
        use_obs = self.capture_mode == 'obs' and self.risk.obs_client is not None
        target_source = self.obs_source_name
        if use_obs and not target_source:
            target_source = self.risk.find_screen_source()
            self.obs_source_name = target_source

        if use_obs and target_source:
            self.risk.ensure_source_censor_ready(target_source)
            if mss is not None:
                self.risk.emit(
                    f'SCREEN: Monitoring Desktop Monitor #{self.monitor_index} -> blurring OBS source "{target_source}"'
                )
            else:
                self.risk.emit(f'SCREEN: Monitoring OBS source "{target_source}" (mss unavailable)')
        else:
            if self.capture_mode == 'obs':
                self.risk.emit('SCREEN: OBS screen source unavailable — using Desktop Monitor capture')
            if mss is None:
                self.risk.emit('SCREEN: mss not installed — cannot capture desktop screen')
                return
            self.risk.emit(f'SCREEN: Monitoring Desktop Monitor #{self.monitor_index}')

        sct = mss.mss() if mss is not None else None
        safe_set = set(self.SAFE_SCREEN_DISTRACTORS)

        try:
            while not self.stopping.is_set():
                t0 = time.time()
                frame = None

                if mss is not None:
                    if sct is None:
                        sct = mss.mss()
                    frame = self._grab_screen_frame(sct)
                elif use_obs and target_source:
                    b64 = self.risk.get_source_frame_base64(target_source)
                    frame = self._decode_base64_frame(b64)

                if frame is None:
                    time.sleep(0.25)
                    continue

                results = self.model.predict(frame, imgsz=640, conf=0.18, verbose=False)
                hits_now = {}
                debug_all = {}

                for r in results:
                    names = r.names or {}
                    for box in r.boxes:
                        cid = int(box.cls[0])
                        score = float(box.conf[0])
                        label = names.get(cid, str(cid))

                        if label not in safe_set and score > debug_all.get(label, 0.0):
                            debug_all[label] = score

                        if self.detect_weapons and label in self.WEAPON_THRESHOLDS:
                            req_conf = max(self.weapon_threshold, self.WEAPON_THRESHOLDS[label])
                            if score >= req_conf and score > hits_now.get(f'weapon:{label}', 0.0):
                                hits_now[f'weapon:{label}'] = score

                        if self.detect_drugs and label in self.DRUG_THRESHOLDS:
                            req_conf = self.DRUG_THRESHOLDS[label]
                            if score >= req_conf and score > hits_now.get(f'drug:{label}', 0.0):
                                hits_now[f'drug:{label}'] = score

                now = time.time()
                if self.detect_exposure and now - self._last_nude_check >= self.nude_interval:
                    self._last_nude_check = now
                    for key, score in self._scan_exposure(frame).items():
                        if score > hits_now.get(key, 0.0):
                            hits_now[key] = score
                        if score > debug_all.get(key, 0.0):
                            debug_all[key] = score

                if debug_all and now - self._last_debug_log >= 2.5:
                    summary = ', '.join(f'{k} ({v:.0%})' for k, v in debug_all.items())
                    self.risk.emit(f'SCREEN [DEBUG]: Candidates -> {summary}')
                    self._last_debug_log = now

                # Prune stale detections that haven't been seen recently
                for key in list(self.first_seen.keys()):
                    if now - self.last_seen.get(key, 0) > 1.5:
                        del self.first_seen[key]
                        self.last_seen.pop(key, None)

                if hits_now:
                    self.clean_since = None
                    for key, score in hits_now.items():
                        self.last_seen[key] = now
                        start = self.first_seen.setdefault(key, now)
                        duration = now - start
                        if duration >= self.persist_seconds:
                            if key.startswith('weapon:'):
                                category = 'SCREEN_WEAPON'
                                penalty = 15.0
                            elif key.startswith('drug:'):
                                category = 'SCREEN_DRUGS'
                                penalty = 20.0
                            else:
                                category = 'SCREEN_EXPOSURE'
                                penalty = 25.0

                            obs_act = f'BLUR_SOURCE:{target_source}' if (use_obs and target_source) else None
                            self.risk.trigger_event(
                                category=category,
                                detail=f'{key} on screen ({score:.0%}, {duration:.1f}s)',
                                penalty=penalty,
                                cooldown_s=8.0,
                                obs_action=obs_act,
                            )
                            # Keep blur engaged while violation remains active even if alert is on cooldown
                            if use_obs and target_source:
                                self.risk.set_source_censor(target_source, True)
                elif not self.first_seen and use_obs and target_source and self.risk.is_source_censored(target_source):
                    if self.clean_since is None:
                        self.clean_since = now
                    elif now - self.clean_since >= 3.5:
                        self.risk.set_source_censor(target_source, False)
                        self.clean_since = None

                elapsed = time.time() - t0
                if elapsed < self.interval:
                    time.sleep(self.interval - elapsed)
        except Exception as exc:
            self.risk.emit(f'SCREEN CRASH: {exc}')
            self.risk.emit(traceback.format_exc())
        finally:
            if sct is not None:
                try:
                    sct.close()
                except Exception:
                    pass
            if use_obs and target_source:
                self.risk.set_source_censor(target_source, False)
            self.risk.emit('SCREEN: Stopped')
