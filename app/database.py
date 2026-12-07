"""SQLite storage layer: persons, vehicles and entry log. Plain functions, no ORM, easy to read."""
import json                                                     # embeddings are stored as JSON text
import sqlite3                                                  # built-in database
from datetime import datetime                                   # timestamps
from . import config                                            # our settings

def now() -> str:
    """Return the current local time as 'YYYY-MM-DD HH:MM:SS'."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")         # sortable text format

def conn() -> sqlite3.Connection:
    """Open a new connection (one per call keeps threads safe)."""
    c = sqlite3.connect(config.DB_PATH, timeout=10)             # open/create the DB file
    c.row_factory = sqlite3.Row                                 # rows behave like dicts
    c.execute("PRAGMA foreign_keys = ON")                       # enable ON DELETE CASCADE
    return c                                                    # hand it back

def init_db() -> None:
    """Create all tables if they do not exist yet."""
    config.FACE_DIR.mkdir(parents=True, exist_ok=True)          # make image folders
    config.CAPTURE_DIR.mkdir(parents=True, exist_ok=True)       # make capture folder
    with conn() as c:                                           # auto-commit block
        c.executescript("""
        CREATE TABLE IF NOT EXISTS persons(                     -- authorised people
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,                                 -- full name
            face_image TEXT NOT NULL,                           -- file name of enrolled photo
            embedding TEXT NOT NULL,                            -- face fingerprint (JSON list of floats)
            created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS vehicles(                    -- authorised vehicles
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
            plate TEXT NOT NULL,                                -- normalised plate text
            description TEXT DEFAULT '');                       -- e.g. 'White Toyota'
        CREATE TABLE IF NOT EXISTS entries(                     -- every arrival at the gate
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            device TEXT NOT NULL,                               -- which ESP32-CAM
            images TEXT DEFAULT '',                             -- comma separated capture files
            face_seen INTEGER DEFAULT 0,                        -- 1 once a face was found
            face_person_id INTEGER,                             -- recognised person (NULL = unknown)
            face_name TEXT,                                     -- name snapshot ('Unknown' if no match)
            face_score REAL,                                    -- similarity score
            plate_text TEXT,                                    -- plate read by OCR (NULL = not seen)
            plate_owner TEXT,                                   -- owner(s) of that plate in DB
            match_state TEXT DEFAULT 'WAITING',                 -- WAITING / MATCHED / MISMATCH
            reason TEXT DEFAULT '',                             -- human readable explanation
            decision TEXT,                                      -- NULL / APPROVED / DENIED
            decided_by TEXT, decided_at TEXT,
            ack INTEGER DEFAULT 0);                             -- 1 once ESP32 has been told the decision
        """)

# ---------- persons ----------
def add_person(name, face_image, embedding) -> int:
    """Insert a person and return the new id."""
    with conn() as c:
        cur = c.execute("INSERT INTO persons(name,face_image,embedding,created_at) VALUES(?,?,?,?)",
                        (name, face_image, json.dumps([float(x) for x in embedding]), now()))
        return cur.lastrowid                                    # id of the new row

def list_persons():
    """All persons with their plates joined into one string."""
    with conn() as c:
        rows = c.execute("""SELECT p.id,p.name,p.face_image,p.created_at,
                 COALESCE(GROUP_CONCAT(v.plate,', '),'') AS plates
                 FROM persons p LEFT JOIN vehicles v ON v.person_id=p.id
                 GROUP BY p.id ORDER BY p.name""").fetchall()
        return [dict(r) for r in rows]                          # convert to plain dicts

def person_embeddings():
    """Return {person_id: (name, embedding list)} for face matching."""
    with conn() as c:
        return {r["id"]: (r["name"], json.loads(r["embedding"]))
                for r in c.execute("SELECT id,name,embedding FROM persons")}

def get_person(pid):
    """One person row or None."""
    with conn() as c:
        r = c.execute("SELECT * FROM persons WHERE id=?", (pid,)).fetchone()
        return dict(r) if r else None

def delete_person(pid) -> None:
    """Delete person (vehicles go with them via CASCADE). Past entries keep their text snapshot."""
    with conn() as c:
        c.execute("UPDATE entries SET face_person_id=NULL WHERE face_person_id=?", (pid,))  # keep audit rows
        c.execute("DELETE FROM persons WHERE id=?", (pid,))

# ---------- vehicles ----------
def add_vehicle(pid, plate, description="") -> int:
    """Attach a plate to a person."""
    with conn() as c:
        return c.execute("INSERT INTO vehicles(person_id,plate,description) VALUES(?,?,?)",
                         (pid, plate, description)).lastrowid

def list_vehicles():
    """All vehicles with owner name."""
    with conn() as c:
        return [dict(r) for r in c.execute("""SELECT v.id,v.plate,v.description,v.person_id,p.name AS owner
                 FROM vehicles v JOIN persons p ON p.id=v.person_id ORDER BY v.plate""")]

def delete_vehicle(vid) -> None:
    """Remove one vehicle."""
    with conn() as c:
        c.execute("DELETE FROM vehicles WHERE id=?", (vid,))

# ---------- entries ----------
def open_session(device, window):
    """Find the undecided entry of this device created within `window` seconds (to merge photos)."""
    with conn() as c:
        r = c.execute("""SELECT * FROM entries WHERE device=? AND decision IS NULL
                 AND strftime('%s','now','localtime') - strftime('%s',created_at) <= ?
                 ORDER BY id DESC LIMIT 1""", (device, window)).fetchone()
        return dict(r) if r else None

def create_entry(device) -> int:
    """Start a new entry row."""
    with conn() as c:
        return c.execute("INSERT INTO entries(created_at,device) VALUES(?,?)", (now(), device)).lastrowid

def update_entry(eid, **fields) -> None:
    """Update any columns of an entry, e.g. update_entry(5, plate_text='DHA1234')."""
    keys = ", ".join(f"{k}=?" for k in fields)                  # 'a=?, b=?'
    with conn() as c:
        c.execute(f"UPDATE entries SET {keys} WHERE id=?", (*fields.values(), eid))

def get_entry(eid):
    """One entry or None."""
    with conn() as c:
        r = c.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
        return dict(r) if r else None

def list_entries(pending_only=False, limit=100):
    """Newest first; pending_only returns only entries waiting for the guard."""
    where = "WHERE decision IS NULL" if pending_only else ""
    with conn() as c:
        return [dict(r) for r in c.execute(f"SELECT * FROM entries {where} ORDER BY id DESC LIMIT ?", (limit,))]

def decide(eid, decision, who) -> None:
    """Record the guard's decision (APPROVED / DENIED)."""
    with conn() as c:
        c.execute("UPDATE entries SET decision=?,decided_by=?,decided_at=?,ack=0 WHERE id=?",
                  (decision, who, now(), eid))

def next_command(device):
    """Return (command, entry_id) for the ESP32: 'open', 'deny' or 'none'. Each decision is delivered once."""
    with conn() as c:
        r = c.execute("""SELECT id,decision FROM entries WHERE device=? AND decision IS NOT NULL AND ack=0
                 ORDER BY id DESC LIMIT 1""", (device,)).fetchone()
        if not r:
            return "none", None                                 # nothing new
        c.execute("UPDATE entries SET ack=1 WHERE id=?", (r["id"],))   # mark delivered
        return ("open" if r["decision"] == "APPROVED" else "deny"), r["id"]

def stats():
    """Numbers for the admin dashboard header."""
    with conn() as c:
        one = lambda q: c.execute(q).fetchone()[0]              # tiny helper: first column of first row
        return {"persons": one("SELECT COUNT(*) FROM persons"),
                "vehicles": one("SELECT COUNT(*) FROM vehicles"),
                "entries_today": one("SELECT COUNT(*) FROM entries WHERE date(created_at)=date('now','localtime')"),
                "approved_today": one("SELECT COUNT(*) FROM entries WHERE decision='APPROVED' AND date(created_at)=date('now','localtime')"),
                "denied_today": one("SELECT COUNT(*) FROM entries WHERE decision='DENIED' AND date(created_at)=date('now','localtime')")}
