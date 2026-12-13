import cv2
import numpy as np
from ultralytics import YOLO

COCO_CAT_CLASS = 15 # COCO (Common Objects in Context) class index for 'cat'
CROSSHAIR_OFFSET_X = 93
CROSSHAIR_OFFSET_Y = -135

class _ImageProcessor():
    """
    Class to handle image processing tasks and overlay drawing on video frames using OpenCV
    """
    def __init__(self):
        # State vars
        self._classifier = YOLO("yolo26n_ncnn_model", task="detect") # Load pre-trained model for object detection/tracking (YOLO26 exported to NCNN)
        self._inference_running = False
        self._last_inference_result = ([], [], []) # Placeholder for last inference results (boxes, ids, confidences)

        self._cat_detection_enabled = False
        self._crosshair_enabled = False

    def enable_crosshair(self, enable: bool) -> None:
        """Enable or disable crosshair overlay"""
        self._crosshair_enabled = enable

    def draw_overlays(self, frame: np.ndarray) -> None:
        """Draw any enabled overlays on the given video frame"""
        if self._cat_detection_enabled:
            self._track_and_draw_cats(frame)

        if self._crosshair_enabled:
            self._draw_crosshair(frame)

    def _track_and_draw_cats(self, frame: np.ndarray) -> None:
        """Detect and track cats in the frame, drawing bounding boxes and labels"""
        if not self._inference_running:
            self._inference_running = True
            results = self._classifier.track(frame, stream=True, persist=True, classes=[COCO_CAT_CLASS], imgsz=320, verbose=False)
            for result in results:
                if result.boxes is not None and result.boxes.id is not None:
                    boxes = result.boxes.xyxy.numpy() # type: ignore
                    track_ids = result.boxes.id.numpy().astype(int) # type: ignore
                    confidences = result.boxes.conf.numpy() # type: ignore
                    self._last_inference_result = (boxes, track_ids, confidences)
            self._inference_running = False
        self._draw_cats(frame, self._last_inference_result)
        
    def _draw_cats(self, frame: np.ndarray, tracking_results: tuple) -> None:
        boxes, track_ids, confidences = tracking_results
        for box, track_id, conf in zip(boxes, track_ids, confidences):
            xmin, ymin, xmax, ymax = map(int, box)
            
            # Draw bounding box
            cv2.rectangle(frame, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)
            
            # Create text overlay
            label = f"Cat #{track_id} ({conf:.2f})"
            cv2.putText(frame, label, (xmin, ymin - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

    @staticmethod
    def _draw_crosshair(frame: np.ndarray) -> None:
        """Draw crosshair marker on frame"""
        height, width, _ = frame.shape
        cv2.drawMarker(frame, ((width // 2) + CROSSHAIR_OFFSET_X, (height // 2) + CROSSHAIR_OFFSET_Y), (255, 0, 0), cv2.MARKER_CROSS, 40, 4)

# Singleton ImageProcessor instance
imageProcessor = _ImageProcessor()