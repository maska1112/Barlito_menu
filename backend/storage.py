from __future__ import annotations

import base64
import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .models import AppSettings, WeeklyMenu

BASE_DIR = Path(__file__).resolve().parent.parent
SEED_DATA_DIR = BASE_DIR / "data"


def _resolve_data_dir() -> Path:
    custom = os.environ.get("BARLITO_DATA_DIR", "").strip()
    if custom:
        return Path(custom)
    if os.environ.get("VERCEL"):
        tmp_data = Path("/tmp/barlito_data")
        if not tmp_data.exists() and SEED_DATA_DIR.exists():
            shutil.copytree(SEED_DATA_DIR, tmp_data, dirs_exist_ok=True)
        return tmp_data
    return SEED_DATA_DIR


DATA_DIR = _resolve_data_dir()
MENUS_DIR = DATA_DIR / "menus"
SETTINGS_FILE = DATA_DIR / "settings.json"
LOGO_DIR = DATA_DIR / "logo"

_MONGO_CLIENT = None


def _get_mongo_db():
    global _MONGO_CLIENT
    uri = os.environ.get("MONGODB_URI", "").strip()
    if not uri:
        return None
    if _MONGO_CLIENT is None:
        from pymongo import MongoClient

        _MONGO_CLIENT = MongoClient(uri, serverSelectionTimeoutMS=5000)
    db_name = os.environ.get("MONGODB_DB_NAME", "barlito_menu").strip() or "barlito_menu"
    return _MONGO_CLIENT[db_name]


def storage_diagnostics() -> dict:
    uri = os.environ.get("MONGODB_URI", "").strip()
    if not uri:
        return {"mode": "local", "mongodb_configured": False, "mongodb_ok": None}
    try:
        db = _get_mongo_db()
        db.command("ping")
        count = db.menus.count_documents({})
        return {
            "mode": "mongodb",
            "mongodb_configured": True,
            "mongodb_ok": True,
            "menu_count": count,
        }
    except Exception as exc:
        return {
            "mode": "mongodb",
            "mongodb_configured": True,
            "mongodb_ok": False,
            "error": str(exc),
        }


def ensure_data_dirs() -> None:
    MENUS_DIR.mkdir(parents=True, exist_ok=True)
    LOGO_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_settings() -> AppSettings:
    ensure_data_dirs()
    db = _get_mongo_db()
    if db is not None:
        doc = db.settings.find_one({"_id": "default"})
        if doc:
            doc.pop("_id", None)
            doc.pop("logo_b64", None)
            return AppSettings(**doc)
        if SETTINGS_FILE.exists():
            with SETTINGS_FILE.open("r", encoding="utf-8") as f:
                seed = AppSettings(**json.load(f))
        else:
            seed = AppSettings()
        payload = seed.model_dump()
        if seed.logo_filename:
            logo_candidate = LOGO_DIR / seed.logo_filename
            if logo_candidate.exists():
                payload["logo_b64"] = base64.b64encode(logo_candidate.read_bytes()).decode("ascii")
        db.settings.replace_one({"_id": "default"}, {"_id": "default", **payload}, upsert=True)
        return seed

    if not SETTINGS_FILE.exists():
        settings = AppSettings()
        save_settings(settings)
        return settings
    with SETTINGS_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return AppSettings(**data)


def save_settings(settings: AppSettings) -> AppSettings:
    ensure_data_dirs()
    db = _get_mongo_db()
    if db is not None:
        existing = db.settings.find_one({"_id": "default"}) or {}
        doc = {"_id": "default", **settings.model_dump()}
        if settings.logo_filename and existing.get("logo_b64"):
            doc["logo_b64"] = existing["logo_b64"]
        db.settings.replace_one({"_id": "default"}, doc, upsert=True)
        return settings

    with SETTINGS_FILE.open("w", encoding="utf-8") as f:
        json.dump(settings.model_dump(), f, ensure_ascii=False, indent=2)
    return settings


def get_logo_path(settings: Optional[AppSettings] = None) -> Optional[Path]:
    if settings is None:
        settings = load_settings()
    if not settings.logo_filename:
        return None
    ensure_data_dirs()
    candidate = LOGO_DIR / settings.logo_filename
    if candidate.exists():
        return candidate
    db = _get_mongo_db()
    if db is not None:
        doc = db.settings.find_one({"_id": "default"})
        if doc and doc.get("logo_b64"):
            candidate.write_bytes(base64.b64decode(doc["logo_b64"]))
            return candidate
    return None


def save_logo(filename: str, content: bytes) -> str:
    ensure_data_dirs()
    for existing in LOGO_DIR.iterdir():
        if existing.is_file():
            existing.unlink()
    ext = Path(filename).suffix.lower() or ".png"
    target_name = f"company_logo{ext}"
    target_path = LOGO_DIR / target_name
    target_path.write_bytes(content)

    settings = load_settings()
    settings.logo_filename = target_name
    db = _get_mongo_db()
    if db is not None:
        doc = {
            "_id": "default",
            **settings.model_dump(),
            "logo_b64": base64.b64encode(content).decode("ascii"),
        }
        db.settings.replace_one({"_id": "default"}, doc, upsert=True)
    else:
        save_settings(settings)
    return target_name


def delete_logo() -> None:
    ensure_data_dirs()
    for existing in LOGO_DIR.iterdir():
        if existing.is_file():
            existing.unlink()
    settings = load_settings()
    settings.logo_filename = None
    db = _get_mongo_db()
    if db is not None:
        db.settings.replace_one(
            {"_id": "default"}, {"_id": "default", **settings.model_dump()}, upsert=True
        )
    else:
        save_settings(settings)


def list_menus() -> list[dict]:
    ensure_data_dirs()
    db = _get_mongo_db()
    if db is not None:
        items: list[dict] = []
        for doc in db.menus.find({}):
            dish_count = sum(len(d.get("dishes", [])) for d in doc.get("days", []))
            items.append(
                {
                    "id": doc["id"],
                    "title": doc.get("title", "Neimenovan meni"),
                    "week_start": doc.get("week_start", ""),
                    "updated_at": doc.get("updated_at", ""),
                    "day_count": len(doc.get("days", [])),
                    "dish_count": dish_count,
                }
            )
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items

    items = []
    for path in MENUS_DIR.glob("*.json"):
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            dish_count = sum(len(d.get("dishes", [])) for d in data.get("days", []))
            items.append(
                {
                    "id": data["id"],
                    "title": data.get("title", "Neimenovan meni"),
                    "week_start": data.get("week_start", ""),
                    "updated_at": data.get("updated_at", ""),
                    "day_count": len(data.get("days", [])),
                    "dish_count": dish_count,
                }
            )
        except Exception:
            continue
    items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
    return items


def load_menu(menu_id: str) -> Optional[WeeklyMenu]:
    ensure_data_dirs()
    db = _get_mongo_db()
    if db is not None:
        doc = db.menus.find_one({"_id": menu_id})
        if not doc:
            return None
        doc.pop("_id", None)
        return WeeklyMenu(**doc)

    path = MENUS_DIR / f"{menu_id}.json"
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return WeeklyMenu(**data)


def save_menu(menu: WeeklyMenu) -> WeeklyMenu:
    ensure_data_dirs()
    now = _now_iso()
    if not menu.id:
        menu.id = str(uuid.uuid4())[:8]
    if not menu.created_at:
        menu.created_at = now
    menu.updated_at = now

    db = _get_mongo_db()
    if db is not None:
        doc = {"_id": menu.id, **menu.model_dump()}
        db.menus.replace_one({"_id": menu.id}, doc, upsert=True)
        return menu

    path = MENUS_DIR / f"{menu.id}.json"
    with path.open("w", encoding="utf-8") as f:
        json.dump(menu.model_dump(), f, ensure_ascii=False, indent=2)
    return menu


def delete_menu(menu_id: str) -> bool:
    ensure_data_dirs()
    db = _get_mongo_db()
    if db is not None:
        res = db.menus.delete_one({"_id": menu_id})
        return res.deleted_count > 0

    path = MENUS_DIR / f"{menu_id}.json"
    if path.exists():
        path.unlink()
        return True
    return False
