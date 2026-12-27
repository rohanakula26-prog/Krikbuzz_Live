from dotenv import load_dotenv

load_dotenv()

from fastapi import (
    FastAPI,
    HTTPException,
    Depends,
    Header,
    Query,
    WebSocket,
    WebSocketDisconnect
)

from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel, Field
from typing import Optional, Literal
from datetime import datetime, timezone

import os
import sqlite3
import hashlib
import hmac
import base64
import json
import time
import re
import asyncio

from app.providers.cricket_provider import CricketProvider


# =========================================
# CONFIGURATION
# =========================================

DB = os.getenv(
    "DATABASE_PATH",
    "./krikbuzz.db"
)

SECRET = os.getenv(
    "JWT_SECRET",
    "replace-this-secret-before-deployment"
)

CACHE_SECONDS = 1800
STALE_SECONDS = 30 * 86400
DETAIL_CACHE_SECONDS = 1800

app = FastAPI(
    title="KRIKBUZZ LIVE API",
    version="8.0.0",
    description="Live cricket match centre with fan predictions and AI assistance."
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

cricket_provider = CricketProvider()

category_locks = {}
detail_locks = {}
match_locks = {}
senders = {}


# =========================================
# DATABASE
# =========================================

def db():

    connection = sqlite3.connect(
        DB,
        timeout=20
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA journal_mode=WAL"
    )

    return connection


def init():
    connection = db()
    connection.execute("""CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'fan', created TEXT NOT NULL
    )""")
    columns = {row[1] for row in connection.execute("PRAGMA table_info(users)").fetchall()}
    if "email" not in columns: connection.execute("ALTER TABLE users ADD COLUMN email TEXT")
    if "name" not in columns: connection.execute("ALTER TABLE users ADD COLUMN name TEXT")

    # Create admin account from Render environment variables
    admin_username = os.getenv("ADMIN_USERNAME", "").strip()
    admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    admin_password = os.getenv("ADMIN_PASSWORD", "")

    if any([admin_username, admin_email, admin_password]):
        if not all([admin_username, admin_email, admin_password]):
            raise RuntimeError("Set all three ADMIN environment variables.")

        if not re.fullmatch(r"[A-Za-z0-9_]{3,32}", admin_username):
            raise RuntimeError("Invalid ADMIN_USERNAME.")

        if len(admin_password) < 12:
            raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters.")

        salt = os.urandom(16).hex()
        hashed = hashlib.pbkdf2_hmac(
            "sha256",
            admin_password.encode(),
            bytes.fromhex(salt),
            200000
        ).hex()
        admin_hash = salt + "$" + hashed

        matches = connection.execute(
            "SELECT id FROM users WHERE username=? OR lower(email)=?",
            (admin_username, admin_email)
        ).fetchall()

        if len(matches) > 1:
            raise RuntimeError("Admin username and email match different accounts.")

        if matches:
            connection.execute(
                """UPDATE users SET username=?, password=?, role='admin',
                   email=?, name=? WHERE id=?""",
                (admin_username, admin_hash, admin_email,
                 admin_username, matches[0]["id"])
            )
        else:
            connection.execute(
                """INSERT INTO users
                   (username, password, role, created, email, name)
                   VALUES (?, ?, 'admin', ?, ?, ?)""",
                (admin_username, admin_hash,
                 datetime.now(timezone.utc).isoformat(),
                 admin_email, admin_username)
            )

    configured_admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
    if configured_admin_email:
        connection.execute("UPDATE users SET email=? WHERE role='admin' AND (email IS NULL OR email='') AND id=(SELECT MIN(id) FROM users WHERE role='admin')", (configured_admin_email,))
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(email) WHERE email IS NOT NULL AND email != ''")
    connection.execute("""CREATE TABLE IF NOT EXISTS cricket_cache(cache_key TEXT PRIMARY KEY,payload TEXT NOT NULL,saved_at REAL NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS api_cooldown(id INTEGER PRIMARY KEY,blocked_until REAL NOT NULL,reason TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS demo_balls(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT NOT NULL DEFAULT 'demo', innings INTEGER NOT NULL,
        over_no INTEGER NOT NULL, ball_no INTEGER NOT NULL, batter TEXT NOT NULL, bowler TEXT NOT NULL,
        runs INTEGER NOT NULL, extras INTEGER NOT NULL DEFAULT 0, extra_type TEXT, wicket INTEGER NOT NULL DEFAULT 0,
        commentary TEXT NOT NULL, created TEXT NOT NULL
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS predictions(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, username TEXT NOT NULL,
        match_id TEXT NOT NULL, innings INTEGER NOT NULL, over_no INTEGER NOT NULL, bucket TEXT NOT NULL,
        points INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL,
        UNIQUE(user_id,match_id,innings,over_no)
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS match_chat(
        id INTEGER PRIMARY KEY AUTOINCREMENT, match_id TEXT NOT NULL, user_id INTEGER NOT NULL,
        username TEXT NOT NULL, message TEXT NOT NULL, created TEXT NOT NULL
    )""")
    connection.commit(); connection.close()


init()


def stamp():

    return datetime.now(
        timezone.utc
    ).isoformat()


# =========================================
# PERSISTENT CACHE
# =========================================

def read_cache(key, max_age=CACHE_SECONDS):

    connection = db()

    try:

        row = connection.execute(
            """
            SELECT payload, saved_at
            FROM cricket_cache
            WHERE cache_key=?
            """,
            (key,)
        ).fetchone()

        if not row:
            return None

        age = max(
            0,
            time.time() - row["saved_at"]
        )

        if age > max_age:
            return None

        payload = json.loads(
            row["payload"]
        )

        if not isinstance(payload, dict):
            return None

        return {
            "data": payload,
            "age": int(age),
            "saved_at": row["saved_at"]
        }

    except (ValueError, TypeError):

        return None

    finally:

        connection.close()


def write_cache(key, data):

    connection = db()

    try:

        connection.execute(
            """
            INSERT OR REPLACE INTO cricket_cache
            (cache_key, payload, saved_at)
            VALUES (?, ?, ?)
            """,
            (
                key,
                json.dumps(data),
                time.time()
            )
        )

        connection.commit()

    finally:

        connection.close()


def cached_response(entry, stale=False):

    result = dict(entry["data"])

    result["cached"] = True
    result["stale"] = stale

    result["cache_age_seconds"] = entry["age"]

    result["cache_saved_at"] = datetime.fromtimestamp(
        entry["saved_at"],
        timezone.utc
    ).isoformat()

    if stale:

        result["notice"] = (
            "Showing previously saved match data. "
            "Live updates are temporarily unavailable."
        )

    return result


# =========================================
# TEAM NAME NORMALIZATION
# =========================================

def clean_team_name(value):

    if not isinstance(value, str):
        return ""

    value = value.strip()

    value = re.sub(
        r"\s+innings?\s*\d*\s*$",
        "",
        value,
        flags=re.IGNORECASE
    )

    value = value.strip(" ,:-")

    return value


def team_key(value):

    value = clean_team_name(value)

    return re.sub(
        r"[^a-z0-9]",
        "",
        value.lower()
    )


def get_match_teams(match):

    teams = match.get("teams", [])

    if not isinstance(teams, list):
        return []

    result = []

    for team in teams:

        if isinstance(team, str):

            name = clean_team_name(team)

        elif isinstance(team, dict):

            name = clean_team_name(
                team.get("name", "")
            )

        else:
            continue

        if name and team_key(name) not in [
            team_key(x) for x in result
        ]:

            result.append(name)

    return result


# =========================================
# INNINGS TEAM CORRECTION
# =========================================

def normalize_innings_names(payload):

    if not isinstance(payload, dict):
        return payload

    result = dict(payload)

    data = result.get("data")

    if not isinstance(data, dict):
        return result

    data = dict(data)

    teams = get_match_teams(data)

    if len(teams) != 2:
        return result

    scorecard = data.get("scorecard")

    if not isinstance(scorecard, list):
        return result

    if not scorecard:
        return result

    team_lookup = {
        team_key(team): team
        for team in teams
    }

    score = data.get("score", [])

    if not isinstance(score, list):
        score = []

    score_names = []

    for item in score:

        if not isinstance(item, dict):
            continue

        inning = item.get("inning", "")

        key = team_key(inning)

        if key in team_lookup:

            score_names.append(
                team_lookup[key]
            )

    fixed_scorecard = []

    used_teams = set()

    for index, inning in enumerate(scorecard):

        if not isinstance(inning, dict):

            fixed_scorecard.append(inning)

            continue

        inning = dict(inning)

        original = inning.get("inning", "")

        cleaned = clean_team_name(original)

        key = team_key(cleaned)

        resolved = None

        # Use explicit team name when valid.

        if key in team_lookup:

            candidate = team_lookup[key]

            if team_key(candidate) not in used_teams:

                resolved = candidate

        # Check matching score information.

        if resolved is None and index < len(score):

            score_item = score[index]

            if isinstance(score_item, dict):

                score_team = team_lookup.get(
                    team_key(
                        score_item.get("inning", "")
                    )
                )

                if (
                    score_team
                    and team_key(score_team)
                    not in used_teams
                ):

                    resolved = score_team

        # If exactly two innings exist and one
        # team is already identified, the other
        # innings belongs to the remaining team.

        if (
            resolved is None
            and len(scorecard) == 2
            and len(used_teams) == 1
        ):

            remaining = [
                team
                for team in teams
                if team_key(team) not in used_teams
            ]

            if len(remaining) == 1:

                resolved = remaining[0]

        if resolved:

            inning["inning"] = (
                f"{resolved} Inning {index + 1}"
            )

            inning["teamName"] = resolved

            used_teams.add(
                team_key(resolved)
            )

        fixed_scorecard.append(inning)

    data["scorecard"] = fixed_scorecard

    result["data"] = data

    return result


# =========================================
# PROVIDER ERROR HANDLING
# =========================================

def provider_failed(result):

    if not isinstance(result, dict):
        return True

    if result.get("error"):
        return True

    if result.get("configured") is False:
        return True

    return False


def get_cooldown():

    try:

        remaining, reason = (
            cricket_provider.get_block()
        )

    except Exception:

        return None

    if remaining <= 0:
        return None

    return {
        "configured": cricket_provider.configured,
        "error": reason,
        "retry_after_seconds": remaining,
        "data": []
    }


# =========================================
# SAFE CACHED PROVIDER CALL
# =========================================

async def safe_provider_call(
    cache_key,
    fetch_function,
    ttl=CACHE_SECONDS
):

    cached = read_cache(
        cache_key,
        ttl
    )

    if cached:

        return cached_response(cached)

    if cache_key not in detail_locks:

        detail_locks[cache_key] = asyncio.Lock()

    async with detail_locks[cache_key]:

        cached = read_cache(
            cache_key,
            ttl
        )

        if cached:

            return cached_response(cached)

        blocked = get_cooldown()

        if blocked:

            stale = read_cache(
                cache_key,
                STALE_SECONDS
            )

            if stale:

                response = cached_response(
                    stale,
                    stale=True
                )

                response["provider_error"] = (
                    blocked.get("error")
                )

                response["retry_after_seconds"] = (
                    blocked.get("retry_after_seconds", 0)
                )

                return response

            return blocked

        try:

            result = await fetch_function()

        except Exception:

            result = {
                "configured": cricket_provider.configured,
                "error": "Cricket provider request failed",
                "data": []
            }

        if provider_failed(result):

            stale = read_cache(
                cache_key,
                STALE_SECONDS
            )

            if stale:

                response = cached_response(
                    stale,
                    stale=True
                )

                response["provider_error"] = (
                    result.get("error")
                    if isinstance(result, dict)
                    else "Provider request failed"
                )

                return response

            if not isinstance(result, dict):

                return {
                    "configured": cricket_provider.configured,
                    "error": "Invalid provider response",
                    "data": []
                }

            return result

        # Avoid saving incomplete match details.

        if cache_key.startswith('["match-detail"'):

            if result.get("partial"):
                return result

            detail_data = result.get("data")

            if not isinstance(detail_data, dict):

                return result

            result = normalize_innings_names(
                result
            )

        # Do not replace valid stored data
        # with an empty provider response.

        if result.get("data") in (None, [], {}):

            stale = read_cache(
                cache_key,
                STALE_SECONDS
            )

            if stale:

                return cached_response(
                    stale,
                    stale=True
                )

            return result

        write_cache(
            cache_key,
            result
        )

        response = dict(result)

        response["cached"] = False
        response["stale"] = False

        return response


# =========================================
# PASSWORD SECURITY
# =========================================

def phash(password, salt=None):

    salt = salt or os.urandom(16).hex()

    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        bytes.fromhex(salt),
        200000
    ).hex()

    return salt + "$" + hashed


def verify(password, stored):

    try:

        salt, hashed = stored.split("$", 1)

        check = phash(
            password,
            salt
        ).split("$", 1)[1]

        return hmac.compare_digest(
            check,
            hashed
        )

    except Exception:

        return False


# =========================================
# LOGIN TOKEN FUNCTIONS
# =========================================

def token(uid, username, role):

    data = {
        "sub": uid,
        "username": username,
        "role": role,
        "exp": int(time.time()) + 86400
    }

    raw = base64.urlsafe_b64encode(
        json.dumps(data).encode()
    ).decode().rstrip("=")

    signature = base64.urlsafe_b64encode(
        hmac.new(
            SECRET.encode(),
            raw.encode(),
            hashlib.sha256
        ).digest()
    ).decode().rstrip("=")

    return raw + "." + signature


def decode(value):

    try:

        raw, signature = value.split(".")

        expected = base64.urlsafe_b64encode(
            hmac.new(
                SECRET.encode(),
                raw.encode(),
                hashlib.sha256
            ).digest()
        ).decode().rstrip("=")

        if not hmac.compare_digest(
            signature,
            expected
        ):

            return None

        data = json.loads(
            base64.urlsafe_b64decode(
                raw + "=" * (-len(raw) % 4)
            )
        )

        if data["exp"] > time.time():

            return data

        return None

    except Exception:

        return None


def user(
    authorization: str | None = Header(default=None)
):

    if (
        not authorization
        or not authorization.startswith("Bearer ")
    ):

        raise HTTPException(
            401,
            "Login required"
        )

    data = decode(
        authorization[7:]
    )

    if not data:

        raise HTTPException(
            401,
            "Invalid or expired token"
        )

    return data


def admin_user(
    current_user=Depends(user)
):

    if current_user.get("role") != "admin":

        raise HTTPException(
            403,
            "Admin access required"
        )

    return current_user


# =========================================
# AUTHENTICATION
# =========================================

class Credentials(BaseModel):
    username: Optional[str] = None
    email: Optional[str] = None
    name: Optional[str] = None
    password: str = Field(min_length=8, max_length=128)

@app.post("/api/auth/signup")
def signup(data: Credentials):
    email = (data.email or "").strip().lower()
    name = (data.name or data.username or (email.split("@")[0] if email else "")).strip()
    username = (data.username or re.sub(r"[^A-Za-z0-9_]", "", name)[:32]).strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{3,32}", username):
        raise HTTPException(422, "Name must produce a username with 3-32 letters, numbers or underscores.")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Enter a valid email address.")
    if not email and not data.username:
        raise HTTPException(422, "Email is required.")
    connection = db()
    try:
        cur = connection.execute("INSERT INTO users(username,password,role,created,email,name) VALUES(?,?,?,?,?,?)",
            (username, phash(data.password), "fan", stamp(), email or None, name))
        connection.commit(); uid = cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Email or username already exists.")
    finally: connection.close()
    return {"token": token(uid, username, "fan"), "user": {"id":uid,"username":username,"name":name,"email":email,"role":"fan"}}

@app.post("/api/auth/login")
def login(data: Credentials):
    identifier = (data.email or data.username or "").strip()
    if not identifier: raise HTTPException(422, "Email is required.")
    connection = db()
    result = connection.execute("SELECT * FROM users WHERE lower(email)=lower(?) OR username=?", (identifier,identifier)).fetchone()
    connection.close()
    if not result or not verify(data.password, result["password"]):
        raise HTTPException(401, "Incorrect email or password")
    return {"token":token(result["id"],result["username"],result["role"]),"user":{"id":result["id"],"username":result["username"],"name":result["name"] if "name" in result.keys() else result["username"],"email":result["email"],"role":result["role"]}}

@app.get("/api/me")
def me(current_user=Depends(user)):
    connection=db(); row=connection.execute("SELECT id,username,email,name,role FROM users WHERE id=?",(current_user["sub"],)).fetchone(); connection.close()
    if not row: raise HTTPException(401,"Account not found")
    return dict(row)


# =========================================
# HEALTH CHECK
# =========================================

@app.get("/api/health")
def health():
    return {"status": "ok"}


# =========================================
# MATCH STATUS CLASSIFICATION
# =========================================

def classify_match(match):

    status = str(
        match.get("status") or ""
    ).lower()

    ended = match.get("matchEnded")
    started = match.get("matchStarted")

    if ended is True or any(
        w in status
        for w in (
            "won by",
            "draw",
            "tied",
            "no result",
            "abandoned",
            "cancelled",
            "canceled",
            "completed",
            "forfeit",
            "walkover",
            "washed out",
            "innings and"
        )
    ):

        return "completed"

    if any(
        w in status
        for w in (
            "not started",
            "scheduled",
            "upcoming",
            "match starts",
            "starts at"
        )
    ):

        return "upcoming"

    date = (
        match.get("dateTimeGMT")
        or match.get("date")
    )

    try:

        dt = datetime.fromisoformat(
            str(date).replace("Z", "+00:00")
        )

        if dt.tzinfo is None:

            dt = dt.replace(
                tzinfo=timezone.utc
            )

        age = (
            datetime.now(timezone.utc) - dt
        ).total_seconds()

        if age < 0:

            return "upcoming"

        if age > 7 * 86400:

            return "unclassified"

    except (ValueError, TypeError):

        age = None

    if (
        started is True
        and ended is False
        and age is not None
    ):

        return "live"

    if (
        started is False
        and age is not None
        and age < 86400
    ):

        return "upcoming"

    return "unclassified"


def categorize_list(matches):

    categories = {
        "live": [],
        "upcoming": [],
        "completed": [],
        "unclassified": []
    }

    seen = set()

    for match in matches:

        if not isinstance(match, dict):
            continue

        match_id = match.get("id")

        if match_id and match_id in seen:
            continue

        if match_id:

            seen.add(match_id)

        status = classify_match(match)

        categories[status].append(match)

    return categories


# =========================================
# SERIES CATEGORY CLASSIFICATION
# =========================================

CATEGORY_NAMES = {
    "international_men": "International Men's",
    "international_women": "International Women's",
    "ipl": "IPL Men",
    "wpl": "IPL Women (WPL)",
    "domestic_men": "Domestic Men's",
    "domestic_women": "Domestic Women's",
    "youth_a": "Youth & A-Team"
}

DOMESTIC_MEN_WORDS = (
    "ranji trophy",
    "vijay hazare",
    "syed mushtaq ali",
    "duleep trophy",
    "irani cup",
    "deodhar trophy",
    "bcci domestic",
    "county championship",
    "sheffield shield",
    "marsh one day cup",
    "big bash league",
    "super smash",
    "plunket shield",
    "csa provincial",
    "national cricket league"
)

DOMESTIC_WOMEN_WORDS = (
    "women's premier league",
    "wpl",
    "senior women's",
    "women's one day",
    "women's t20 trophy",
    "women's t20 league",
    "women's super league"
)


def classify_series(series):

    name = str(
        series.get("name", "")
    ).strip().lower()

    if not name:
        return None

    if (
        re.search(r"\bu[\s-]?19\b", name)
        or "under-19" in name
        or "under 19" in name
        or re.search(
            r"\b[a-z ]+\s+a\s+(?:tour|series)\b",
            name
        )
        or re.search(
            r"\b[a-z ]+\s+a\s+women\b",
            name
        )
        or re.search(
            r"\b[a-z ]+ women\s+a\b",
            name
        )
    ):

        return "youth_a"

    if "women" in name and (
        "premier league" in name
        or re.search(r"\bwpl\b", name)
    ):

        return "wpl"

    if (
        "indian premier league" in name
        or re.search(r"\bipl\b", name)
    ):

        return "ipl"

    if "women" in name:

        if any(
            word in name
            for word in DOMESTIC_WOMEN_WORDS
        ):

            return "domestic_women"

        if (
            "tour of" in name
            or "world cup" in name
            or "asia cup" in name
            or "international" in name
        ):

            return "international_women"

        return None

    if any(
        word in name
        for word in DOMESTIC_MEN_WORDS
    ):

        return "domestic_men"

    if "softball" in name:

        return None

    if (
        "tour of" in name
        or "world cup" in name
        or "asia cup" in name
        or "champions trophy" in name
        or "world test championship" in name
        or "international" in name
    ):

        return "international_men"

    return None


# =========================================
# FORMAT VALIDATION
# =========================================

def normalize_format(format):

    if not format:
        return None

    value = format.strip().lower()

    if value == "t20i":

        value = "t20"

    if value not in (
        "test",
        "odi",
        "t20"
    ):

        raise HTTPException(
            400,
            "Format must be Test, ODI or T20."
        )

    return value


# =========================================
# GENERAL REAL MATCHES
# =========================================

@app.get("/api/real-matches/current")
async def real_current_matches():

    return await safe_provider_call(
        "currentMatches",
        lambda: cricket_provider.get_matches(
            "currentMatches"
        )
    )


@app.get("/api/real-matches/all")
async def real_all_matches():

    return await safe_provider_call(
        "allMatches",
        lambda: cricket_provider.get_matches(
            "matches"
        )
    )


@app.get("/api/real-matches/categories")
async def categorized_matches():

    result = await real_all_matches()

    if provider_failed(result):

        return {
            "configured": result.get(
                "configured",
                False
            ),
            "source": "Live Cricket Data",
            "error": result.get("error"),
            "live": [],
            "upcoming": [],
            "completed": [],
            "unclassified": []
        }

    matches = result.get("data", [])

    categories = categorize_list(matches)

    return {
        "configured": True,
        "source": "Live Cricket Data",
        "total_matches": len(matches),
        "cached": result.get("cached", False),
        "stale": result.get("stale", False),
        "notice": result.get("notice"),
        **categories
    }


# =========================================
# SEARCH SERIES
# =========================================

@app.get("/api/real-matches/series-search")
async def series_search(

    search: str = Query(
        default="India",
        min_length=1,
        max_length=80
    )

):

    search = search.strip()

    key = json.dumps([
        "series-search",
        search.lower()
    ])

    return await safe_provider_call(
        key,
        lambda: cricket_provider.search_series(
            search
        )
    )


# =========================================
# COUNTRY + FORMAT SERIES
# =========================================

@app.get("/api/real-matches/country-series")
async def country_series(

    country: str = Query(
        min_length=2,
        max_length=80
    ),

    format: str = Query(
        default="ODI"
    )

):

    format_name = normalize_format(format)

    key = json.dumps([
        "country-series",
        country.strip().lower(),
        format_name
    ])

    return await safe_provider_call(
        key,
        lambda: cricket_provider.get_country_series(
            country,
            format
        )
    )


# =========================================
# SERIES INFORMATION
# =========================================

@app.get("/api/real-matches/series-info")
async def series_info(

    series_id: str = Query(
        min_length=1,
        max_length=120
    )

):

    key = json.dumps([
        "series-info",
        series_id
    ])

    return await safe_provider_call(
        key,
        lambda: cricket_provider.get_series_info(
            series_id
        )
    )


# =========================================
# MATCHES FROM ONE SERIES
# =========================================

@app.get("/api/real-matches/series-matches")
async def series_matches(

    series_id: str = Query(
        min_length=1,
        max_length=120
    ),

    format: str | None = Query(
        default=None
    )

):

    format_name = normalize_format(format)

    key = json.dumps([
        "series-matches",
        series_id,
        format_name
    ])

    result = await safe_provider_call(
        key,
        lambda: cricket_provider.get_series_matches(
            series_id,
            format
        )
    )

    if provider_failed(result):

        return result

    matches = result.get("data", [])

    categories = categorize_list(matches)

    return {
        "configured": True,
        "source": "Live Cricket Data",
        "series": result.get("series", {}),
        "total_matches": len(matches),
        "cached": result.get("cached", False),
        "stale": result.get("stale", False),
        "notice": result.get("notice"),
        **categories
    }


# =========================================
# COUNTRY MATCHES
# =========================================

@app.get("/api/real-matches/country-matches")
async def country_matches(

    country: str = Query(
        min_length=2,
        max_length=80
    ),

    format: str = Query(
        default="ODI"
    ),

    max_series: int = Query(
        default=3,
        ge=1,
        le=10
    )

):

    format_name = normalize_format(format)

    cache_key = json.dumps([
        "country-matches",
        country.strip().lower(),
        format_name,
        max_series
    ])

    cached = read_cache(cache_key)

    if cached:

        return cached_response(cached)

    if cache_key not in category_locks:

        category_locks[cache_key] = asyncio.Lock()

    async with category_locks[cache_key]:

        cached = read_cache(cache_key)

        if cached:

            return cached_response(cached)

        series_result = await country_series(
            country,
            format
        )

        if provider_failed(series_result):

            stale = read_cache(
                cache_key,
                STALE_SECONDS
            )

            if stale:

                return cached_response(
                    stale,
                    stale=True
                )

            return series_result

        series_list = series_result.get(
            "data",
            []
        )

        selected_series = series_list[:max_series]

        all_matches = []
        errors = []
        checked = 0

        for series in selected_series:

            series_id = series.get("id")

            if not series_id:
                continue

            result = await safe_provider_call(

                json.dumps([
                    "series-matches",
                    series_id,
                    format_name
                ]),

                lambda sid=series_id:
                    cricket_provider.get_series_matches(
                        sid,
                        format
                    )
            )

            if provider_failed(result):

                errors.append({
                    "series": series.get("name"),
                    "error": result.get("error")
                })

                break

            checked += 1

            for match in result.get("data", []):

                all_matches.append({
                    **match,
                    "seriesName": series.get("name")
                })

        if errors:

            stale = read_cache(
                cache_key,
                STALE_SECONDS
            )

            if stale:

                response = cached_response(
                    stale,
                    stale=True
                )

                response["errors"] = errors

                return response

        categories = categorize_list(
            all_matches
        )

        response = {
            "configured": True,
            "source": "Live Cricket Data",
            "country": country,
            "format": format,
            "total_series_found": len(series_list),
            "series_checked": checked,
            "series_limit": max_series,
            "more_series_available": (
                len(series_list) > max_series
            ),
            "total_matches": sum(
                len(v)
                for v in categories.values()
            ),
            **categories,
            "errors": errors,
            "cached": False,
            "stale": series_result.get(
                "stale",
                False
            )
        }

        if (
            not errors
            and not series_result.get("stale")
            and all_matches
        ):

            write_cache(
                cache_key,
                response
            )

        return response


# =========================================
# CATEGORY SERIES SEARCH
# =========================================

@app.get("/api/real-matches/category-series")
async def category_series(

    category: str = Query(
        min_length=3,
        max_length=40
    ),

    search: str = Query(
        min_length=1,
        max_length=80
    ),

    format: str | None = Query(
        default=None
    )

):

    category = category.strip().lower()
    search = search.strip()

    format_name = normalize_format(format)

    if category not in CATEGORY_NAMES:

        raise HTTPException(
            400,
            "Invalid category."
        )

    result = await series_search(search)

    if provider_failed(result):

        return result

    selected = []

    for series in result.get("data", []):

        detected_category = classify_series(
            series
        )

        if detected_category != category:
            continue

        if format_name:

            try:

                if int(
                    series.get(format_name, 0) or 0
                ) <= 0:

                    continue

            except (TypeError, ValueError):

                continue

        selected.append({
            **series,
            "category": category,
            "category_name": CATEGORY_NAMES[category]
        })

    return {
        "configured": True,
        "source": "Live Cricket Data",
        "category": category,
        "category_name": CATEGORY_NAMES[category],
        "search": search,
        "format": format,
        "total_series_found": len(selected),
        "data": selected,
        "cached": result.get("cached", False),
        "stale": result.get("stale", False),
        "notice": "Results depend on provider coverage."
    }


# =========================================
# CATEGORY MATCHES
# =========================================

# backend/app/main.py
# Replace the existing category_matches function with this function.

@app.get("/api/real-matches/category-matches")
async def category_matches(
    category: str = Query(min_length=3, max_length=40),
    search: str = Query(min_length=1, max_length=80),
    format: str | None = Query(default=None),
    max_series: int = Query(default=3, ge=1, le=10)
):
    category = category.strip().lower()
    search = search.strip()
    format_name = normalize_format(format)

    if category not in CATEGORY_NAMES:
        raise HTTPException(400, "Invalid category.")

    cache_key = json.dumps([
        "category-v3",
        category,
        search.lower(),
        format_name,
        max_series
    ])

    cached = read_cache(cache_key)
    if cached:
        return cached_response(cached)

    if cache_key not in category_locks:
        category_locks[cache_key] = asyncio.Lock()

    async with category_locks[cache_key]:
        cached = read_cache(cache_key)
        if cached:
            return cached_response(cached)

        series_result = await category_series(
            category=category,
            search=search,
            format=format
        )

        if provider_failed(series_result):
            return series_result

        series_list = series_result.get("data") or []

        all_matches = []
        errors = []
        checked = 0
        seen = set()

        series_list.sort(
            key=lambda s: str(
                s.get("dateTimeGMT")
                or s.get("date")
                or s.get("startDate")
                or ""
            ),
            reverse=True
        )

        for series in series_list:
            if checked >= max_series:
                break

            series_id = series.get("id")
            if not series_id:
                continue

            result = await safe_provider_call(
                json.dumps([
                    "series-matches-v3",
                    series_id,
                    format_name
                ]),
                lambda sid=series_id:
                    cricket_provider.get_series_matches(
                        sid,
                        format
                    )
            )

            checked += 1

            if provider_failed(result):
                errors.append({
                    "series": series.get("name"),
                    "error": result.get("error")
                })
                continue

            matches = result.get("data") or []

            for match in matches:
                if not isinstance(match, dict):
                    continue

                match_id = match.get("id")

                if match_id and match_id in seen:
                    continue

                if match_id:
                    seen.add(match_id)

                all_matches.append({
                    **match,
                    "seriesName": series.get("name"),
                    "category": category,
                    "categoryName": CATEGORY_NAMES[category]
                })

        statuses = categorize_list(all_matches)

        response = {
            "configured": True,
            "source": "Live Cricket Data",
            "category": category,
            "category_name": CATEGORY_NAMES[category],
            "search": search,
            "format": format,
            "total_series_found": len(series_list),
            "series_checked": checked,
            "more_series_available": len(series_list) > checked,
            "total_matches": len(all_matches),
            **statuses,
            "errors": errors,
            "cached": False,
            "stale": series_result.get("stale", False)
        }

        if not errors and not response["stale"] and all_matches:
            write_cache(cache_key, response)

        return response

# =========================================
# COMPATIBILITY ENDPOINT
# =========================================

@app.get("/api/matches")
async def matches():
    result = await real_all_matches()

    real = result.get("data", []) if isinstance(result, dict) else []

    return [
        m for m in real
        if str(m.get("id")) != "demo" and not m.get("is_demo", False)
    ]
    
# =========================================
# ADMIN ACCESS CHECK
# =========================================

@app.get("/api/admin/check")
def admin_check(
    current_user=Depends(admin_user)
):

    return {
        "authorized": True,
        "username": current_user["username"],
        "role": current_user["role"]
    }


# =========================================
# MATCH DETAILS
# =========================================

@app.get("/api/real-matches/detail/{match_id}")
async def match_detail(match_id: str):

    if not re.fullmatch(
        r"[A-Za-z0-9_-]{1,120}",
        match_id
    ):

        raise HTTPException(
            400,
            "Invalid match ID"
        )

    if match_id.upper() == "MATCH_ID":

        raise HTTPException(
            400,
            "Use the actual match ID, not MATCH_ID."
        )

    cache_key = json.dumps([
        "match-detail",
        match_id
    ])

    result = await safe_provider_call(
        cache_key,
        lambda: cricket_provider.get_match_detail(
            match_id
        ),
        ttl=DETAIL_CACHE_SECONDS
    )

    # Correct stored innings labels too.

    if not provider_failed(result):

        result = normalize_innings_names(
            result
        )

    return result


# =========================================
# STORED MATCH DETAILS
# =========================================

@app.get("/api/stored-matches/{match_id}")
def stored_match_detail(match_id: str):

    cache_key = json.dumps([
        "match-detail",
        match_id
    ])

    cached = read_cache(
        cache_key,
        max_age=3650 * 86400
    )

    if not cached:

        raise HTTPException(
            404,
            "Stored match details not found."
        )

    response = cached_response(
        cached,
        stale=True
    )

    return normalize_innings_names(
        response
    )


# =========================================
# KRIKBUZZ FAN HUB
# =========================================

try:
    from app.fan_hub import router as fan_router
    app.include_router(fan_router)
except ImportError:
    pass

from app.gemini_search import router as gemini_router
app.include_router(gemini_router)


# ================= KRIKBUZZ LIVE ENGINE =================
from fastapi import Body
from fastapi.responses import JSONResponse



class PredictionInput(BaseModel):
    innings: int=1
    over: Optional[int]=None
    bucket: Literal["0-5","6-10","11+"]
class ChatInput(BaseModel):
    text: Optional[str]=None
    message: Optional[str]=None
class AskInput(BaseModel):
    question: str


subscribers: dict[str, set[asyncio.Queue]] = {}
async def _publish(match_id,payload):
    for q in list(subscribers.get(match_id,set())):
        try: q.put_nowait(payload)
        except asyncio.QueueFull:
            try: q.get_nowait(); q.put_nowait(payload)
            except Exception: pass





@app.get("/api/matches/{match_id}/leaderboard")
def leaderboard(match_id:str):
    c=db(); rows=c.execute("SELECT username,SUM(points) points,COUNT(*) predictions FROM predictions WHERE match_id=? GROUP BY user_id,username ORDER BY points DESC,predictions DESC",(match_id,)).fetchall(); c.close()
    return {"leaderboard":[dict(r) for r in rows]}

@app.get("/api/matches/{match_id}/chat")
def read_chat(match_id:str):
    c=db(); rows=c.execute("SELECT id,username,message,created FROM match_chat WHERE match_id=? ORDER BY id DESC LIMIT 100",(match_id,)).fetchall(); c.close()
    return [dict(r) for r in reversed(rows)]

@app.post("/api/matches/{match_id}/chat")
def post_chat(match_id:str,data:ChatInput,current_user=Depends(user)):
    message=(data.text or data.message or "").strip()
    if not message or len(message)>500: raise HTTPException(422,"Message must contain 1-500 characters.")
    c=db(); recent=c.execute("SELECT COUNT(*) FROM match_chat WHERE user_id=? AND created>=?",(current_user["sub"],datetime.fromtimestamp(time.time()-10,timezone.utc).isoformat())).fetchone()[0]
    if recent>=5: c.close(); raise HTTPException(429,"Chat limit: 5 messages per 10 seconds.")
    # Basic moderation guard; provider-side AI moderation can be plugged in without blocking match delivery.
    blocked=["kill yourself","threaten","racial slur"]
    if any(term in message.lower() for term in blocked): c.close(); raise HTTPException(422,"Message blocked by chat moderation.")
    c.execute("INSERT INTO match_chat(match_id,user_id,username,message,created) VALUES(?,?,?,?,?)",(match_id,current_user["sub"],current_user["username"],message,stamp())); c.commit(); c.close()
    return {"accepted":True,"username":current_user["username"],"message":message}


@app.get("/api/admin/users")
def admin_users(current_user=Depends(admin_user)):
    c=db(); rows=c.execute("SELECT id,username,email,name,role,created FROM users ORDER BY id").fetchall(); c.close()
    return {"users":[dict(r) for r in rows]}
