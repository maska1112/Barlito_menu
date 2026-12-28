from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Optional
from urllib.parse import quote
import uuid
import zlib

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, storage
from .excel_io import generate_sample_xlsx, parse_menu_spreadsheet
from .models import AppSettings, PdfExportRequest, WeeklyMenu
from .pdf_generator import generate_email_pdf, generate_list_pdf, generate_styled_pdf
from .translator import save_translation_to_cache, translate_batch_sl_to_en
from .storage import (
    delete_logo,
    delete_menu,
    get_logo_path,
    list_menus,
    load_menu,
    load_settings,
    save_logo,
    save_menu,
    save_settings,
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="Barlito Meni — Priprava tedenskih jedilnikov")


class TranslateRequest(BaseModel):
    texts: list[str]


class TranslateCacheItem(BaseModel):
    source_text: str
    translated_text: str


class AuthCodeRequest(BaseModel):
    code: str


class ChangeCodeRequest(BaseModel):
    current_code: str
    new_code: str


@app.get("/api/auth/status")
def api_auth_status(request: Request, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {
        "configured": auth.is_configured(),
        "authenticated": auth.is_request_authenticated(request),
    }


@app.post("/api/auth/setup")
def api_auth_setup(req: AuthCodeRequest, response: Response) -> dict:
    try:
        auth.setup_access_code(req.code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = auth.create_session_token()
    response.set_cookie(
        key=auth.COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=auth.SESSION_TTL_SECONDS,
    )
    return {"authenticated": True, "token": token}


@app.post("/api/auth/login")
def api_auth_login(req: AuthCodeRequest, response: Response) -> dict:
    if not auth.is_configured():
        raise HTTPException(status_code=400, detail="Koda za dostop še ni nastavljena.")
    if not auth.verify_access_code(req.code):
        raise HTTPException(status_code=401, detail="Napačna koda za dostop.")
    token = auth.create_session_token()
    response.set_cookie(
        key=auth.COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=auth.SESSION_TTL_SECONDS,
    )
    return {"authenticated": True, "token": token}


@app.post("/api/auth/logout")
def api_auth_logout(response: Response) -> dict:
    response.delete_cookie(key=auth.COOKIE_NAME)
    return {"authenticated": False}


@app.post("/api/auth/change-code", dependencies=[Depends(auth.require_auth)])
def api_auth_change_code(req: ChangeCodeRequest) -> dict:
    try:
        auth.change_access_code(req.current_code, req.new_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"updated": True}


@app.post("/api/translate", dependencies=[Depends(auth.require_auth)])
def api_translate(req: TranslateRequest) -> dict:
    return {"translations": translate_batch_sl_to_en(req.texts)}


@app.post("/api/translate/cache", dependencies=[Depends(auth.require_auth)])
def api_translate_cache(item: TranslateCacheItem) -> dict:
    save_translation_to_cache(item.source_text, item.translated_text)
    return {"saved": True}


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/storage-status", dependencies=[Depends(auth.require_auth)])
def api_storage_status() -> dict:
    return storage.storage_diagnostics()


@app.get("/api/menus", dependencies=[Depends(auth.require_auth)])
def api_list_menus() -> dict:
    return {"menus": list_menus()}


@app.get("/api/menus/{menu_id}", dependencies=[Depends(auth.require_auth)])
def api_get_menu(menu_id: str) -> WeeklyMenu:
    menu = load_menu(menu_id)
    if not menu:
        raise HTTPException(status_code=404, detail="Meni ni najden.")
    return menu


@app.post("/api/menus", dependencies=[Depends(auth.require_auth)])
def api_save_menu(menu: WeeklyMenu) -> WeeklyMenu:
    return save_menu(menu)


@app.delete("/api/menus/{menu_id}", dependencies=[Depends(auth.require_auth)])
def api_delete_menu(menu_id: str) -> dict:
    if not delete_menu(menu_id):
        raise HTTPException(status_code=404, detail="Meni ni najden.")
    return {"deleted": True}


@app.get("/api/settings", dependencies=[Depends(auth.require_auth)])
def api_get_settings() -> dict:
    settings = load_settings()
    logo_path = get_logo_path(settings)
    return {
        **settings.model_dump(),
        "has_logo": logo_path is not None,
        "logo_url": "/api/logo" if logo_path is not None else None,
    }


@app.put("/api/settings", dependencies=[Depends(auth.require_auth)])
def api_update_settings(settings: AppSettings) -> dict:
    current = load_settings()
    settings.logo_filename = current.logo_filename
    saved = save_settings(settings)
    logo_path = get_logo_path(saved)
    return {
        **saved.model_dump(),
        "has_logo": logo_path is not None,
        "logo_url": "/api/logo" if logo_path is not None else None,
    }


@app.post("/api/settings/logo", dependencies=[Depends(auth.require_auth)])
async def api_upload_logo(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Manjka ime datoteke.")
    ext = Path(file.filename).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise HTTPException(
            status_code=400,
            detail="Podprti so samo formati PNG, JPG in WEBP.",
        )
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Datoteka je prazna.")
    save_logo(file.filename, content)
    return {"has_logo": True, "logo_url": "/api/logo"}


@app.delete("/api/settings/logo", dependencies=[Depends(auth.require_auth)])
def api_delete_logo() -> dict:
    delete_logo()
    return {"has_logo": False, "logo_url": None}


@app.get("/api/logo", dependencies=[Depends(auth.require_auth)])
def api_get_logo():
    logo_path = get_logo_path()
    if not logo_path:
        raise HTTPException(status_code=404, detail="Logotip ni naložen.")
    return FileResponse(logo_path)


@app.post("/api/import-excel", dependencies=[Depends(auth.require_auth)])
async def api_import_excel(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Manjka ime datoteke.")
    content = await file.read()
    try:
        menu, warnings = parse_menu_spreadsheet(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"menu": menu.model_dump(), "warnings": warnings}


@app.get("/api/sample-excel", dependencies=[Depends(auth.require_auth)])
def api_sample_excel() -> Response:
    data = generate_sample_xlsx()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="vzorec_tedenski_meni.xlsx"'},
    )


def _menu_date_tag(menu: WeeklyMenu) -> str:
    dates = [d.date for d in menu.days if d.date]
    if len(dates) >= 2:
        try:
            from datetime import date as _dt
            s = _dt.fromisoformat(dates[0])
            e = _dt.fromisoformat(dates[-1])
            return f"{s.day}.{s.month}.-{e.day}.{e.month}.{e.year}"
        except ValueError:
            pass
    if len(dates) == 1:
        return dates[0]
    return menu.week_start or "teden"


PREVIEW_CACHE: dict[str, bytes] = {}


def _render_pdf_and_filename(req: PdfExportRequest) -> tuple[bytes, str]:
    settings = load_settings()
    logo_path = get_logo_path(settings)
    date_tag = _menu_date_tag(req.menu)

    if req.doc_type == "email":
        pdf_bytes = generate_email_pdf(
            req.menu, settings, req.categories, req.main_types, req.orientation
        )
        filename = f"Kuhinja_{date_tag}.pdf"
    elif req.doc_type == "list":
        pdf_bytes = generate_list_pdf(
            req.menu,
            settings,
            req.categories,
            req.main_types,
            req.orientation,
            req.include_prices,
            req.only_riko,
        )
        filename = f"Riko_{date_tag}.pdf" if req.only_riko else f"Zunanji_{date_tag}.pdf"
    else:
        pdf_bytes = generate_styled_pdf(
            req.menu,
            settings,
            req.language,
            req.categories,
            logo_path,
            req.main_types,
            req.orientation,
            req.include_prices,
            req.only_riko,
        )
        prefix = "Daily menu" if req.language == "en" else "Dnevna ponudba"
        filename = f"{prefix}_{date_tag}.pdf"
    return pdf_bytes, filename


@app.post("/api/preview-pdf", dependencies=[Depends(auth.require_auth)])
def api_create_preview_pdf(req: PdfExportRequest) -> dict:
    if not req.categories:
        raise HTTPException(
            status_code=400, detail="Izberite vsaj eno kategorijo jedi za izvoz."
        )
    pdf_bytes, filename = _render_pdf_and_filename(req)
    pid = uuid.uuid4().hex[:12]
    PREVIEW_CACHE[pid] = pdf_bytes
    if len(PREVIEW_CACHE) > 20:
        oldest_key = next(iter(PREVIEW_CACHE))
        PREVIEW_CACHE.pop(oldest_key, None)

    compact_json = json.dumps(req.model_dump(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    encoded_req = base64.urlsafe_b64encode(zlib.compress(compact_json, level=6)).decode("ascii")
    return {
        "url": f"/api/pdf-view?pid={pid}&filename={quote(filename)}&d={quote(encoded_req)}",
        "filename": filename,
    }


@app.get("/api/pdf-view", dependencies=[Depends(auth.require_auth)])
def api_get_pdf_view(
    pid: Optional[str] = Query(default=None),
    filename: str = Query(default="meni.pdf"),
    d: Optional[str] = Query(default=None),
) -> Response:
    pdf_bytes = PREVIEW_CACHE.get(pid) if pid else None
    if pdf_bytes is None and d:
        try:
            raw = zlib.decompress(base64.urlsafe_b64decode(d.encode("ascii")))
            req = PdfExportRequest(**json.loads(raw.decode("utf-8")))
            pdf_bytes, _ = _render_pdf_and_filename(req)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Neveljaven predogled.") from exc
    if pdf_bytes is None:
        raise HTTPException(status_code=404, detail="Predogled je potekel.")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.post("/api/export-pdf", dependencies=[Depends(auth.require_auth)])
def api_export_pdf(
    req: PdfExportRequest,
    download: Optional[int] = Query(default=0),
) -> Response:
    if not req.categories:
        raise HTTPException(
            status_code=400, detail="Izberite vsaj eno kategorijo jedi za izvoz."
        )

    pdf_bytes, filename = _render_pdf_and_filename(req)
    disposition = "attachment" if download else "inline"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

