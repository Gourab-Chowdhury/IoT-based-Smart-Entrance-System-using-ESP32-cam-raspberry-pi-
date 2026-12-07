import time
import urllib.request
import json
import cv2

SERVER = "http://localhost:8000"
DEVICE_KEY = "change-me-device"   # must match DEVICE_KEY in app/config.py
DEVICE_ID = "gate1"

cap = cv2.VideoCapture(0)
if not cap.isOpened():
    raise RuntimeError("Could not open laptop webcam")

def send_frame():
    # Grab a fresh frame
    for _ in range(3):
        cap.read()
    ok, frame = cap.read()
    if not ok:
        print("Capture failed")
        return
    ok, buf = cv2.imencode(".jpg", frame)
    if not ok:
        print("JPEG encode failed")
        return

    req = urllib.request.Request(
        f"{SERVER}/api/device/capture?device={DEVICE_ID}",
        data=buf.tobytes(),
        method="POST",
        headers={
            "Content-Type": "image/jpeg",
            "X-Device-Key": DEVICE_KEY,
        },
    )
    with urllib.request.urlopen(req) as resp:
        print("Server:", resp.read().decode())

print("Press Enter to capture a frame (1st: face, 2nd: plate within 90s). Ctrl+C to quit.")
try:
    while True:
        input("\nPress Enter to capture...")
        send_frame()

        # Optional: poll once for guard decision
        poll_req = urllib.request.Request(
            f"{SERVER}/api/device/poll?device={DEVICE_ID}",
            headers={"X-Device-Key": DEVICE_KEY},
        )
        with urllib.request.urlopen(poll_req) as resp:
            print("Poll:", json.loads(resp.read().decode()))
except KeyboardInterrupt:
    pass
finally:
    cap.release()