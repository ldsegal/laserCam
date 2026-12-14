import time
import threading
from typing import Any

import cv2
from numpy import ndarray
from ultralytics import YOLO

CAT_CLASS_ID = 15 # COCO class ID for 'cat'
DEFAULT_IMG_SIZE = 320 # Default image size for YOLO inference
DEFAULT_CONF_THRESHOLD = 0.35 # Default confidence threshold for YOLO inference


class CatInference:
    """Continuously pulls frames from an RTSP stream and runs OpenVINO YOLO cat inference"""

    def __init__(self, rtsp_url: str, model_dir: str, 
        img_size: int = DEFAULT_IMG_SIZE, 
        conf_threshold: float = DEFAULT_CONF_THRESHOLD
    ) -> None:
        self.rtsp_url = rtsp_url
        self.img_size = img_size
        self.conf_threshold = conf_threshold

        self._model = YOLO(model_dir, task="detect")  # Load the YOLO model
        self._frame_lock = threading.Lock()
        self._latest_frame: ndarray | None = None
        self._stop_event = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._infer_thread: threading.Thread | None = None

    def start(self) -> None:
        """Start background RTSP capture and inference threads"""
        if self._capture_thread is not None and self._capture_thread.is_alive():
            return

        self._stop_event.clear()
        self._capture_thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._infer_thread = threading.Thread(target=self._inference_loop, daemon=True)
        self._capture_thread.start()
        self._infer_thread.start()

    def stop(self) -> None:
        """Stop background capture and inference threads"""
        self._stop_event.set()
        if self._capture_thread is not None and self._capture_thread.is_alive():
            self._capture_thread.join(timeout=2.0)
        if self._infer_thread is not None and self._infer_thread.is_alive():
            self._infer_thread.join(timeout=2.0)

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
        while not self._stop_event.is_set():
            with self._frame_lock:
                frame = self._latest_frame
                self._latest_frame = None

            if frame is None:
                time.sleep(0.01)
                continue

            detections = self.detect_frame(frame)
            self.on_detections({
                "detections": detections,
                "ts": time.time(),
            })

    def on_detections(self, payload: dict[str, Any]) -> None:
        """Override or attach a handler to receive detection payloads"""