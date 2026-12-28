# storage.py
import base64
import json
import os
import threading
import zlib
from datetime import datetime

from config import USERS_FILE, COUPONS_FILE, VAULT_FILE

_LOCK = threading.RLock()
_VAULT_XOR_KEY = b"S9X_SECRET_2026_VAULT_KEY_!@#$%"


def _load_json(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        # default=str — যাতে কোনো bytes/int unexpected কিছু থাকলেও ক্র্যাশ না করে
        json.dump(data, f, indent=2, ensure_ascii=False, default=str)
    os.replace(tmp, path)


def init_db():
    with _LOCK:
        for p in (USERS_FILE, COUPONS_FILE):
            if not os.path.exists(p):
                _save_json(p, {})
        if not os.path.exists(VAULT_FILE):
            _save_vault([])


def ensure_user(user_id, username=None, first_name=None, referred_by=None):
    with _LOCK:
        users = _load_json(USERS_FILE)
        key = str(user_id)
        if key not in users:
            users[key] = {
                "user_id": user_id,
                "username": username or "",
                "first_name": first_name or "",
                "coins": 0,
                "referred_by": referred_by,
                "created_at": datetime.utcnow().isoformat(),
                "referred_users": [],
            }
            if referred_by and str(referred_by) != key:
                rkey = str(referred_by)
                if rkey in users:
                    users[rkey]["coins"] = users[rkey].get("coins", 0) + 1
                    users[rkey].setdefault("referred_users", []).append(user_id)
            _save_json(USERS_FILE, users)


def get_coins(user_id):
    with _LOCK:
        return _load_json(USERS_FILE).get(str(user_id), {}).get("coins", 0)


def add_coins(user_id, amount):
    with _LOCK:
        users = _load_json(USERS_FILE)
        key = str(user_id)
        if key not in users:
            users[key] = {"user_id": user_id, "coins": 0}
        users[key]["coins"] = users[key].get("coins", 0) + amount
        _save_json(USERS_FILE, users)


def spend_coins(user_id, amount):
    with _LOCK:
        users = _load_json(USERS_FILE)
        key = str(user_id)
        if key not in users or users[key].get("coins", 0) < amount:
            return False
        users[key]["coins"] -= amount
        _save_json(USERS_FILE, users)
        return True


def create_coupon(code, coins, created_by):
    with _LOCK:
        coupons = _load_json(COUPONS_FILE)
        code = code.upper()
        if code in coupons:
            return False
        coupons[code] = {
            "code": code,
            "coins": coins,
            "used_by": None,
            "used_at": None,
            "created_at": datetime.utcnow().isoformat(),
            "created_by": created_by,
        }
        _save_json(COUPONS_FILE, coupons)
        return True


def redeem_coupon(code, user_id):
    with _LOCK:
        coupons = _load_json(COUPONS_FILE)
        code = code.upper()
        c = coupons.get(code)
        if not c:
            return False, "কুপন নেই"
        if c.get("used_by"):
            return False, "কুপন আগেই ব্যবহার হয়েছে"
        c["used_by"] = user_id
        c["used_at"] = datetime.utcnow().isoformat()
        _save_json(COUPONS_FILE, coupons)
        add_coins(user_id, c["coins"])
        return True, c["coins"]


def get_top_users(limit=5):
    with _LOCK:
        arr = list(_load_json(USERS_FILE).values())
        arr.sort(key=lambda u: u.get("coins", 0), reverse=True)
        return arr[:limit]


def get_all_users():
    with _LOCK:
        arr = list(_load_json(USERS_FILE).values())
        arr.sort(key=lambda u: u.get("coins", 0), reverse=True)
        return arr


# ---------------- vault ----------------
def _xor(data: bytes) -> bytes:
    k = _VAULT_XOR_KEY
    return bytes(b ^ k[i % len(k)] for i, b in enumerate(data))


def _save_vault(accounts: list):
    raw = json.dumps(accounts, ensure_ascii=False, default=str).encode("utf-8")
    comp = zlib.compress(raw, level=9)
    enc = _xor(comp)
    b64 = base64.b64encode(enc)
    tmp = VAULT_FILE + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b64)
    os.replace(tmp, VAULT_FILE)


def load_vault() -> list:
    if not os.path.exists(VAULT_FILE):
        return []
    try:
        with open(VAULT_FILE, "rb") as f:
            b64 = f.read()
        enc = base64.b64decode(b64)
        comp = _xor(enc)
        raw = zlib.decompress(comp)
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_vault(accounts: list):
    with _LOCK:
        _save_vault(accounts)


def _to_clean_str(v):
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8")
        except Exception:
            return v.decode("latin-1", errors="ignore")
    return str(v) if v is not None else ""


def add_accounts(new_accounts: list):
    with _LOCK:
        vault = load_vault()
        by_uid = {str(a.get("uid")): a for a in vault}
        added = 0
        for acc in new_accounts:
            uid = _to_clean_str(acc.get("uid"))
            if not uid:
                continue
            clean = {
                "uid": uid,
                "password": _to_clean_str(acc.get("password")),
                "account_id": _to_clean_str(acc.get("account_id")),
                "name": _to_clean_str(acc.get("name")),
                "created": _to_clean_str(acc.get("created")),
                "region": _to_clean_str(acc.get("region") or "BD"),
                "access_token": _to_clean_str(acc.get("access_token")),
                "status": _to_clean_str(acc.get("status") or "ACTIVE"),
                "jwt_token": _to_clean_str(acc.get("jwt_token")),
                "server_url": _to_clean_str(acc.get("server_url")),
                "followed_targets": list(acc.get("followed_targets") or []),
            }
            if uid in by_uid:
                existing = by_uid[uid]
                if clean["jwt_token"]:
                    existing["jwt_token"] = clean["jwt_token"]
                if clean["server_url"]:
                    existing["server_url"] = clean["server_url"]
                if clean["password"]:
                    existing["password"] = clean["password"]
                if clean["name"]:
                    existing["name"] = clean["name"]
                if clean["region"]:
                    existing["region"] = clean["region"]
                if clean["account_id"]:
                    existing["account_id"] = clean["account_id"]
            else:
                vault.append(clean)
                by_uid[uid] = clean
                added += 1
        _save_vault(vault)
        return added


def get_unused_accounts_for_target(target_uid: str):
    target_uid = str(target_uid)
    with _LOCK:
        vault = load_vault()
        out = []
        for acc in vault:
            if acc.get("status", "ACTIVE") != "ACTIVE":
                continue
            followed = acc.get("followed_targets") or []
            if target_uid not in followed:
                out.append(acc)
        return out


def mark_followed(uid: str, target_uid: str):
    target_uid = str(target_uid)
    uid = str(uid)
    with _LOCK:
        vault = load_vault()
        changed = False
        for acc in vault:
            if str(acc.get("uid")) == uid:
                followed = acc.setdefault("followed_targets", [])
                if target_uid not in followed:
                    followed.append(target_uid)
                    changed = True
                break
        if changed:
            _save_vault(vault)


def update_account_auth(uid: str, jwt_token: str, server_url: str, account_id: str = None):
    uid = str(uid)
    with _LOCK:
        vault = load_vault()
        changed = False
        for acc in vault:
            if str(acc.get("uid")) == uid:
                if jwt_token:
                    acc["jwt_token"] = _to_clean_str(jwt_token)
                    changed = True
                if server_url:
                    acc["server_url"] = _to_clean_str(server_url).rstrip("/")
                    changed = True
                if account_id:
                    acc["account_id"] = _to_clean_str(account_id)
                    changed = True
                break
        if changed:
            _save_vault(vault)


def vault_count():
    return len(load_vault())
