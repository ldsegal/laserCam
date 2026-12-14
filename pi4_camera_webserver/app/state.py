import os
import threading
from collections.abc import Callable

from app.camera import stream


# Misc calibrations
STREAM_IDLE_TIMEOUT = 10.0 # Seconds of inactivity before pausing stream
CROSSHAIR_OFFSET_X = 93
CROSSHAIR_OFFSET_Y = -135

class _State():
    """
    Class to manage all non-hardware related global app state vars (overlay settings, timers, etc.)
    """
    def __init__(self):
        self._lock = threading.Lock()  # Thread-safety!
        self._num_clients: int = 0
        self._stream_idle_timer: threading.Timer | None = None
        self._crosshair_overlay: bool = False
        self._cat_detection: bool = False
        self._cat_detection_overlay: bool = False
        self._inference_activity_callback: Callable[[bool], None] | None = None

    def get_app_password(self) -> str:
        """Get app password from .env file"""
        return os.getenv("PASSWORD", "")

    def set_crosshair_overlay(self, enable: bool) -> None:
        """Enable or disable crosshair overlay"""
        self._crosshair_overlay = bool(enable)

    def set_cat_detection(self, enable: bool) -> None:
        """Enable or disable cat detection inferences"""
        self._cat_detection = bool(enable)
        self._notify_inference_activity()

    def set_cat_detection_overlay(self, enable: bool) -> None:
        """Enable or disable cat detection overlay and inference."""
        enable = bool(enable)
        self._cat_detection_overlay = enable
        self._cat_detection = enable
        self._notify_inference_activity()

    def set_inference_activity_callback(self, callback: Callable[[bool], None]) -> None:
        """Register a callback that receives whether Gerald should be active."""
        self._inference_activity_callback = callback
        callback(self.is_cat_detection_active())

    def is_cat_detection_active(self) -> bool:
        """Cat inference is active only when the stream is live and Cat Boxes is enabled."""
        with self._lock:
            return self._cat_detection_overlay and not stream.is_idle()

    def _notify_inference_activity(self) -> None:
        if self._inference_activity_callback:
            self._inference_activity_callback(self.is_cat_detection_active())

    def add_client(self) -> None:
        """Add client to stream"""
        with self._lock:
            self._num_clients += 1
            print(f'Client joined. Active Viewers: {self._num_clients}')
            if self._stream_idle_timer:
                self._stream_idle_timer.cancel()
                self._stream_idle_timer = None
            if stream.is_idle():
                stream.start()
        self._notify_inference_activity()

    def remove_client(self) -> None:
        """Remove client from stream"""
        with self._lock:
            self._num_clients = max(0, self._num_clients - 1)
            print(f"Client Disconnected. Active Viewers: {self._num_clients}")
            if self._num_clients == 0:
                if self._stream_idle_timer:
                    self._stream_idle_timer.cancel()

                def idle_stream_and_notify() -> None:
                    stream.idle()
                    self._notify_inference_activity()

                self._stream_idle_timer = threading.Timer(STREAM_IDLE_TIMEOUT, idle_stream_and_notify)
                self._stream_idle_timer.start()

    def get_state(self) -> dict:
        with self._lock:
            return {
                "crosshair": self._crosshair_overlay,
                "cat_detection": self._cat_detection,
                "cat_detection_overlay": self._cat_detection_overlay,
                "crosshair_offset_x": CROSSHAIR_OFFSET_X,
                "crosshair_offset_y": CROSSHAIR_OFFSET_Y,
            }

# Singleton State instance
state = _State()