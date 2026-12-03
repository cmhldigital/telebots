"""Campaign settings, input checks and the voucher register."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import regex
from dotenv import load_dotenv

BRANCH_ID = regex.compile(r"[A-Za-z0-9_-]{1,64}")
WISH_ID = regex.compile(r"CW-[0-9]{4}-[0-9A-F]{8}")
WISH_LIMIT = 120
MYANMAR_TIME = ZoneInfo("Asia/Yangon")
PRIVATE_DATA = regex.compile(
    r"(?:\p{Nd}[ .()+,-]*){6}|@|https?\s*:|www\s*\.|"
    r"\b(?:street|st|road|rd|avenue|lane|block|apt|apartment|postcode|address|township)\b"
    r"|လိပ်စာ|ဖုန်းနံပါတ်|အိမ်အမှတ်|တိုက်အမှတ်",
    regex.IGNORECASE,
)
BUILTIN_BLOCK = (
    "fuck", "shit", "bitch", "nude", "porn", "suicide", "kill",
    "စောက်", "လီး", "လိုး", "သတ်ပစ်",
)
# Restrict public card input to glyphs supported by the bundled fonts.
NAME = regex.compile(r"[A-Za-z\p{Script=Myanmar}][A-Za-z\p{Script=Myanmar}'’-]*")
TEXT = regex.compile(r"[A-Za-z0-9\p{Script=Myanmar} .,!?;:'’“”\"‘()&+–—-]+")
LETTER = regex.compile(r"\p{L}")


def clean(text):
    return " ".join(unicodedata.normalize("NFKC", text).split())


def blocked(text, extra_terms):
    normalized = text.casefold()
    if PRIVATE_DATA.search(normalized):
        return True
    for term in (*BUILTIN_BLOCK, *extra_terms):
        pattern = rf"\b{regex.escape(term)}\b" if term.isascii() else regex.escape(term)
        if regex.search(pattern, normalized):
            return True
    return False


def valid_name(text, extra_terms=()):
    return (
        len(text) <= 100
        and 1 <= len(regex.findall(r"\X", text)) <= 24
        and NAME.fullmatch(text) is not None
        and LETTER.search(text[0]) is not None
        and not any(char.isdigit() for char in text)
        and not blocked(text, extra_terms)
    )


def valid_wish(text, extra_terms=()):
    return (
        len(text) <= 480
        and 1 <= len(regex.findall(r"\X", text)) <= WISH_LIMIT
        and TEXT.fullmatch(text) is not None
        and LETTER.search(text) is not None
        and not blocked(text, extra_terms)
    )


def read_branches(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise ValueError("Add at least one branch to branches.json.")
    for key, branch in raw.items():
        if not BRANCH_ID.fullmatch(key) or not isinstance(branch, dict):
            raise ValueError("Use letters, digits, underscores or hyphens for branch codes.")
        name = branch.get("name")
        ids = branch.get("staff_ids")
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError("Each branch needs a name of 1–100 characters.")
        if not isinstance(ids, list) or any(type(uid) is not int or uid <= 0 for uid in ids):
            raise ValueError("staff_ids must be a list of positive Telegram user IDs.")
    return raw


@dataclass(frozen=True)
class Settings:
    demo: bool
    branches: dict
    facebook: str
    start: date
    end: date
    redeem_end: date
    db: Path
    terms: tuple
    logo: Path | None
    account_cap: int
    account_key: bytes

    @classmethod
    def load(cls):
        load_dotenv()
        mode = os.getenv("DEMO_MODE", "true").strip().lower()
        if mode not in {"true", "false"}:
            raise ValueError("DEMO_MODE must be true or false.")
        demo = mode == "true"
        branches = read_branches(os.getenv("BRANCHES_FILE", "branches.json"))
        facebook = os.getenv("FACEBOOK_POST_URL", "").strip()
        terms_path = os.getenv("MODERATION_TERMS_FILE", "").strip()
        terms = ()
        if terms_path:
            terms = tuple(
                clean(line).casefold()
                for line in Path(terms_path).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            )
        logo_path = os.getenv("MARKETPLACE_LOGO", "").strip()
        cap = int(os.getenv("MAX_REDEMPTIONS_PER_ACCOUNT", "0"))
        key = os.getenv("ACCOUNT_KEY", "").encode()
        if cap < 0 or (cap and len(key) < 32):
            raise ValueError("Use a nonnegative cap and an ACCOUNT_KEY of at least 32 bytes if enabled.")
        start = date.min
        end = redeem_end = date.max
        if not demo:
            if "demo" in branches or any(not branch["staff_ids"] for branch in branches.values()):
                raise ValueError("Replace the demo branch and assign staff to each live branch.")
            url = urlsplit(facebook)
            if (
                url.scheme != "https" or url.netloc not in
                {"www.facebook.com", "facebook.com", "m.facebook.com", "fb.watch"}
                or url.path in {"", "/"}
            ):
                raise ValueError("Set FACEBOOK_POST_URL to the HTTPS campaign post link.")
            start = date.fromisoformat(os.environ["CAMPAIGN_START"])
            end = date.fromisoformat(os.environ["CAMPAIGN_END"])
            redeem_end = date.fromisoformat(os.getenv("REDEMPTION_END", "") or end.isoformat())
            if not start <= end <= redeem_end:
                raise ValueError("Expected campaign start ≤ campaign end ≤ redemption end.")
        if not demo and logo_path and not Path(logo_path).is_file():
            raise ValueError("MARKETPLACE_LOGO must point to a readable image.")
        default_db = "data/demo.sqlite3" if demo else "data/call_and_wish.sqlite3"
        return cls(demo, branches, facebook, start, end, redeem_end,
                   Path(os.getenv("DB_PATH") or default_db), terms,
                   Path(logo_path) if logo_path else None, cap, key)

    def is_open(self, redeem=False):
        today = datetime.now(MYANMAR_TIME).date()
        return self.start <= today <= (self.redeem_end if redeem else self.end)

    def staff_at(self, user_id, branch):
        return user_id in self.branches.get(branch, {}).get("staff_ids", [])

    def account_ref(self, user_id):
        if not self.account_cap:
            return None
        return hmac.new(self.account_key, str(user_id).encode(), hashlib.sha256).hexdigest()


class Register:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS wishes (
                    id TEXT PRIMARY KEY, branch TEXT NOT NULL, mode TEXT NOT NULL,
                    language TEXT NOT NULL, created_at TEXT NOT NULL, account TEXT,
                    redeemed_at TEXT, redeemed_by INTEGER
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS booth_starts (
                    local_date TEXT NOT NULL, branch TEXT NOT NULL, mode TEXT NOT NULL,
                    starts INTEGER NOT NULL, PRIMARY KEY (local_date, branch, mode)
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS wishes_account ON wishes (mode, account)")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def record_start(self, branch, demo):
        day = datetime.now(MYANMAR_TIME).date().isoformat()
        with closing(self.connect()) as db, db:
            db.execute("""
                INSERT INTO booth_starts VALUES (?, ?, ?, 1)
                ON CONFLICT(local_date, branch, mode) DO UPDATE SET starts = starts + 1
            """, (day, branch, "demo" if demo else "live"))

    def issue(self, branch, demo, language, account):
        today = datetime.now(MYANMAR_TIME).date()
        with closing(self.connect()) as db, db:
            while True:
                code = f"CW-{today.year}-{secrets.token_hex(4).upper()}"
                result = db.execute(
                    "INSERT INTO wishes VALUES (?, ?, ?, ?, ?, ?, NULL, NULL) ON CONFLICT(id) DO NOTHING",
                    (code, branch, "demo" if demo else "live", language, timestamp(), account),
                )
                if result.rowcount:
                    return code

    def find(self, code):
        with closing(self.connect()) as db:
            return db.execute("SELECT * FROM wishes WHERE id = ?", (code,)).fetchone()

    def redeem(self, code, staff_id, branch, demo, cap):
        mode = "demo" if demo else "live"
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM wishes WHERE id = ? AND branch = ? AND mode = ?", (code, branch, mode),
            ).fetchone()
            if row is None:
                return "Unknown Wish ID."
            if row["redeemed_at"]:
                return f"Already recorded at {row['redeemed_at']} UTC."
            if cap and row["account"] is None:
                return "Account eligibility unavailable for this card. Refer to the campaign lead."
            if cap:
                count = db.execute(
                    "SELECT COUNT(*) FROM wishes WHERE mode = ? AND account = ? AND redeemed_at IS NOT NULL",
                    (mode, row["account"]),
                ).fetchone()[0]
                if count >= cap:
                    return "This Telegram account has reached the campaign voucher limit."
            db.execute(
                "UPDATE wishes SET redeemed_at = ?, redeemed_by = ? WHERE id = ?",
                (timestamp(), staff_id, code),
            )
            return "TEST RECORDED. Demo only." if demo else "RECORDED. Hand over one 5,000 MMK voucher now."


def timestamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
