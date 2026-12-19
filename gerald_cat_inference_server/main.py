import os
import time
from flask import Flask
from flask_socketio import SocketIO

from cat_inference import CatInference

YOLO_MODEL_DIR = "yolo26n_openvino_model" # Dir containing the YOLOv8 model files (OpenVINO format)
PI_RTSP_URL = os.getenv("PI_RTSP_URL", "") # RTSP URL of the Pi camera stream
HOST = os.getenv("HOST", "0.0.0.0") # Host to bind the Flask server to
PORT = int(os.getenv("PORT", 5050)) # Port to bind the Flask server to


app = Flask(__name__)
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")
detector = CatInference(rtsp_url=PI_RTSP_URL, model_dir=YOLO_MODEL_DIR)

def emit_detections(payload: dict) -> None:
    """Broadcast cat detection results back to laserCam Pi client"""
    socketio.emit("cat_detections", payload)
detector.on_detections = emit_detections

@socketio.on("connect")
def handle_connect() -> None:
    """Send an immediate empty/latest heartbeat on client connect"""
    socketio.emit("cat_detections", {"detections": [], "ts": time.time()})

@socketio.on("set_inference_active")
def handle_set_inference_active(payload: dict | bool) -> None:
    """Activate capture/inference or return Gerald to deep-sleep mode."""
    if isinstance(payload, dict):
        active = payload.get("active", False)
    else:
        active = payload
    detector.set_active(bool(active))


if __name__ == "__main__":
    try:
        socketio.run(app, host=HOST, port=PORT, allow_unsafe_werkzeug=True)
    finally:
        detector.stop()
