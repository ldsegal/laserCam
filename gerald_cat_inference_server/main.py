import time
from flask import Flask
from flask_socketio import SocketIO

from cat_inference import CatInference

PI_RSTP_URL = "rtsp://192.168.1.207:8554/laserCam" # RTSP URL of the Pi camera stream
YOLO_MODEL_DIR = "yolo26n_openvino_model" # Dir containing the YOLOv8 model files (OpenVINO format)
HOST = "0.0.0.0"
PORT = 5050


app = Flask(__name__)
socketio = SocketIO(app, async_mode="threading", cors_allowed_origins="*")
detector = CatInference(rtsp_url=PI_RSTP_URL, model_dir=YOLO_MODEL_DIR)

def emit_detections(payload: dict) -> None:
    """Broadcast cat detection results back to laserCam Pi client"""
    socketio.emit("cat_detections", payload)
detector.on_detections = emit_detections

@socketio.on("connect")
def handle_connect() -> None:
    """Send an immediate empty/latest heartbeat on client connect"""
    socketio.emit("cat_detections", {"detections": [], "ts": time.time()})

if __name__ == "__main__":
    detector.start()
    try:
        socketio.run(app, host=HOST, port=PORT, allow_unsafe_werkzeug=True)
    finally:
        detector.stop()