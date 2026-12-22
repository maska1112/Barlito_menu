from __future__ import annotations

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


def ensure_data_dirs() -> None:
    MENUS_DIR.mkdir(parents=True, exist_ok=True)
    LOGO_DIR.mkdir(parents=True, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_settings() -> AppSettings:
    ensure_data_dirs()
    if not SETTINGS_FILE.exists():
        settings = AppSettings()
        save_settings(settings)
        return settings
    with SETTINGS_FILE.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return AppSettings(**data)


def save_settings(settings: AppSettings) -> AppSettings:
    ensure_data_dirs()
    with SETTINGS_FILE.open("w", encoding="utf-8") as f:
        json.dump(settings.model_dump(), f, ensure_ascii=False, indent=2)
    return settings


def get_logo_path(settings: Optional[AppSettings] = None) -> Optional[Path]:
    if settings is None:
        settings = load_settings()
    if not settings.logo_filename:
        return None
    candidate = LOGO_DIR / settings.logo_filename
    return candidate if candidate.exists() else None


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
    save_settings(settings)
    return target_name


def delete_logo() -> None:
    ensure_data_dirs()
    for existing in LOGO_DIR.iterdir():
        if existing.is_file():
            existing.unlink()
    settings = load_settings()
    settings.logo_filename = None
    save_settings(settings)


def list_menus() -> list[dict]:
    ensure_data_dirs()
    items: list[dict] = []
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
    path = MENUS_DIR / f"{menu.id}.json"
    with path.open("w", encoding="utf-8") as f:
        json.dump(menu.model_dump(), f, ensure_ascii=False, indent=2)
    return menu


def delete_menu(menu_id: str) -> bool:
    ensure_data_dirs()
    path = MENUS_DIR / f"{menu_id}.json"
    if path.exists():
        path.unlink()
        return True
    return False

