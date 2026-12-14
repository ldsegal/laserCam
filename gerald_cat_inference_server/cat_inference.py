import time
import threading
from typing import Any

import cv2
from numpy import ndarray
from ultralytics import YOLO

CAT_CLASS_ID = 15 # COCO class ID for 'cat'
DEFAULT_IMG_SIZE = 480 # Default image size for YOLO inference
DEFAULT_CONF_THRESHOLD = 0.30 # Default confidence threshold for YOLO inference
DEFAULT_ADJUSTMENT_INTERVAL = 30 # Recalculate brightness and contrast every N frames
DEFAULT_TARGET_BRIGHTNESS = 128.0 # Desired average grayscale brightness
DEFAULT_BRIGHTNESS_LIMIT = 35.0 # Maximum additive brightness adjustment
DEFAULT_CONTRAST_LIMIT = 0.15 # Maximum contrast adjustment in either direction


class CatInference:
    """Pull frames from an RTSP stream and run OpenVINO YOLO cat inference"""

    def __init__(self, rtsp_url: str, model_dir: str,
        img_size: int = DEFAULT_IMG_SIZE,
        conf_threshold: float = DEFAULT_CONF_THRESHOLD,
        stats_interval: float = 10.0,
        adjustment_interval: int = DEFAULT_ADJUSTMENT_INTERVAL,
        target_brightness: float = DEFAULT_TARGET_BRIGHTNESS,
        brightness_limit: float = DEFAULT_BRIGHTNESS_LIMIT,
        contrast_limit: float = DEFAULT_CONTRAST_LIMIT,
    ) -> None:
        self.rtsp_url = rtsp_url
        self.img_size = img_size
        self.conf_threshold = conf_threshold
        self.stats_interval = stats_interval
        self.adjustment_interval = max(1, int(adjustment_interval))
        self.target_brightness = float(target_brightness)
        self.brightness_limit = max(0.0, float(brightness_limit))
        self.contrast_limit = min(0.5, max(0.0, float(contrast_limit)))

        self._model = YOLO(model_dir, task="detect")  # Load the YOLO model
        self._frame_lock = threading.Lock()
        self._latest_frame: ndarray | None = None
        self._stop_event = threading.Event()
        self._active_lock = threading.Lock()
        self._active = False
        self._capture_thread: threading.Thread | None = None
        self._infer_thread: threading.Thread | None = None

        self._brightness_samples = 0
        self._brightness_total = 0.0
        self._brightness_offset = 0.0
        self._contrast_alpha = 1.0
        self._last_average_brightness = self.target_brightness

    def start(self) -> None:
        """Start capture and inference threads in active mode"""
        with self._active_lock:
            if self._active:
                if self._capture_thread is not None and self._capture_thread.is_alive():
                    return

            self._active = True
            self._stop_event.clear()

        self.reset_auto_adjustment()
        self._capture_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._infer_thread = threading.Thread(target=self._inference_loop, daemon=True)
        self._capture_thread.start()
        self._infer_thread.start()

    def stop(self) -> None:
        """Deep-sleep mode: stop RTSP capture and inference processing"""
        with self._active_lock:
            self._active = False
        self._stop_event.set()

        if self._capture_thread is not None and self._capture_thread.is_alive():
            self._capture_thread.join(timeout=2.0)
        if self._infer_thread is not None and self._infer_thread.is_alive():
            self._infer_thread.join(timeout=2.0)

        with self._frame_lock:
            self._latest_frame = None

        self.reset_auto_adjustment()

    def set_active(self, active: bool) -> None:
        """Set inference activity from the Pi webserver."""
        active = bool(active)
        with self._active_lock:
            already_active = self._active

        if active and not already_active:
            print("Gerald inference active")
            self.start()
        elif not active and already_active:
            print("Gerald inference idle: deep sleep")
            self.stop()

    def reset_auto_adjustment(self) -> None:
        """Return adaptive brightness and contrast to their neutral values."""
        self._brightness_samples = 0
        self._brightness_total = 0.0
        self._brightness_offset = 0.0
        self._contrast_alpha = 1.0
        self._last_average_brightness = self.target_brightness

    def _adjust_frame_for_inference(self, frame: ndarray) -> ndarray:
        """Smooth brightness and contrast toward a configurable target every N frames."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        frame_brightness = float(cv2.mean(gray)[0])
        self._brightness_total += frame_brightness
        self._brightness_samples += 1

        if self._brightness_samples >= self.adjustment_interval:
            average_brightness = self._brightness_total / self._brightness_samples
            self._last_average_brightness = average_brightness

            raw_offset = average_brightness - self.target_brightness
            desired_offset = max(-self.brightness_limit,
                                 min(self.brightness_limit, -raw_offset))
            self._brightness_offset = (0.5 * self._brightness_offset) + (0.5 * desired_offset)

            normalized_error = max(-1.0, min(1.0,
                                  (self.target_brightness - average_brightness) / 128.0))
            desired_alpha = 1.0 + (normalized_error * self.contrast_limit)
            self._contrast_alpha = (0.5 * self._contrast_alpha) + (0.5 * desired_alpha)

            print(
                f"Gerald exposure: avg={average_brightness:.1f}, "
                f"brightness={self._brightness_offset:+.1f}, "
                f"contrast={self._contrast_alpha:.3f}"
            )

            self._brightness_samples = 0
            self._brightness_total = 0.0

        if abs(self._brightness_offset) < 0.1 and abs(self._contrast_alpha - 1.0) < 0.001:
            return frame

        return cv2.convertScaleAbs(
            frame,
            alpha=self._contrast_alpha,
            beta=float(self._brightness_offset),
        )

    def _capture_loop(self) -> None:
        """Read RTSP frames continuously, retaining only the latest frame"""
        while not self._stop_event.is_set():
            cap = cv2.VideoCapture(self.rtsp_url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                time.sleep(1.0)
                continue

            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            while not self._stop_event.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                with self._frame_lock:
                    self._latest_frame = frame

            cap.release()
            time.sleep(0.5)

    def detect_frame(self, frame: ndarray) -> list[dict[str, float]]:
        """Run cat detection on a single BGR frame and return normalized bounding boxes"""
        h, w, _ = frame.shape
        results = self._model.predict(
            frame,
            classes=[CAT_CLASS_ID],
            imgsz=self.img_size,
            conf=self.conf_threshold,
            verbose=False,
        )

        detections: list[dict[str, float]] = []
        for r in results:
            if r.boxes is None or len(r.boxes) == 0:
                continue
            boxes = r.boxes.xyxy.cpu().numpy()
            confs = r.boxes.conf.cpu().numpy()

            for box, conf in zip(boxes, confs):
                x1, y1, x2, y2 = [float(v) for v in box]
                detections.append({
                    "conf": round(float(conf), 2),
                    "x1": max(0.0, min(1.0, x1 / w)),
                    "y1": max(0.0, min(1.0, y1 / h)),
                    "x2": max(0.0, min(1.0, x2 / w)),
                    "y2": max(0.0, min(1.0, y2 / h)),
                })
        return detections

    def _inference_loop(self) -> None:
        """Consume the freshest available frame and publish detections"""
        durations: list[float] = []
        stats_started = time.perf_counter()

        while not self._stop_event.is_set():
            with self._frame_lock:
                frame = self._latest_frame
                self._latest_frame = None

            if frame is None:
                time.sleep(0.01)
                continue

            inference_started = time.perf_counter()
            frame = self._adjust_frame_for_inference(frame)
            detections = self.detect_frame(frame)
            durations.append(time.perf_counter() - inference_started)

            self.on_detections({
                "detections": detections,
                "ts": time.time(),
            })

            elapsed = time.perf_counter() - stats_started
            if elapsed >= self.stats_interval:
                if durations:
                    sorted_durations = sorted(durations)
                    avg_ms = sum(sorted_durations) / len(sorted_durations) * 1000.0
                    min_ms = sorted_durations[0] * 1000.0
                    max_ms = sorted_durations[-1] * 1000.0
                    p95_ms = sorted_durations[min(len(sorted_durations) - 1, int(len(sorted_durations) * 0.95))] * 1000.0
                    infer_fps = len(sorted_durations) / elapsed
                    print(
                        f"Gerald inference stats ({elapsed:.1f}s): "
                        f"frames={len(sorted_durations)}, avg={avg_ms:.1f}ms, "
                        f"p95={p95_ms:.1f}ms, min={min_ms:.1f}ms, "
                        f"max={max_ms:.1f}ms, fps={infer_fps:.2f}, "
                        f"brightness={self._last_average_brightness:.1f}, "
                        f"offset={self._brightness_offset:+.1f}, "
                        f"contrast={self._contrast_alpha:.3f}"
                    )
                else:
                    print(f"Gerald inference stats ({elapsed:.1f}s): frames=0")

                durations.clear()
                stats_started = time.perf_counter()

    def on_detections(self, payload: dict[str, Any]) -> None:
        """Override or attach a handler to receive detection payloads"""