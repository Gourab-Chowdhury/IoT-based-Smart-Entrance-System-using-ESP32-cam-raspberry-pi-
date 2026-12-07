# IoT-based Smart Entrance System — Setup Manual

Face recognition + number-plate reading with ONE ESP32-CAM, a security-guard dashboard and an admin dashboard.

## 1. How it works (and why a server is needed)
An ESP32 has ~520 KB RAM and no GPU, so it **cannot** run face recognition or OCR. The professional design is:

```
 ESP32-CAM  --(WiFi, JPEG)-->  Python server (PC / Raspberry Pi 4-5 / mini-PC)
 (camera + gate relay)  <--(open / deny)--   |-- Face AI (OpenCV YuNet + SFace, one-shot)
                                             |-- Plate AI (OpenCV + Tesseract OCR)
                                             |-- SQLite database + FastAPI web app
                                                   |-- /guard  (security guard)
                                                   |-- /admin  (main admin)
```
The ESP32 firmware is tiny and fast: capture → upload → wait → pulse relay.

**One camera, two jobs:** the ESP32 takes 2 photos per arrival (default 4 s apart). The server merges photos taken within 90 s into ONE entry: it uses the first photo where it finds a face and the first one where it finds a plate. A single photo containing both also works. If the car is stopped so the driver's face and the plate are both visible, set `SHOTS = 1`.

**Rule:** access is "MATCHED" only if the recognised person *owns* the plate that was read. The guard then presses ALLOW or DENY (the guard can override). Set `AUTO_OPEN_ON_MATCH=1` to skip the guard for matched cars.

## 2. What you need
- ESP32-CAM (AI Thinker) + ESP32-CAM-MB programmer board (or FTDI 3.3 V/5 V)
- 5 V relay module, push button (or PIR sensor), 5 V 2 A power supply
- Server computer with Python 3.10+ on the same WiFi/LAN

## 3. Server installation
```bash
cd smart_entrance
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
python download_models.py           # downloads 2 small face models (~40 MB) into ./models
```
Install the **Tesseract OCR program** (separate from pip):
- Ubuntu / Raspberry Pi: `sudo apt install tesseract-ocr tesseract-ocr-ben`
- Windows: installer from https://github.com/UB-Mannheim/tesseract/wiki (tick *Bengali* in languages) and add it to PATH
- macOS: `brew install tesseract tesseract-lang`

### Set passwords (important!)
```bash
export ADMIN_USER=admin   ADMIN_PASS='change-me-admin'
export GUARD_USER=guard   GUARD_PASS='change-me-guard'
export DEVICE_KEY='long-random-secret-for-esp32'
export PLATE_LANG=eng            # use eng+ben for Bangla plates (needs tesseract-ocr-ben)
```
(Windows PowerShell: `$env:ADMIN_PASS="..."`.)

### Start
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
Open `http://SERVER_IP:8000/guard` and `http://SERVER_IP:8000/admin`. Find SERVER_IP with `ipconfig` / `ip a`. Give the server a fixed IP in your router.

### Without ESP32-Cam
Run `python webcam_client.py` in the `app` directory by different terminal/powershell. 


### Auto-start on Linux (production)
Create `/etc/systemd/system/entrance.service`:
```ini
[Unit]
Description=Smart Entrance
After=network.target
[Service]
WorkingDirectory=/home/pi/smart_entrance
Environment=ADMIN_PASS=... GUARD_PASS=... DEVICE_KEY=...
ExecStart=/home/pi/smart_entrance/venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always
[Install]
WantedBy=multi-user.target
```
Then: `sudo systemctl enable --now entrance`.

## 4. Flash the ESP32-CAM
1. Install Arduino IDE 2.x → Boards Manager → install **esp32 by Espressif** (3.x).
2. Open `firmware/esp32cam/esp32cam.ino`. Edit WiFi name/password, `SERVER` (your server IP), `DEVICE_KEY` (same as server).
3. Tools → Board: **AI Thinker ESP32-CAM**; Partition: *Huge APP*; PSRAM: *Enabled*.
4. With the MB programmer board just click Upload. With an FTDI: connect GPIO0 to GND, press RESET, upload, then remove the jumper and press RESET.
5. Serial Monitor at 115200 shows the IP and every upload result.

### Wiring
| ESP32-CAM | Connect to |
|---|---|
| 5V / GND | 5 V supply (stable 2 A; weak power = random reboots) |
| GPIO13 | push button → GND (or PIR output) |
| GPIO14 | relay module IN |
| Relay VCC/GND | 5 V / GND |
Relay COM/NO contacts go to your gate controller's "open" input (never connect mains directly to the ESP32).

## 5. Camera placement tips (accuracy)
- Mount at driver-window height, 1–2 m from the stopping line, good even lighting (no backlight). Add a lamp at night.
- Plate must be at least ~120 px wide in the photo; face at least ~80 px.
- Enrol faces with a clear, front-facing, well-lit photo.

## 6. Tuning (environment variables)
| Variable | Default | Meaning |
|---|---|---|
| FACE_THRESHOLD | 0.363 | Higher = stricter face match |
| PLATE_MIN_SIMILARITY | 0.85 | 1.0 = exact plate; lower tolerates OCR typos |
| PLATE_MIN_CONF | 40 | Minimum OCR confidence |
| SESSION_WINDOW | 90 | Seconds in which photos join one entry |
| AUTO_OPEN_ON_MATCH | 0 | 1 = open automatically when matched |

## 7. Troubleshooting
| Problem | Fix |
|---|---|
| Server crashes at start, model file error | Run `python download_models.py` |
| "Tesseract is not installed" in log | Install the Tesseract program, add to PATH |
| ESP32 HTTP -1 | Wrong server IP, firewall blocking port 8000, or different WiFi |
| ESP32 HTTP 401 | DEVICE_KEY differs between firmware and server |
| ESP32 reboots when taking photo | Weak power supply; add 470 µF capacitor |
| Plate never read | Move camera closer, improve light, raise resolution to `FRAMESIZE_XGA` |
| Bangla plates unread | `PLATE_LANG=eng+ben` and install `tesseract-ocr-ben` |

## 8. Security notes
Change all default passwords. Use HTTP only on a private LAN; for internet access put the server behind HTTPS (e.g. Caddy/nginx). Back up `data/` regularly (database + photos).
Face images are personal data — keep the server physically secure and tell users how they are stored.

## 9. Folder map
```
app/main.py          web server + API       app/database.py   SQLite functions
app/face_engine.py   face recognition       app/plate_engine.py plate reader
app/config.py        settings               app/static/       guard.html, admin.html
firmware/esp32cam/   ESP32-CAM code         data/             database + images (auto-created)
```
