import threading
from collections.abc import Callable
from typing import Any

import socketio


class CatDetectionClient:
    """Connect to the remote inference server and relay detection payloads."""

    def __init__(self, url: str, on_detections: Callable[[dict[str, Any]], None]) -> None:
        self._url = url
        self._on_detections = on_detections
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._client = socketio.Client(reconnection=True)
        self._client.on("cat_detections", self._handle_detections)
        self._desired_active = False

    def set_inference_active(self, active: bool) -> None:
        """Send a deep-sleep or active signal to the inference server."""
        active = bool(active)
        self._desired_active = active
        if self._client.connected:
            self._client.emit("set_inference_active", {"active": active})

    def _handle_detections(self, payload: dict[str, Any]) -> None:
        if not self._stop_event.is_set():
            self._on_detections(payload)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._client.connect(self._url, transports=["websocket"])
                self._client.emit("set_inference_active", {"active": self._desired_active})
                self._client.wait()
            except socketio.exceptions.ConnectionError:
                print(f"Cat inference server unavailable: {self._url}")
            except Exception as error:
                print(f"Cat inference connection error: {error}")
            finally:
                if self._client.connected:
                    self._client.disconnect()

            if not self._stop_event.wait(5.0):
                continue

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._client.connected:
            self._client.disconnect()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
