import time
import threading
from typing import Any

import cv2
from numpy import ndarray
from ultralytics import YOLO

CAT_CLASS_ID = 15 # COCO class ID for 'cat'
DEFAULT_IMG_SIZE = 640 # Default image size for YOLO inference
DEFAULT_CONF_THRESHOLD = 0.35 # Default confidence threshold for YOLO inference


class CatInference:
    """Pull frames from an RTSP stream and run OpenVINO YOLO cat inference"""

    def __init__(self, rtsp_url: str, model_dir: str,
        img_size: int = DEFAULT_IMG_SIZE,
        conf_threshold: float = DEFAULT_CONF_THRESHOLD,
        stats_interval: float = 10.0
    ) -> None:
        self.rtsp_url = rtsp_url
        self.img_size = img_size
        self.conf_threshold = conf_threshold
        self.stats_interval = stats_interval

        self._model = YOLO(model_dir, task="detect")  # Load the YOLO model
        self._frame_lock = threading.Lock()
        self._latest_frame: ndarray | None = None
        self._stop_event = threading.Event()
        self._active_lock = threading.Lock()
        self._active = False
        self._capture_thread: threading.Thread | None = None
        self._infer_thread: threading.Thread | None = None

    def start(self) -> None:
        """Start capture and inference threads in active mode"""
        with self._active_lock:
            if self._active:
                if self._capture_thread is not None and self._capture_thread.is_alive():
                    return

            self._active = True
            self._stop_event.clear()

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
                        f"max={max_ms:.1f}ms, fps={infer_fps:.2f}"
                    )
                else:
                    print(f"Gerald inference stats ({elapsed:.1f}s): frames=0")

                durations.clear()
                stats_started = time.perf_counter()

    def on_detections(self, payload: dict[str, Any]) -> None:
        """Override or attach a handler to receive detection payloads"""
