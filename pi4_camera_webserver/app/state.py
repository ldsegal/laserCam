import os
import threading
from dotenv import load_dotenv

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
        load_dotenv()  # Load secrets from .env file
        self._lock = threading.Lock()  # Thread-safety!
        self._num_clients: int = 0
        self._stream_idle_timer: threading.Timer | None = None
        self._crosshair_overlay: bool = False
        self._cat_detection: bool = False
        self._cat_detection_overlay: bool = False

    def get_app_password(self) -> str:
        """Get app password from .env file"""
        return os.getenv("PASSWORD", "")

    def set_crosshair_overlay(self, enable: bool) -> None:
        """Enable or disable crosshair overlay"""
        self._crosshair_overlay = bool(enable)

    def set_cat_detection(self, enable: bool) -> None:
        """Enable or disable cat detection inferences"""
        self._cat_detection = bool(enable)

    def set_cat_detection_overlay(self, enable: bool) -> None:
        """Enable or disable cat detection overlay"""
        self._cat_detection_overlay = bool(enable)

    def add_client(self) -> None:
        """Add client to stream"""
        with self._lock:
            self._num_clients += 1
            print(f'Client joined. Active Viewers: {self._num_clients}')
            if self._stream_idle_timer:
                self._stream_idle_timer.cancel() # Cancel any existing timer
                self._stream_idle_timer = None
            if stream.is_idle():
                stream.start() # Start stream if it was idle

    def remove_client(self) -> None:
        """Remove client from stream"""
        with self._lock:
            self._num_clients = max(0, self._num_clients - 1)
            print(f"Client Disconnected. Active Viewers: {self._num_clients}")
            if self._num_clients == 0:
                if self._stream_idle_timer:
                    self._stream_idle_timer.cancel() # Cancel any existing timer
                self._stream_idle_timer = threading.Timer(STREAM_IDLE_TIMEOUT, stream.idle)
                self._stream_idle_timer.start() # Set timer to idle stream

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