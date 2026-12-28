# follower.py
import asyncio
import base64
import json
import logging
import time

import aiohttp
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

import storage
from account_generator import AccountGenerator
from config import DEFAULT_DESIRED, DEFAULT_REGION, PREFIX
from DArK_MaJoR import LoginSession, create_proto, decode_protobuf

log = logging.getLogger(__name__)

AES_KEY = b"4>!?DMF*4U+:T$.4"
AES_IV = b"tru1*eN!tIC.b}j~"
FOLLOW_REQ_TARGET_FIELD = 1


def _encrypt_payload(data: bytes) -> bytes:
    return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(data, AES.block_size))


def _build_target_req(target_id: int) -> bytes:
    return create_proto({str(FOLLOW_REQ_TARGET_FIELD): int(target_id)})


def _to_str(v):
    if v is None:
        return ""
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8")
        except Exception:
            return v.decode("latin-1", errors="ignore")
    return str(v)


def _jwt_expired(jwt_token: str) -> bool:
    try:
        jwt_token = _to_str(jwt_token)
        parts = jwt_token.split(".")
        if len(parts) < 2:
            return True
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
        exp = payload.get("exp")
        if not exp:
            return False
        return time.time() >= (int(exp) - 60)
    except Exception:
        return True


def _check_follow_response(raw: bytes, status: int):
    """
    Free Fire Follow API:
      - HTTP 200 + empty body  → success (সবচেয়ে সাধারণ)
      - HTTP 200 + protobuf    → field 1 = retcode, 0 মানে success
      - HTTP 4xx/5xx           → fail
    """
    log.info(f"[FOLLOW_RES] status={status} len={len(raw)} raw_hex={raw[:120].hex()}")

    if status != 200:
        return False, f"HTTP {status}"

    # HTTP 200 + empty → success
    if not raw:
        return True, "HTTP200-empty-success"

    # protobuf parse চেষ্টা
    try:
        d = decode_protobuf(raw, raw_fields=set())
    except Exception as e:
        log.warning(f"[FOLLOW_RES] decode error: {e}")
        return False, f"decode error: {e}"

    if not d:
        text = raw[:120].decode(errors="ignore")
        log.warning(f"[FOLLOW_RES] non-proto: {text}")
        return False, f"non-proto: {text}"

    log.info(f"[FOLLOW_RES] decoded={d}")

    # retcode field 1 খোঁজা
    for key in (1, "1", 2, "2", 3, "3", 4, "4"):
        if key in d:
            v = d[key]
            if isinstance(v, list) and v:
                v = v[0]
            if isinstance(v, int):
                return (v == 0), f"retcode={v}"
            if isinstance(v, dict):
                for kk in (1, "1", 2, "2", "retcode", "code"):
                    vv = v.get(kk)
                    if isinstance(vv, list) and vv:
                        vv = vv[0]
                    if isinstance(vv, int):
                        return (vv == 0), f"nested_retcode={vv}"

    # retcode না পাওয়া গেলে — অনেক সময় FF 200 + unknown protobuf দেয় যেটা সফল
    log.warning(f"[FOLLOW_RES] no retcode found in {d}")
    return True, "200-unknown-success"


async def _relogin_account(acc: dict):
    uid = _to_str(acc.get("uid"))
    password = _to_str(acc.get("password"))
    if not uid or not password:
        log.error(f"[RELOGIN] missing uid/password uid={uid}")
        return False

    log.info(f"[RELOGIN] trying uid={uid}")
    tag = f"{uid}@relogin"
    sess = LoginSession(uid=uid, password=password, tag=tag)
    try:
        ok = await sess.login()
        if not ok:
            log.error(f"[RELOGIN] login failed uid={uid}")
            return False
        log.info(f"[RELOGIN] success uid={uid} jwt={str(sess.jwt_token)[:30]}... server={sess.server_url}")
        if sess.jwt_token:
            acc["jwt_token"] = _to_str(sess.jwt_token)
        if sess.server_url:
            acc["server_url"] = _to_str(sess.server_url).rstrip("/")
        if sess.account_id:
            acc["account_id"] = _to_str(sess.account_id)
        if sess.region:
            acc["region"] = _to_str(sess.region)
        storage.update_account_auth(uid, acc.get("jwt_token"), acc.get("server_url"), acc.get("account_id"))
        return True
    except Exception as e:
        log.exception(f"[RELOGIN] exception uid={uid}: {e}")
        return False
    finally:
        try:
            sess.stop()
        except Exception:
            pass


async def follow_one(acc: dict, target_uid: int):
    uid = _to_str(acc.get("uid"))
    jwt = _to_str(acc.get("jwt_token"))
    server_url = _to_str(acc.get("server_url"))

    log.info(f"[FOLLOW_ONE] uid={uid} jwt_len={len(jwt)} server={server_url} expired={_jwt_expired(jwt)}")

    if not jwt or not server_url or _jwt_expired(jwt):
        log.info(f"[FOLLOW_ONE] JWT expired/missing → relogin uid={uid}")
        ok_login = await _relogin_account(acc)
        if not ok_login:
            return False, "relogin failed"
        jwt = _to_str(acc.get("jwt_token"))
        server_url = _to_str(acc.get("server_url"))

    if not server_url.startswith("http"):
        server_url = "https://" + server_url.lstrip("/")

    url = f"{server_url.rstrip('/')}/Follow"
    host_hdr = server_url.replace("https://", "").replace("http://", "").split("/")[0]
    encrypted = _encrypt_payload(_build_target_req(target_uid))

    headers = {
        "Host": host_hdr,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": "OB56",
        "X-GA": "v1 1",
        "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": "2018.4.12f1",
        "Authorization": f"Bearer {jwt}",
    }

    for attempt in range(2):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
                async with s.post(url, headers=headers, data=encrypted) as resp:
                    status = resp.status
                    raw = await resp.read()
        except Exception as e:
            log.error(f"[FOLLOW_ONE] network error uid={uid}: {e}")
            return False, f"network: {e}"

        log.info(f"[FOLLOW_ONE] response uid={uid} status={status} len={len(raw)}")
        ok, msg = _check_follow_response(raw, status)

        if ok:
            log.info(f"[FOLLOW_ONE] SUCCESS uid={uid} msg={msg}")
            return True, msg

        if attempt == 0 and ("HTTP 401" in msg or "HTTP 403" in msg or "retcode=" in msg):
            log.warning(f"[FOLLOW_ONE] attempt 0 failed ({msg}) → relogin uid={uid}")
            ok_login = await _relogin_account(acc)
            if ok_login:
                headers["Authorization"] = f"Bearer {_to_str(acc.get('jwt_token'))}"
                continue

        log.warning(f"[FOLLOW_ONE] FAILED uid={uid} msg={msg}")
        return False, msg

    return False, "failed after retry"


async def ensure_account_pool(target_uid: str, desired: int, status_cb=None):
    unused = storage.get_unused_accounts_for_target(target_uid)
    if len(unused) >= desired:
        return unused[:desired]

    need = desired - len(unused)
    generated_all = []
    chunk = 5
    remaining = need

    while remaining > 0:
        batch_size = min(chunk, remaining)
        if status_cb:
            try:
                await status_cb(
                    f"⏳ নতুন একাউন্ট জেনারেট হচ্ছে...\n"
                    f"📦 দরকার: {need} | তৈরি হয়েছে: {len(generated_all)}\n"
                    f"🗂 ভল্টে মোট: {storage.vault_count()}"
                )
            except Exception:
                pass

        batch = await asyncio.to_thread(
            AccountGenerator.generate_batch,
            batch_size,
            DEFAULT_REGION,
            PREFIX,
            True,
            8,
        )
        if batch:
            storage.add_accounts(batch)
            generated_all.extend(batch)
        remaining -= batch_size

    unused = storage.get_unused_accounts_for_target(target_uid)
    return unused[:desired]


async def run_follow_job(target_uid: int, desired: int = DEFAULT_DESIRED, status_cb=None):
    target_str = str(target_uid)
    accounts = await ensure_account_pool(target_str, desired, status_cb=status_cb)
    total = len(accounts)
    if total == 0:
        return {"success": 0, "failed": 0, "total": 0, "details": []}

    if status_cb:
        try:
            await status_cb(
                f"🚀 ফলো শুরু হচ্ছে...\n"
                f"📦 মোট চেষ্টা: {total}\n"
                f"✅ সফল: 0 | ❌ ব্যর্থ: 0"
            )
        except Exception:
            pass

    success = 0
    failed = 0
    details = []
    sem = asyncio.Semaphore(5)
    done = 0
    last_update = 0

    async def worker(acc):
        async with sem:
            ok, msg = await follow_one(acc, target_uid)
            if ok:
                storage.mark_followed(acc["uid"], target_str)
            return acc, ok, msg

    tasks = [asyncio.create_task(worker(a)) for a in accounts]
    for task in asyncio.as_completed(tasks):
        acc, ok, msg = await task
        done += 1
        if ok:
            success += 1
        else:
            failed += 1
        details.append({
            "uid": _to_str(acc.get("uid")),
            "name": _to_str(acc.get("name")),
            "status": "success" if ok else "failed",
            "message": msg,
        })
        if status_cb and (done - last_update >= 2 or done == total):
            last_update = done
            try:
                await status_cb(
                    f"⚡ প্রসেসিং... {done}/{total}\n"
                    f"✅ সফল: {success}  ❌ ব্যর্থ: {failed}"
                )
            except Exception:
                pass

    return {"success": success, "failed": failed, "total": total, "details": details}
