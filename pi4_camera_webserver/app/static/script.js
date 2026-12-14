import nipplejs from "https://unpkg.com/nipplejs/dist/index.mjs";

// Page elements
const passwordInput = document.getElementById("input");
const loginContainer = document.getElementById("login");
const appContainer = document.getElementById("app-container");
const video = document.getElementById("stream");
const status = document.getElementById("status");
const overlayCanvas = document.getElementById("overlay");
const overlayContext = overlayCanvas.getContext("2d");
const overlays = new Map();
let catDetections = [];

// Socket.IO handles joystick commands sent to the Raspberry Pi.
const socket = io({ path: "/socket.io/" });

socket.on("cat_detections", (payload) => {
    catDetections = Array.isArray(payload?.detections) ? payload.detections : [];
    drawOverlays();
});

// Dynamic joystick size is based on the smaller window dimension.
const dynamicSize = Math.min(window.innerWidth, window.innerHeight) * 0.40;

/*
 * Limits how often a function may run.
 * The joystick uses this to send movement commands at approximately 30 FPS.
 */
function throttle(callback, delay) {
    let lastCall = 0;

    return function (...args) {
        const now = Date.now();
        if (now - lastCall >= delay) {
            lastCall = now;
            callback(...args);
        }
    };
}

/*
 * Registers one independently enabled drawing layer.
 * Each drawing function receives the canvas, context, and its saved configuration.
 */
function registerOverlay(name, drawFunction, configuration = {}) {
    overlays.set(name, {
        enabled: false,
        configuration,
        draw: drawFunction
    });
}

// Updates one overlay without affecting any other registered overlays.
function setOverlayEnabled(name, enabled, configuration = {}) {
    const overlay = overlays.get(name);
    if (!overlay) return;

    overlay.enabled = Boolean(enabled);
    overlay.configuration = { ...overlay.configuration, ...configuration };
    drawOverlays();
}

// Clears and redraws every enabled overlay in registration order.
function drawOverlays() {
    overlayContext.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);

    for (const overlay of overlays.values()) {
        if (!overlay.enabled) continue;

        overlayContext.save();
        overlay.draw(overlayCanvas, overlayContext, overlay.configuration);
        overlayContext.restore();
    }
}

/*
 * Draws the crosshair overlay.
 * This is currently the only registered overlay, but future overlays can use
 * the same canvas and registerOverlay() API.
 */
function drawCrosshair(canvas, context, configuration) {
    const x = (canvas.width / 2) + configuration.offsetX;
    const y = (canvas.height / 2) + configuration.offsetY;

    context.strokeStyle = "#ff0000";
    context.lineWidth = 4;
    context.beginPath();
    context.moveTo(x - 20, y);
    context.lineTo(x + 20, y);
    context.moveTo(x, y - 20);
    context.lineTo(x, y + 20);
    context.stroke();
}

registerOverlay("crosshair", drawCrosshair, {
    offsetX: 93,
    offsetY: -135
});

// Loads backend overlay state so refreshing restores the current overlays.
async function syncOverlayState() {
    try {
        const response = await fetch("/get_state");
        if (!response.ok) return;

        const currentState = await response.json();

        document.getElementById("crosshair").checked = currentState.crosshair;
        setOverlayEnabled("crosshair", currentState.crosshair, {
            offsetX: currentState.crosshair_offset_x,
            offsetY: currentState.crosshair_offset_y
        });

        document.getElementById("cat_detection_overlay").checked = currentState.cat_detection_overlay;
        setOverlayEnabled("cat_detection_overlay", currentState.cat_detection_overlay);
    } catch (error) {
        console.error("Error loading overlay state:", error);
    }
}

// Password submission: Enter logs in and opens the application interface.
passwordInput.addEventListener("keypress", async (event) => {
    if (event.key !== "Enter") return;

    const response = await fetch("/check_password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: passwordInput.value })
    });

    const result = await response.json();

    if (result.success) {
        loginContainer.style.display = "none";
        appContainer.style.display = "block";
        syncOverlayState();
        connect();
    } else {
        passwordInput.value = "";
        passwordInput.style.borderColor = "red";
        setTimeout(() => {
            passwordInput.style.borderColor = "";
        }, 500);
    }
});

/*
 * Establishes WebRTC with MediaMTX.
 * If the stream is not ready, retries until a connection succeeds.
 */
async function connect() {
    const peerConnection = new RTCPeerConnection();

    peerConnection.ontrack = (event) => {
        status.style.display = "none";
        video.style.display = "block";
        video.srcObject = event.streams[0];
    };

    peerConnection.addTransceiver("video", { direction: "recvonly" });

    try {
        const offer = await peerConnection.createOffer();
        await peerConnection.setLocalDescription(offer);

        const response = await fetch("/stream/laserCam/whep", {
            method: "POST",
            headers: { "Content-Type": "application/sdp" },
            body: peerConnection.localDescription.sdp
        });

        if (response.status !== 200 && response.status !== 201) {
            throw new Error("Stream not ready");
        }

        const answer = await response.text();
        await peerConnection.setRemoteDescription({ type: "answer", sdp: answer });
    } catch (error) {
        setTimeout(connect, 500);
    }
}

// Connects an on/off checkbox to a Flask route.
function setupToggle(checkboxId, route, onChanged) {
    const checkbox = document.getElementById(checkboxId);

    checkbox.addEventListener("change", (event) => {
        const isChecked = event.target.checked;

        fetch(route, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ state: isChecked })
        })
        .then((response) => {
            if (response.ok) {
                console.log("Action successful");
                if (onChanged) onChanged(isChecked);
            } else {
                console.error("Server returned error:", response.status);
            }
        })
        .catch((error) => console.error("Error:", error));
    });
}

// Initialize laser and crosshair controls.
setupToggle("laser", "/set_laser");
setupToggle("crosshair", "/set_crosshair", (isChecked) => {
    setOverlayEnabled("crosshair", isChecked);
});
setupToggle("cat_detection_overlay", "/set_cat_detection_overlay", (isChecked) => {
    setOverlayEnabled("cat_detection_overlay", isChecked);
});

/*
 * Creates the virtual joystick.
 * Sending (0, 0) stops the pan/tilt motors when the user releases it.
 */
const joystick = nipplejs.create({
    zone: document.getElementById("joystick-zone"),
    mode: "static",
    color: {
        front: 'url("static/aim.svg") center/75% no-repeat, ' +
            "linear-gradient(135deg, #ff1100, #540169)",
        back: "rgba(236, 8, 8, 0.2)"
    },
    size: dynamicSize,
    position: { left: "50%", top: "50%" },
    restJoystick: true
});

const throttledJoystickMove = throttle((event) => {
    const vector = event.data.vector;
    socket.emit("joystick_move", {
        x: vector.x,
        y: vector.y
    });
}, 33);

joystick.on("move", (event) => {
    throttledJoystickMove(event);
});

joystick.on("end", () => {
    socket.emit("joystick_move", { x: 0, y: 0 });
});

// Enter fullscreen for either landscape orientation after device rotation.
window.addEventListener("orientationchange", () => {
    if (window.orientation === 90 || window.orientation === -90) {
        if (!document.fullscreenElement) {
            appContainer.requestFullscreen().catch((error) => {
                console.log("Fullscreen request failed:", error);
            });
        }
    } else if (document.fullscreenElement) {
        document.exitFullscreen();
    }
});

function drawCatBoxes(canvas, context) {
    context.strokeStyle = "#00ff66";
    context.fillStyle = "#00ff66";
    context.lineWidth = 4;
    context.font = "24px sans-serif";

    for (const detection of catDetections) {
        const x1 = Math.max(0, Math.min(canvas.width, detection.x1 * canvas.width));
        const y1 = Math.max(0, Math.min(canvas.height, detection.y1 * canvas.height));
        const x2 = Math.max(0, Math.min(canvas.width, detection.x2 * canvas.width));
        const y2 = Math.max(0, Math.min(canvas.height, detection.y2 * canvas.height));

        context.strokeRect(x1, y1, x2 - x1, y2 - y1);

        const label = `cat ${Math.round((detection.conf || 0) * 100)}%`;
        context.fillText(label, x1 + 4, Math.max(24, y1 - 6));
    }
}

registerOverlay("cat_detection_overlay", drawCatBoxes);
