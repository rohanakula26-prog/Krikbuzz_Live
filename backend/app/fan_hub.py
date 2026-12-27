from fastapi import APIRouter, HTTPException, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel
from pathlib import Path
import sqlite3
import os
import time
import secrets
import hashlib
import hmac
import json
import urllib.request

router = APIRouter(prefix="/fan")

DB = Path(__file__).resolve().parent.parent / "fan_hub.sqlite3"


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row

    c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY,
            username TEXT UNIQUE,
            salt TEXT,
            password TEXT
        );

        CREATE TABLE IF NOT EXISTS sessions(
            token TEXT PRIMARY KEY,
            user_id INTEGER,
            admin INTEGER DEFAULT 0,
            expires REAL
        );

        CREATE TABLE IF NOT EXISTS visits(
            id TEXT PRIMARY KEY,
            user_id INTEGER,
            room TEXT,
            seconds REAL DEFAULT 0,
            last REAL,
            started REAL
        );

        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY,
            room TEXT,
            author TEXT,
            body TEXT,
            created REAL
        );
    """)

    return c


def digest(p, salt):
    return hashlib.pbkdf2_hmac(
        "sha256",
        p.encode(),
        bytes.fromhex(salt),
        200000
    ).hex()


def token(c, uid=None, admin=0):
    t = secrets.token_urlsafe(32)

    c.execute(
        "INSERT INTO sessions VALUES(?,?,?,?)",
        (t, uid, admin, time.time() + 86400)
    )

    return t


def identity(c, auth):
    t = (auth or "").removeprefix("Bearer ")

    return c.execute(
        """
        SELECT s.*, u.username
        FROM sessions s
        LEFT JOIN users u ON u.id = s.user_id
        WHERE s.token = ? AND s.expires > ?
        """,
        (t, time.time())
    ).fetchone()


class Credentials(BaseModel):
    username: str
    password: str


class AdminLogin(BaseModel):
    password: str


class Visit(BaseModel):
    id: str
    room: str = "General"


class Message(BaseModel):
    room: str
    body: str
    visitor: str = ""


class Ask(BaseModel):
    question: str
    context: str = ""


def room_name(s):
    s = s.strip()[:160]

    if not s:
        raise HTTPException(400, "Room required")

    return s


@router.post("/signup")
def signup(a: Credentials):
    name = a.username.strip()

    if (
        not 3 <= len(name) <= 32
        or not name.replace("_", "").isalnum()
        or not 8 <= len(a.password) <= 128
    ):
        raise HTTPException(
            400,
            "Use a valid username and a password of 8-128 characters"
        )

    salt = secrets.token_hex(16)

    with db() as c:
        try:
            uid = c.execute(
                """
                INSERT INTO users(username, salt, password)
                VALUES(?,?,?)
                """,
                (name, salt, digest(a.password, salt))
            ).lastrowid

        except sqlite3.IntegrityError:
            raise HTTPException(409, "Username already exists")

        return {
            "token": token(c, uid),
            "username": name
        }


@router.post("/login")
def login(a: Credentials):
    with db() as c:
        u = c.execute(
            "SELECT * FROM users WHERE username = ?",
            (a.username.strip(),)
        ).fetchone()

        if not u or not hmac.compare_digest(
            digest(a.password, u["salt"]),
            u["password"]
        ):
            raise HTTPException(401, "Invalid login")

        return {
            "token": token(c, u["id"]),
            "username": u["username"]
        }


@router.post("/admin-login")
def admin_login(a: AdminLogin):
    pw = os.getenv("FAN_ADMIN_PASSWORD", "")

    if not pw or not hmac.compare_digest(a.password, pw):
        raise HTTPException(401, "Invalid admin password")

    with db() as c:
        return {"token": token(c, admin=1)}


@router.post("/logout")
def logout(authorization: str = Header(default="")):
    with db() as c:
        c.execute(
            "DELETE FROM sessions WHERE token = ?",
            (authorization.removeprefix("Bearer "),)
        )

    return {"ok": True}


@router.post("/heartbeat")
def heartbeat(
    v: Visit,
    authorization: str = Header(default="")
):
    if not 16 <= len(v.id) <= 100:
        raise HTTPException(400, "Invalid visitor")

    room = room_name(v.room)
    now = time.time()

    with db() as c:
        u = identity(c, authorization)
        uid = u["user_id"] if u else None

        old = c.execute(
            "SELECT * FROM visits WHERE id = ?",
            (v.id,)
        ).fetchone()

        if old:
            delta = min(max(now - old["last"], 0), 20)

            c.execute(
                """
                UPDATE visits
                SET seconds = seconds + ?,
                    last = ?,
                    user_id = ?,
                    room = ?
                WHERE id = ?
                """,
                (delta, now, uid, room, v.id)
            )

        else:
            c.execute(
                "INSERT INTO visits VALUES(?,?,?,?,?,?)",
                (v.id, uid, room, 0, now, now)
            )

    return {"ok": True}


@router.get("/messages")
def messages(room: str):
    with db() as c:
        rows = c.execute(
            """
            SELECT * FROM messages
            WHERE room = ?
            ORDER BY id DESC
            LIMIT 60
            """,
            (room_name(room),)
        ).fetchall()

        return [dict(x) for x in reversed(rows)]


@router.post("/messages")
def post_message(
    m: Message,
    authorization: str = Header(default="")
):
    body = m.body.strip()

    if not body or len(body) > 500:
        raise HTTPException(400, "Comment must be 1-500 characters")

    with db() as c:
        u = identity(c, authorization)

        if not u or not u["username"]:
            raise HTTPException(401, "Login required")

        # Keep posting disabled until live-match
        # verification is connected to the cricket backend.
        raise HTTPException(
            503,
            "Live match comments are not enabled yet"
        )


@router.get("/admin")
def admin(authorization: str = Header(default="")):
    with db() as c:
        u = identity(c, authorization)

        if not u or not u["admin"]:
            raise HTTPException(403, "Admin login required")

        now = time.time()

        rows = c.execute(
            """
            SELECT v.*, u.username
            FROM visits v
            LEFT JOIN users u ON u.id = v.user_id
            ORDER BY last DESC
            """
        ).fetchall()

        data = [dict(r) for r in rows]

        for r in data:
            r["active"] = now - r["last"] < 25
            r["minutes"] = round(r["seconds"] / 60, 2)

        users = c.execute(
            "SELECT id, username FROM users ORDER BY id DESC"
        ).fetchall()

        return {
            "visits": len(data),
            "active": sum(r["active"] for r in data),
            "active_guests": sum(
                r["active"] and r["user_id"] is None
                for r in data
            ),
            "active_logged_in": sum(
                r["active"] and r["user_id"] is not None
                for r in data
            ),
            "registered_users": len(users),
            "users": [dict(r) for r in users],
            "visitors": data
        }


@router.post("/ask")
def ask(a: Ask):
    q = a.question.strip()[:500]
    context = a.context[:3000]

    if not q:
        raise HTTPException(400, "Enter a question")

    key = os.getenv("OPENAI_API_KEY", "")

    if key:
        try:
            payload = json.dumps({
                "model": os.getenv("FAN_AI_MODEL", "gpt-4o-mini"),
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a cricket assistant. "
                            "Use only supplied match context for live facts. "
                            "Say when data is missing."
                        )
                    },
                    {
                        "role": "user",
                        "content": (
                            "Match context: " + context
                            + "\nQuestion: " + q
                        )
                    }
                ],
                "max_tokens": 250
            }).encode()

            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=payload,
                headers={
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json"
                }
            )

            with urllib.request.urlopen(req, timeout=20) as res:
                out = json.load(res)

            return {
                "answer": out["choices"][0]["message"]["content"],
                "mode": "AI"
            }

        except Exception:
            pass

    return {
        "answer": "AI service unavailable or not configured.",
        "mode": "Fallback"
    }


@router.get("/widget.js")
def widget():
    return FileResponse(
        Path(__file__).with_name("fan_widget.js"),
        media_type="application/javascript"
    )