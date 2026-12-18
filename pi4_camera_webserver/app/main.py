
from gevent import monkey
monkey.patch_all()  # Patch standard library for gevent compatibility (for WebSockets)

import os
import atexit

from flask import Flask, render_template, request
from flask_socketio import SocketIO

from app.state import state
from app.camera import stream
from app.cat_detection import CatDetectionClient
from app.gpio import gpio

# Load environment variables
SOCKETIO_ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("ALLOWED_ORIGINS", "").split(",") if origin.strip()]
CAT_INFERENCE_URL = os.getenv("CAT_INFERENCE_URL", "")
PASSWORD = os.getenv("PASSWORD", "")

# Web app setup
app = Flask(__name__)
socketio = SocketIO(app, async_mode='gevent', cors_allowed_origins=SOCKETIO_ALLOWED_ORIGINS or "*")

# Connect to the separate inference server and relay detections to browser clients.
cat_detector = CatDetectionClient(CAT_INFERENCE_URL,
    lambda payload: socketio.emit("cat_detections", payload)
)
state.set_inference_activity_callback(cat_detector.set_inference_active)
cat_detector.start()

# Routes
@app.route('/')
def index():
    """Serves the main web control interface"""
    return render_template('index.html')

@socketio.on('connect')
def handle_connect():
    """New client connected (to login screen)"""
    print('Client Connected. Awaiting password...')

@ app.route('/check_password', methods=['POST'])
def check_password():
    """Simple password check for login"""
    if request.json.get('password') == PASSWORD:
        state.add_client()
        return {'success': True}, 200
    return {'success': False}, 401

@app.route('/set_laser', methods=['POST'])
def set_laser():
    gpio.set_laser(request.json.get('state'))
    return '', 204

@app.route('/set_crosshair', methods=['POST'])
def set_crosshair():
    state.set_crosshair_overlay(request.json.get('state'))
    return '', 204

@app.route('/set_cat_detection_overlay', methods=['POST'])
def set_cat_detection_overlay():
    state.set_cat_detection_overlay(request.json.get('state'))
    return '', 204

@socketio.on('joystick_move')
def handle_joystick_move(data):
    """
    Receives continuous coordinate streams from the frontend joystick
    """
    #print(f"[MOVE]    X: {data.get('x'):.3f}, Y: {data.get('y'):.3f}")
    gpio.set_pan_tilt_velocity(data.get('x', 0), data.get('y', 0))

@app.route('/get_state')
def get_state():
    return state.get_state()

@socketio.on('disconnect')
def handle_disconnect():
    """Client disconnected"""
    state.remove_client()

@atexit.register
def global_shutdown():
    """Shutdown handler to clean up resources on exit"""
    cat_detector.stop()
    stream.close()
    gpio.close()

# Development testing entry point
if __name__ == '__main__':
    try:
        socketio.run(app, host='0.0.0.0', port=5000, debug=True, use_reloader=False)
    except KeyboardInterrupt:
        pass
