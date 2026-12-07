"""FastAPI server: ESP32 endpoints + Guard dashboard API + Admin dashboard API."""
import secrets                                                  # safe password comparison
import uuid                                                     # unique file names
import cv2                                                      # decode / save images
import numpy as np                                              # bytes -> array
from pathlib import Path                                        # paths
from fastapi import FastAPI, Depends, HTTPException, Request, Header, UploadFile, File, Form
from fastapi.concurrency import run_in_threadpool               # run slow AI code without blocking the server
from fastapi.responses import FileResponse, RedirectResponse    # file + redirect replies
from fastapi.security import HTTPBasic, HTTPBasicCredentials    # browser login popup
from . import config, database as db                            # settings + database
from .face_engine import FaceEngine                             # face AI
from .plate_engine import PlateEngine, normalize, similar       # plate AI + helpers

app = FastAPI(title="IoT Smart Entrance System")                # the web application
security = HTTPBasic()                                          # login popup helper
STATIC = Path(__file__).parent / "static"                       # folder with the two dashboards
face_engine = None                                              # loaded on start-up
plate_engine = PlateEngine()                                    # cheap to create

@app.on_event("startup")
def startup():
    """Runs once when the server starts: create DB and load AI models."""
    global face_engine
    db.init_db()                                                # create tables
    face_engine = FaceEngine()                                  # load ONNX models (fails clearly if missing)

# ---------------- authentication ----------------
def _check(cred: HTTPBasicCredentials, user, pwd) -> bool:
    """Constant-time username+password comparison."""
    return secrets.compare_digest(cred.username, user) and secrets.compare_digest(cred.password, pwd)

def guard_auth(cred: HTTPBasicCredentials = Depends(security)) -> str:
    """Allow guard OR admin. Returns the username."""
    if _check(cred, config.GUARD_USER, config.GUARD_PASS) or _check(cred, config.ADMIN_USER, config.ADMIN_PASS):
        return cred.username
    raise HTTPException(401, "Login required", headers={"WWW-Authenticate": "Basic"})

def admin_auth(cred: HTTPBasicCredentials = Depends(security)) -> str:
    """Allow admin only."""
    if _check(cred, config.ADMIN_USER, config.ADMIN_PASS):
        return cred.username
    raise HTTPException(401, "Admin login required", headers={"WWW-Authenticate": "Basic"})

# ---------------- pages ----------------
@app.get("/")
def home():
    """Send visitors to the guard page."""
    return RedirectResponse("/guard")

@app.get("/guard")
def guard_page(_: str = Depends(guard_auth)):
    """Guard dashboard HTML."""
    return FileResponse(STATIC / "guard.html")

@app.get("/admin")
def admin_page(_: str = Depends(admin_auth)):
    """Admin dashboard HTML."""
    return FileResponse(STATIC / "admin.html")

@app.get("/api/media/{kind}/{name}")
def media(kind: str, name: str, _: str = Depends(guard_auth)):
    """Serve a stored image (kind = faces | captures). Only plain file names are allowed."""
    folder = {"faces": config.FACE_DIR, "captures": config.CAPTURE_DIR}.get(kind)
    if not folder or name != Path(name).name:                   # block '../' tricks
        raise HTTPException(404)
    path = folder / name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)

# ---------------- ESP32-CAM endpoints ----------------
def evaluate(face_seen, face_pid, plate_text):
    """Decide MATCHED / MISMATCH / WAITING. Returns (state, reason, plate_owner_names)."""
    owners, owner_ids = [], set()                               # who owns the plate we read
    if plate_text:
        for v in db.list_vehicles():                            # compare with every registered plate
            if similar(v["plate"], plate_text) >= config.PLATE_MIN_SIMILARITY:
                owners.append(v["owner"]); owner_ids.add(v["person_id"])
    owner_txt = ", ".join(sorted(set(owners)))                  # readable owner list
    if not face_seen or not plate_text:                         # one half still missing
        missing = "face" if not face_seen else "number plate"
        return "WAITING", f"Waiting for {missing}", owner_txt
    if face_pid is None:                                        # face seen but not enrolled
        return "MISMATCH", "Face is not registered", owner_txt
    if not owner_ids:                                           # plate not enrolled
        return "MISMATCH", "Number plate is not registered", owner_txt
    if face_pid in owner_ids:                                   # face owner == plate owner
        return "MATCHED", "Person and vehicle match", owner_txt
    return "MISMATCH", "Plate belongs to a different person", owner_txt

def process_frame(device: str, img, raw_jpeg: bytes) -> dict:
    """Run face + plate AI on one frame and merge the result into the current entry."""
    h, w = img.shape[:2]
    if w > config.MAX_IMAGE_WIDTH:                              # shrink huge frames for speed
        img = cv2.resize(img, (config.MAX_IMAGE_WIDTH, int(h * config.MAX_IMAGE_WIDTH / w)))
    entry = db.open_session(device, config.SESSION_WINDOW)      # join an existing arrival?
    eid = entry["id"] if entry else db.create_entry(device)     # ...or start a new one
    entry = db.get_entry(eid)
    fname = f"{eid}_{uuid.uuid4().hex[:8]}.jpg"                 # unique file name
    (config.CAPTURE_DIR / fname).write_bytes(raw_jpeg)          # save original photo for the guard
    upd = {"images": ",".join(filter(None, [entry["images"], fname]))}   # append to image list

    # --- face (only if we don't have one yet) ---
    if not entry["face_seen"]:
        emb = face_engine.embed(img)                            # fingerprint of nearest face
        if emb is not None:
            pid, name, score = face_engine.match(emb, db.person_embeddings())
            upd.update(face_seen=1, face_person_id=pid, face_name=name or "Unknown", face_score=round(score, 3))
    # --- plate (only if we don't have one yet) ---
    if not entry["plate_text"]:
        text = plate_engine.read(img)
        if text:
            upd["plate_text"] = text

    merged = {**entry, **upd}                                   # entry as it will look after the update
    state, reason, owner = evaluate(merged["face_seen"], merged["face_person_id"], merged["plate_text"])
    upd.update(match_state=state, reason=reason, plate_owner=owner)
    db.update_entry(eid, **upd)                                 # save
    if config.AUTO_OPEN_ON_MATCH and state == "MATCHED":        # optional hands-free mode
        db.decide(eid, "APPROVED", "auto")
    return {"entry_id": eid, "match_state": state, "reason": reason}

@app.post("/api/device/capture")
async def device_capture(request: Request, device: str = "gate1", x_device_key: str = Header(default="")):
    """ESP32-CAM POSTs a raw JPEG here."""
    if not secrets.compare_digest(x_device_key, config.DEVICE_KEY):
        raise HTTPException(401, "bad device key")
    raw = await request.body()                                  # the JPEG bytes
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)   # bytes -> image
    if img is None:
        raise HTTPException(400, "not a valid JPEG")
    return await run_in_threadpool(process_frame, device, img, raw)      # AI runs in a worker thread

@app.get("/api/device/poll")
def device_poll(device: str = "gate1", x_device_key: str = Header(default="")):
    """ESP32-CAM asks 'did the guard decide?'. Answer: open / deny / none."""
    if not secrets.compare_digest(x_device_key, config.DEVICE_KEY):
        raise HTTPException(401, "bad device key")
    cmd, eid = db.next_command(device)
    return {"command": cmd, "entry_id": eid}

# ---------------- guard API ----------------
@app.get("/api/entries")
def entries(pending: bool = False, limit: int = 100, _: str = Depends(guard_auth)):
    """List entries (guard sees pending + recent, admin sees full log)."""
    return db.list_entries(pending_only=pending, limit=min(limit, 500))

@app.post("/api/entries/{eid}/decision")
def decision(eid: int, approve: bool, who: str = Depends(guard_auth)):
    """Guard presses Allow (approve=true) or Deny (approve=false)."""
    if not db.get_entry(eid):
        raise HTTPException(404, "entry not found")
    db.decide(eid, "APPROVED" if approve else "DENIED", who)
    return {"ok": True}

# ---------------- admin API ----------------
@app.get("/api/stats")
def get_stats(_: str = Depends(admin_auth)):
    """Counters for the admin header."""
    return db.stats()

@app.get("/api/persons")
def persons(_: str = Depends(admin_auth)):
    """All persons."""
    return db.list_persons()

@app.post("/api/persons")
async def add_person(name: str = Form(...), plates: str = Form(""), description: str = Form(""),
                     face: UploadFile = File(...), _: str = Depends(admin_auth)):
    """Enrol a person: name + ONE face photo + comma separated plates."""
    img = cv2.imdecode(np.frombuffer(await face.read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "face file is not an image")
    emb = await run_in_threadpool(face_engine.embed, img)       # one-shot: a single photo is enough
    if emb is None:
        raise HTTPException(400, "No face found in the photo - use a clear, front-facing picture")
    fname = f"{uuid.uuid4().hex}.jpg"
    cv2.imwrite(str(config.FACE_DIR / fname), img)              # keep the photo
    pid = db.add_person(name.strip(), fname, emb)
    for p in plates.split(","):                                 # each plate -> one vehicle row
        if normalize(p):
            db.add_vehicle(pid, normalize(p), description)
    return {"id": pid}

@app.delete("/api/persons/{pid}")
def remove_person(pid: int, _: str = Depends(admin_auth)):
    """Delete person, their vehicles and face image."""
    p = db.get_person(pid)
    if not p:
        raise HTTPException(404)
    (config.FACE_DIR / p["face_image"]).unlink(missing_ok=True)  # delete the photo file
    db.delete_person(pid)
    return {"ok": True}

@app.get("/api/vehicles")
def vehicles(_: str = Depends(admin_auth)):
    """All vehicles."""
    return db.list_vehicles()

@app.post("/api/persons/{pid}/vehicles")
def add_vehicle(pid: int, plate: str = Form(...), description: str = Form(""), _: str = Depends(admin_auth)):
    """Add another vehicle to an existing person."""
    if not db.get_person(pid) or not normalize(plate):
        raise HTTPException(400, "bad person or plate")
    return {"id": db.add_vehicle(pid, normalize(plate), description)}

@app.delete("/api/vehicles/{vid}")
def remove_vehicle(vid: int, _: str = Depends(admin_auth)):
    """Delete one vehicle."""
    db.delete_vehicle(vid)
    return {"ok": True}
