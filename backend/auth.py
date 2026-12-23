from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, Request

from . import storage

COOKIE_NAME = "barlito_session"
SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days


def _auth_file() -> Path:
    return storage.DATA_DIR / "auth.json"


def _load_auth_data() -> dict:
    storage.ensure_data_dirs()
    path = _auth_file()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_auth_data(data: dict) -> None:
    storage.ensure_data_dirs()
    _auth_file().write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _get_secret() -> str:
    env_secret = os.environ.get("BARLITO_SECRET", "").strip()
    if env_secret:
        return env_secret
    env_code = os.environ.get("BARLITO_ACCESS_CODE", "").strip()
    if env_code:
        return hashlib.sha256(f"barlito-session:{env_code}".encode("utf-8")).hexdigest()
    if os.environ.get("VERCEL"):
        vercel_seed = os.environ.get("VERCEL_PROJECT_ID") or "barlito-vercel-default"
        return hashlib.sha256(f"barlito-vercel:{vercel_seed}".encode("utf-8")).hexdigest()
    data = _load_auth_data()
    if not data.get("secret"):
        data["secret"] = secrets.token_hex(32)
        _save_auth_data(data)
    return data["secret"]


def _hash_code(code: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return dk.hex()


def is_configured() -> bool:
    if os.environ.get("BARLITO_ACCESS_CODE", "").strip():
        return True
    data = _load_auth_data()
    return bool(data.get("code_hash") and data.get("salt"))


def setup_access_code(code: str) -> None:
    clean = code.strip()
    if len(clean) < 4:
        raise ValueError("Koda za dostop mora vsebovati vsaj 4 znake.")
    if is_configured():
        raise ValueError("Koda za dostop je že nastavljena.")
    data = _load_auth_data()
    if not data.get("secret"):
        data["secret"] = secrets.token_hex(32)
    salt = secrets.token_hex(16)
    data["salt"] = salt
    data["code_hash"] = _hash_code(clean, salt)
    _save_auth_data(data)


def verify_access_code(code: str) -> bool:
    clean = code.strip()
    if not clean:
        return False
    env_code = os.environ.get("BARLITO_ACCESS_CODE", "").strip()
    if env_code:
        return hmac.compare_digest(clean, env_code)
    data = _load_auth_data()
    salt = data.get("salt", "")
    expected = data.get("code_hash", "")
    if not salt or not expected:
        return False
    return hmac.compare_digest(_hash_code(clean, salt), expected)


def change_access_code(current_code: str, new_code: str) -> None:
    if os.environ.get("BARLITO_ACCESS_CODE", "").strip():
        raise ValueError("Koda je nastavljena prek strežniške spremenljivke BARLITO_ACCESS_CODE.")
    if not verify_access_code(current_code):
        raise ValueError("Trenutna koda za dostop ni pravilna.")
    clean_new = new_code.strip()
    if len(clean_new) < 4:
        raise ValueError("Nova koda za dostop mora vsebovati vsaj 4 znake.")
    data = _load_auth_data()
    salt = secrets.token_hex(16)
    data["salt"] = salt
    data["code_hash"] = _hash_code(clean_new, salt)
    _save_auth_data(data)


def create_session_token() -> str:
    exp = int(time.time()) + SESSION_TTL_SECONDS
    payload = f"{exp}.{secrets.token_hex(8)}"
    sig = hmac.new(
        _get_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: Optional[str]) -> bool:
    if not token:
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    exp_str, nonce, sig = parts
    payload = f"{exp_str}.{nonce}"
    expected_sig = hmac.new(
        _get_secret().encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return False
    try:
        return int(exp_str) > int(time.time())
    except ValueError:
        return False


def is_request_authenticated(request: Request) -> bool:
    token = (
        request.cookies.get(COOKIE_NAME)
        or request.headers.get("X-Auth-Token")
        or request.query_params.get("token")
    )
    return verify_session_token(token)


def require_auth(request: Request) -> None:
    if not is_request_authenticated(request):
        raise HTTPException(status_code=401, detail="Za dostop se morate prijaviti.")

