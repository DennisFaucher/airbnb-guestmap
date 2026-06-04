import imaplib
import email
import email.header
import re
import sqlite3
import time
import os
from email import policy
from email.parser import BytesParser
from contextlib import contextmanager

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

GMAIL_USER = os.environ["GMAIL_USER"]
GMAIL_APP_PASSWORD = os.environ["GMAIL_APP_PASSWORD"]
DB_PATH = "/data/guests.db"

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                location_text TEXT NOT NULL,
                lat REAL NOT NULL,
                lng REAL NOT NULL,
                guest_name TEXT,
                email_subject TEXT,
                added_at TEXT DEFAULT (datetime('now'))
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS processed_emails (
                message_id TEXT PRIMARY KEY
            )
        """)


def decode_header_value(value: str) -> str:
    parts = email.header.decode_header(value)
    decoded = []
    for part, charset in parts:
        if isinstance(part, bytes):
            decoded.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(part)
    return "".join(decoded)


def extract_location_from_text(text: str) -> str | None:
    """
    In Airbnb booking emails the guest's location appears on the line
    immediately after the 'Identity verified · N review' line.
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "identity verified" in line.lower():
            for j in range(i + 1, min(i + 6, len(lines))):
                candidate = lines[j].strip()
                if candidate:
                    # Filter out lines that are clearly not locations
                    if not candidate.startswith("http") and len(candidate) < 80:
                        return candidate
    return None


def extract_guest_name_from_text(text: str) -> str | None:
    # "NEW BOOKING CONFIRMED! PAUL ARRIVES JUN 26." or
    # subject line "Reservation confirmed - Paul Coughlin arrives Jun 26"
    m = re.search(r"NEW BOOKING CONFIRMED!\s+(.+?)\s+ARRIVES", text, re.IGNORECASE)
    if m:
        return m.group(1).strip().title()
    return None


def geocode(location: str) -> tuple[float, float] | None:
    """Use Nominatim to geocode a location string."""
    headers = {"User-Agent": "AirbnbGuestMap/1.0 (dennis@faucher.net)"}
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": location, "format": "json", "limit": 1},
            headers=headers,
            timeout=10,
        )
        results = resp.json()
        if results:
            return float(results[0]["lat"]), float(results[0]["lon"])
    except Exception:
        pass
    return None


# Plain ASCII substrings to match against folder names returned by IMAP LIST
FOLDER_SUBSTRINGS = ["INBOX", "Archive (Faucher)"]


def resolve_folders(imap: imaplib.IMAP4_SSL) -> list[str]:
    """Return IMAP folder names that contain any of our target substrings."""
    _, lines = imap.list()
    found = []
    for line in lines:
        if isinstance(line, bytes):
            line = line.decode("ascii", errors="replace")
        # LIST response: (\HasNoChildren) "/" "folder name"  or  (\HasNoChildren) "/" folder
        # The folder name is after the last delimiter token
        parts = line.split('"')
        # quoted form: last quoted segment is the name
        if len(parts) >= 3:
            name = parts[-2]
        else:
            name = line.rsplit(None, 1)[-1].strip('"')
        for sub in FOLDER_SUBSTRINGS:
            if sub in name:
                found.append(f'"{name}"')
                break
    return found


def fetch_and_process_emails() -> dict:
    added = 0
    skipped = 0
    errors = []

    with imaplib.IMAP4_SSL("imap.gmail.com") as imap:
        imap.login(GMAIL_USER, GMAIL_APP_PASSWORD)

        with get_db() as conn:
            processed = {row["message_id"] for row in conn.execute("SELECT message_id FROM processed_emails")}

        folders = resolve_folders(imap)

        all_message_ids: list[tuple] = []  # (folder, num)
        for folder in folders:
            result, _ = imap.select(folder, readonly=True)
            if result != "OK":
                errors.append(f"Could not open folder: {folder}")
                continue
            _, data = imap.search(None, 'FROM "automated@airbnb.com" SUBJECT "confirmed"')
            for num in data[0].split():
                all_message_ids.append((folder, num))

        for folder, num in all_message_ids:
            imap.select(folder, readonly=True)
            _, msg_data = imap.fetch(num, "(RFC822)")
            raw = msg_data[0][1]
            msg = BytesParser(policy=policy.default).parsebytes(raw)

            msg_id = msg.get("Message-ID", "").strip()
            if not msg_id or msg_id in processed:
                skipped += 1
                continue

            subject = decode_header_value(msg.get("Subject", ""))

            # Get plain text body
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        body = part.get_content()
                        break
            else:
                body = msg.get_content()

            location = extract_location_from_text(body)
            if not location:
                skipped += 1
                with get_db() as conn:
                    conn.execute("INSERT OR IGNORE INTO processed_emails VALUES (?)", (msg_id,))
                continue

            guest_name = extract_guest_name_from_text(body)

            coords = geocode(location)
            if not coords:
                errors.append(f"Could not geocode: {location!r}")
                with get_db() as conn:
                    conn.execute("INSERT OR IGNORE INTO processed_emails VALUES (?)", (msg_id,))
                continue

            lat, lng = coords
            with get_db() as conn:
                conn.execute(
                    "INSERT INTO guests (location_text, lat, lng, guest_name, email_subject) VALUES (?,?,?,?,?)",
                    (location, lat, lng, guest_name, subject),
                )
                conn.execute("INSERT OR IGNORE INTO processed_emails VALUES (?)", (msg_id,))

            added += 1
            time.sleep(1)  # be polite to Nominatim

    return {"added": added, "skipped": skipped, "errors": errors}


class GuestAdd(BaseModel):
    location: str
    guest_name: str = ""


@app.on_event("startup")
def startup():
    os.makedirs("/data", exist_ok=True)
    init_db()


@app.get("/guests")
def list_guests():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT id, location_text, lat, lng, guest_name, email_subject, added_at FROM guests ORDER BY added_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/sync")
def sync_emails():
    try:
        result = fetch_and_process_emails()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/guests")
def add_guest(body: GuestAdd):
    coords = geocode(body.location)
    if not coords:
        raise HTTPException(status_code=422, detail=f"Could not geocode: {body.location!r}")
    lat, lng = coords
    with get_db() as conn:
        conn.execute(
            "INSERT INTO guests (location_text, lat, lng, guest_name) VALUES (?,?,?,?)",
            (body.location, lat, lng, body.guest_name or None),
        )
    return {"ok": True, "lat": lat, "lng": lng}


@app.delete("/guests/{guest_id}")
def delete_guest(guest_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM guests WHERE id=?", (guest_id,))
    return {"ok": True}
