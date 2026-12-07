"""All settings live here. Every value can be overridden with an environment variable."""
import os                                                       # to read environment variables
from pathlib import Path                                        # clean path handling

BASE_DIR = Path(__file__).resolve().parent.parent               # project root folder
DATA_DIR = BASE_DIR / "data"                                    # where DB + images are stored
FACE_DIR = DATA_DIR / "faces"                                   # enrolled face photos
CAPTURE_DIR = DATA_DIR / "captures"                             # photos sent by the ESP32-CAM
DB_PATH = DATA_DIR / "entrance.db"                              # SQLite database file
MODEL_DIR = BASE_DIR / "models"                                 # ONNX face models folder
DETECTOR_MODEL = MODEL_DIR / "face_detection_yunet_2023mar.onnx"      # face finder model
RECOGNIZER_MODEL = MODEL_DIR / "face_recognition_sface_2021dec.onnx"  # face fingerprint model

ADMIN_USER = os.getenv("ADMIN_USER", "admin")                   # admin dashboard username
ADMIN_PASS = os.getenv("ADMIN_PASS", "change-me-admin")         # admin dashboard password (CHANGE!)
GUARD_USER = os.getenv("GUARD_USER", "guard")                   # guard dashboard username
GUARD_PASS = os.getenv("GUARD_PASS", "change-me-guard")         # guard dashboard password (CHANGE!)
DEVICE_KEY = os.getenv("DEVICE_KEY", "change-me-device")        # secret the ESP32-CAM sends in a header

FACE_THRESHOLD = float(os.getenv("FACE_THRESHOLD", "0.363"))    # cosine score needed to accept a face (SFace default)
PLATE_MIN_SIMILARITY = float(os.getenv("PLATE_MIN_SIMILARITY", "0.85"))  # 1.0 = exact, lower tolerates OCR typos
PLATE_MIN_CONF = float(os.getenv("PLATE_MIN_CONF", "40"))       # minimum OCR confidence (0-100)
PLATE_LANG = os.getenv("PLATE_LANG", "eng")                     # Tesseract language; use "eng+ben" for Bangla plates
SESSION_WINDOW = int(os.getenv("SESSION_WINDOW", "90"))         # seconds in which several photos join ONE entry
AUTO_OPEN_ON_MATCH = os.getenv("AUTO_OPEN_ON_MATCH", "0") == "1"  # 1 = open gate without guard when matched
MAX_IMAGE_WIDTH = int(os.getenv("MAX_IMAGE_WIDTH", "800"))      # downscale big images for speed
