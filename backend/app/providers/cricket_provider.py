import os
import re
import time
import json
import sqlite3
import asyncio
import logging
import hashlib

import httpx

logger = logging.getLogger("cricket_provider")


class CricketProvider:

    def __init__(self):

        self.base = os.getenv(
            "CRICKET_API_BASE_URL",
            "https://api.cricapi.com/v1"
        ).rstrip("/")

        self.key = os.getenv(
            "CRICKET_API_KEY",
            ""
        ).strip()

        self.db_path = os.getenv(
            "DATABASE_PATH",
            "./krikbuzz.db"
        )

        self.cache_duration = 1800
        self.stale_duration = 30 * 86400

        self.error_cooldown = 300
        self.quota_cooldown = 3600

        self.request_gap = 1.0

        self.request_lock = asyncio.Lock()
        self.last_request = 0.0

        self.init_cache()

    @property
    def configured(self):
        return bool(self.base and self.key)

    # =====================================
    # DATABASE
    # =====================================

    def db(self):

        conn = sqlite3.connect(
            self.db_path,
            timeout=20
        )

        conn.row_factory = sqlite3.Row

        return conn

    def init_cache(self):

        conn = self.db()

        conn.execute("""
            CREATE TABLE IF NOT EXISTS provider_cache(
                cache_key TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                saved_at REAL NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS provider_state(
                id INTEGER PRIMARY KEY,
                blocked_until REAL NOT NULL,
                reason TEXT
            )
        """)

        conn.execute("""
            INSERT OR IGNORE INTO provider_state
            (id, blocked_until, reason)
            VALUES (1, 0, '')
        """)

        conn.commit()
        conn.close()

    # =====================================
    # SAFE ERROR MESSAGES
    # =====================================

    def safe_message(self, message):

        message = str(message)

        if self.key:

            message = message.replace(
                self.key,
                "[REDACTED]"
            )

        message = re.sub(
            r"(?i)(apikey|api_key|token)=([^&\s]+)",
            r"\1=[REDACTED]",
            message
        )

        return message[:500]

    # =====================================
    # CACHE KEY
    # =====================================

    def cache_key(self, endpoint, params):

        raw = json.dumps(
            [self.base, endpoint, params],
            sort_keys=True
        )

        return hashlib.sha256(
            raw.encode()
        ).hexdigest()

    # =====================================
    # READ CACHE
    # =====================================

    def read_cache(self, key, max_age):

        conn = self.db()

        try:

            row = conn.execute("""
                SELECT payload, saved_at
                FROM provider_cache
                WHERE cache_key=?
            """, (key,)).fetchone()

            if not row:
                return None

            age = max(
                0,
                time.time() - row["saved_at"]
            )

            if age > max_age:
                return None

            return {
                "payload": json.loads(row["payload"]),
                "age": int(age)
            }

        except (ValueError, TypeError):
            return None

        finally:
            conn.close()

    # =====================================
    # SAVE CACHE
    # =====================================

    def save_cache(self, key, payload):

        conn = self.db()

        try:

            conn.execute("""
                INSERT OR REPLACE INTO provider_cache
                (cache_key, payload, saved_at)
                VALUES (?, ?, ?)
            """, (
                key,
                json.dumps(payload),
                time.time()
            ))

            conn.commit()

        finally:
            conn.close()

    # =====================================
    # QUOTA COOLDOWN
    # =====================================

    def get_block(self):

        conn = self.db()

        try:

            row = conn.execute("""
                SELECT blocked_until, reason
                FROM provider_state
                WHERE id=1
            """).fetchone()

            if not row:
                return 0, ""

            remaining = max(
                0,
                int(row["blocked_until"] - time.time())
            )

            return remaining, row["reason"] or ""

        finally:
            conn.close()

    def block_requests(self, reason, seconds):

        conn = self.db()

        try:

            conn.execute("""
                UPDATE provider_state
                SET blocked_until=MAX(blocked_until, ?),
                    reason=?
                WHERE id=1
            """, (
                time.time() + seconds,
                self.safe_message(reason)
            ))

            conn.commit()

        finally:
            conn.close()

    def is_quota_error(self, message):

        message = str(message).lower()

        words = [
            "hits limit",
            "hits today",
            "quota",
            "rate limit",
            "too many requests",
            "blocking",
            "limit exceeded",
            "blocked"
        ]

        return any(
            word in message
            for word in words
        )

    # =====================================
    # ERROR RESPONSE
    # =====================================

    def error_response(self, message, retry=0):

        return {
            "status": "error",
            "reason": self.safe_message(message),
            "retry_after_seconds": retry,
            "data": []
        }

    def fallback(self, key, message, retry=0):

        cached = self.read_cache(
            key,
            self.stale_duration
        )

        if cached:

            result = dict(cached["payload"])

            result["_cached"] = True
            result["_stale"] = True
            result["_cache_age_seconds"] = cached["age"]
            result["_notice"] = self.safe_message(message)

            return result

        return self.error_response(
            message,
            retry
        )

    def cached_result(self, cached):

        result = dict(cached["payload"])

        result["_cached"] = True
        result["_stale"] = False
        result["_cache_age_seconds"] = cached["age"]

        return result

    # =====================================
    # MAIN API REQUEST
    # =====================================

    async def api_request(self, endpoint, params=None):

        if not self.configured:

            return self.error_response(
                "Live cricket data is not configured."
            )

        params = dict(params or {})

        key = self.cache_key(endpoint, params)

        cached = self.read_cache(
            key,
            self.cache_duration
        )

        if cached:
            return self.cached_result(cached)

        async with self.request_lock:

            cached = self.read_cache(
                key,
                self.cache_duration
            )

            if cached:
                return self.cached_result(cached)

            remaining, reason = self.get_block()

            if remaining > 0:

                return self.fallback(
                    key,
                    reason or "API temporarily blocked.",
                    remaining
                )

            elapsed = time.monotonic() - self.last_request

            if elapsed < self.request_gap:

                await asyncio.sleep(
                    self.request_gap - elapsed
                )

            request_params = dict(params)

            request_params["apikey"] = self.key

            try:

                self.last_request = time.monotonic()

                async with httpx.AsyncClient(
                    timeout=25,
                    follow_redirects=False
                ) as client:

                    response = await client.get(
                        f"{self.base}/{endpoint}",
                        params=request_params
                    )

                try:
                    result = response.json()

                except ValueError:
                    result = {}

                if not isinstance(result, dict):
                    result = {}

                if response.status_code >= 400:

                    reason = (
                        result.get("reason")
                        or result.get("message")
                        or result.get("error")
                        or "Provider request failed"
                    )

                    message = (
                        f"Live cricket provider HTTP "
                        f"{response.status_code}: {reason}"
                    )

                    cooldown = self.error_cooldown

                    if (
                        response.status_code == 429
                        or self.is_quota_error(message)
                    ):

                        cooldown = self.quota_cooldown

                        retry_header = response.headers.get(
                            "Retry-After"
                        )

                        if retry_header:

                            try:

                                cooldown = max(
                                    cooldown,
                                    int(retry_header)
                                )

                            except ValueError:
                                pass

                        self.block_requests(
                            message,
                            cooldown
                        )

                    elif response.status_code in (401, 403):

                        self.block_requests(
                            message,
                            cooldown
                        )

                    logger.warning(
                        "%s: %s",
                        endpoint,
                        self.safe_message(message)
                    )

                    return self.fallback(
                        key,
                        message,
                        cooldown
                    )

                if result.get("status") != "success":

                    message = (
                        result.get("reason")
                        or result.get("message")
                        or result.get("error")
                        or "Cricket API request failed."
                    )

                    cooldown = self.error_cooldown

                    if self.is_quota_error(message):

                        cooldown = self.quota_cooldown

                        self.block_requests(
                            message,
                            cooldown
                        )

                    return self.fallback(
                        key,
                        message,
                        cooldown
                    )

                self.save_cache(key, result)

                result["_cached"] = False
                result["_stale"] = False
                result["_cache_age_seconds"] = 0

                return result

            except httpx.RequestError as error:

                message = (
                    "Live cricket connection failed: "
                    + type(error).__name__
                )

                self.block_requests(
                    message,
                    self.error_cooldown
                )

                return self.fallback(
                    key,
                    message,
                    self.error_cooldown
                )

    # =====================================
    # METADATA
    # =====================================

    def metadata(self, result):

        return {
            "cached": result.get("_cached", False),
            "stale": result.get("_stale", False),
            "cache_age_seconds": result.get(
                "_cache_age_seconds", 0
            ),
            "notice": result.get("_notice")
        }

    def failure(self, result, default_data=None):

        return {
            "configured": self.configured,
            "error": result.get(
                "reason",
                "API request failed."
            ),
            "retry_after_seconds": result.get(
                "retry_after_seconds", 0
            ),
            "data": (
                [] if default_data is None
                else default_data
            )
        }

    # =====================================
    # FORMAT NORMALIZATION
    # =====================================

    def normalize_format(self, value):

        value = str(value or "").strip().lower()

        if value == "t20i":
            return "t20"

        if value == "test match":
            return "test"

        if value == "one day international":
            return "odi"

        return value

    # =====================================
    # CURRENT AND ALL MATCHES
    # =====================================

    async def get_matches(self, match_type="currentMatches"):

        if match_type not in ("currentMatches", "matches"):
            raise ValueError("Invalid match type")

        result = await self.api_request(match_type)

        if result.get("status") != "success":
            return self.failure(result)

        matches = result.get("data") or []

        return {
            "configured": True,
            "source": "Live Cricket Data",
            "match_type": match_type,
            "total_matches": len(matches),
            "data": matches,
            "info": result.get("info", {}),
            **self.metadata(result)
        }

    # =====================================
    # SEARCH SERIES - PAGINATED
    # =====================================

    async def search_series(self, search):

        search = str(search or "").strip()

        if not search:

            return {
                "configured": self.configured,
                "error": "Search term is required.",
                "data": []
            }

        all_series = []
        seen_ids = set()

        offset = 0
        page_size = 25
        max_pages = 5

        last_result = {}
        partial = False
        error = None

        for page in range(max_pages):

            result = await self.api_request(
                "series",
                {
                    "search": search,
                    "offset": offset
                }
            )

            if result.get("status") != "success":

                partial = True

                error = result.get(
                    "reason",
                    "Series search failed."
                )

                break

            last_result = result

            rows = result.get("data") or []

            if not isinstance(rows, list):

                partial = True
                error = "Invalid series response."
                break

            if not rows:
                break

            new_count = 0

            for series in rows:

                if not isinstance(series, dict):
                    continue

                series_id = series.get("id")

                if series_id and series_id in seen_ids:
                    continue

                if series_id:
                    seen_ids.add(series_id)

                all_series.append(series)

                new_count += 1

            if new_count == 0:

                partial = True
                error = "Provider returned repeated pages."
                break

            offset += page_size

            info = result.get("info") or {}

            try:

                total_rows = int(
                    info.get("totalRows", 0) or 0
                )

            except (ValueError, TypeError):
                total_rows = 0

            if total_rows and offset >= total_rows:
                break

            if len(rows) < page_size:
                break

        else:
            partial = True

        return {
            "configured": True,
            "source": "Live Cricket Data",
            "search": search,
            "total_series": len(all_series),
            "data": all_series,
            "info": last_result.get("info", {}),
            "partial": partial,
            "error": error if not all_series else None,
            **self.metadata(last_result)
        }

    # =====================================
    # COUNTRY SERIES
    # =====================================

    async def get_country_series(
        self,
        country,
        match_format=None
    ):

        country = str(country or "").strip()

        if not country:

            return {
                "configured": self.configured,
                "error": "Country is required.",
                "data": []
            }

        result = await self.search_series(country)

        if result.get("error"):
            return result

        selected_format = None

        if match_format:

            selected_format = self.normalize_format(
                match_format
            )

            if selected_format not in ("test", "odi", "t20"):

                return {
                    "configured": True,
                    "error": "Invalid format.",
                    "data": []
                }

        filtered = []

        for series in result.get("data", []):

            name = str(
                series.get("name", "")
            ).lower()

            if country.lower() not in name:
                continue

            # Do not exclude women's series.
            # Gender filtering belongs in the category route.

            if selected_format:

                count = series.get(selected_format)

                if count is not None:

                    try:

                        if int(count) <= 0:
                            continue

                    except (TypeError, ValueError):
                        pass

            filtered.append(series)

        return {
            "configured": True,
            "source": "Live Cricket Data",
            "country": country,
            "format": match_format,
            "total_series": len(filtered),
            "data": filtered,
            "info": result.get("info", {}),
            "partial": result.get("partial", False),
            "cached": result.get("cached", False),
            "stale": result.get("stale", False),
            "cache_age_seconds": result.get(
                "cache_age_seconds", 0
            ),
            "notice": result.get("notice")
        }

    # =====================================
    # SERIES INFORMATION
    # =====================================

    async def get_series_info(self, series_id):

        if not series_id:

            return {
                "configured": self.configured,
                "error": "Series ID is required.",
                "data": {}
            }

        result = await self.api_request(
            "series_info",
            {
                "id": series_id,
                "offset": 0
            }
        )

        if result.get("status") != "success":
            return self.failure(result, {})

        return {
            "configured": True,
            "source": "Live Cricket Data",
            "data": result.get("data") or {},
            "info": result.get("info", {}),
            **self.metadata(result)
        }

    # =====================================
    # SERIES MATCHES
    # =====================================

    # backend/app/providers/cricket_provider.py
# Replace the existing get_series_matches method with this.
# Keep it inside the CricketProvider class.

    async def get_series_matches(
        self,
        series_id,
        match_format=None
    ):
        result = await self.get_series_info(series_id)

        if result.get("error"):
            return result

        series_data = result.get("data") or {}

        if not isinstance(series_data, dict):
            series_data = {}

        matches = series_data.get("matchList") or []

        if not isinstance(matches, list):
            matches = []

        selected = None

        if match_format:
            selected = self.normalize_format(match_format)

            if selected not in ("test", "odi", "t20"):
                return {
                    "configured": True,
                    "error": "Invalid match format.",
                    "data": []
                }

        filtered = []
        seen = set()

        for match in matches:
            if not isinstance(match, dict):
                continue

            match_id = match.get("id")

            if match_id and match_id in seen:
                continue

            actual = self.normalize_format(
                match.get("matchType")
                or match.get("match_type")
                or ""
            )

            name = str(
                match.get("name") or ""
            ).lower()

            if actual not in ("test", "odi", "t20"):
                actual = ""

            if not actual:
                if re.search(r"\bodi\b|\bone[\s-]?day\b", name):
                    actual = "odi"

                elif re.search(r"\bt20i?\b|\btwenty20\b", name):
                    actual = "t20"

                elif re.search(r"\btest\b", name):
                    actual = "test"

            if selected and actual != selected:
                continue

            if match_id:
                seen.add(match_id)

            normalized = dict(match)

            if actual:
                normalized["matchType"] = actual

            filtered.append(normalized)

        return {
            "configured": True,
            "source": "Live Cricket Data",
            "series": series_data.get("info", {}),
            "total_matches": len(filtered),
            "data": filtered,
            "info": result.get("info", {}),
            "cached": result.get("cached", False),
            "stale": result.get("stale", False),
            "notice": result.get("notice")
        }

    # =====================================
    # INDIVIDUAL MATCH ENDPOINT
    # =====================================

    async def fetch_match_part(
        self,
        endpoint,
        match_id
    ):

        result = await self.api_request(
            endpoint,
            {"id": match_id}
        )

        if result.get("status") != "success":

            return {
                "error": result.get(
                    "reason",
                    "Unavailable"
                ),
                "retry_after_seconds": result.get(
                    "retry_after_seconds", 0
                ),
                "data": {}
            }

        return {
            "data": result.get("data") or {},
            **self.metadata(result)
        }

    # =====================================
    # MATCH DETAILS
    # =====================================

    async def get_match_detail(self, match_id):

        match_id = str(match_id or "").strip()

        if not match_id or match_id.upper() == "MATCH_ID":

            return {
                "configured": self.configured,
                "error": "Valid match ID is required.",
                "data": []
            }

        scorecard = await self.fetch_match_part(
            "match_scorecard",
            match_id
        )

        remaining, reason = self.get_block()

        if remaining > 0:

            return {
                "configured": self.configured,
                "source": "Live Cricket Data",
                "partial": True,
                "info": {
                    "error": reason,
                    "data": {}
                },
                "squad": {
                    "error": "API temporarily blocked.",
                    "data": {}
                },
                "scorecard": scorecard
            }

        info = await self.fetch_match_part(
            "match_info",
            match_id
        )

        remaining, reason = self.get_block()

        if remaining > 0:

            squad = {
                "error": "API temporarily blocked.",
                "data": {}
            }

        else:

            squad = await self.fetch_match_part(
                "match_squad",
                match_id
            )

        partial = any(
            part.get("error")
            for part in (
                info,
                squad,
                scorecard
            )
        )

        return {
            "configured": self.configured,
            "source": "Live Cricket Data",
            "partial": partial,
            "info": info,
            "squad": squad,
            "scorecard": scorecard
        }