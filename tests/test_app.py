from __future__ import annotations

import io
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app import app
from backend.excel_io import generate_sample_xlsx, parse_menu_spreadsheet
from backend.models import AppSettings, DayMenu, Dish, WeeklyMenu
from backend.pdf_generator import generate_email_pdf, generate_styled_pdf
from backend.storage import MENUS_DIR, SETTINGS_FILE


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    import backend.storage as st

    monkeypatch.setattr(st, "DATA_DIR", tmp_path)
    monkeypatch.setattr(st, "MENUS_DIR", tmp_path / "menus")
    monkeypatch.setattr(st, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(st, "LOGO_DIR", tmp_path / "logo")
    st.ensure_data_dirs()


def _sample_menu() -> WeeklyMenu:
    return WeeklyMenu(
        id="testweek",
        title="Teden 52 (21. 12. – 25. 12. 2026)",
        week_start="2026-12-21",
        days=[
            DayMenu(
                id="d1",
                day_key="mon",
                date="2026-12-21",
                dishes=[
                    Dish(
                        id="1",
                        category="juha",
                        name_sl="Goveja juha z domačimi rezanci in korenčkom",
                        name_en="Beef soup with homemade noodles and carrots",
                        price="3,50 €",
                    ),
                    Dish(
                        id="2",
                        category="glavna_jed",
                        main_type="mesna",
                        is_fit=True,
                        is_riko=True,
                        name_sl="Pečen piščanec s praženim krompirjem, dušenim zeljem in mešano sezonsko solato",
                        name_en="Roasted chicken with sautéed potatoes, braised cabbage and mixed seasonal salad",
                        price="10,50 €",
                    ),
                    Dish(
                        id="3",
                        category="sladica",
                        name_sl="Prekmurska gibanica s čokoladnim prelivom",
                        name_en="Prekmurje layer cake with chocolate topping",
                        price="4,20 €",
                    ),
                ],
            ),
            DayMenu(
                id="d2",
                day_key="tue",
                date="2026-12-22",
                dishes=[
                    Dish(
                        id="4",
                        category="glavna_jed",
                        name_sl="Špinačni rezanci s sirom in žajbljevim maslom",
                        name_en="Spinach tagliatelle with cheese and sage butter",
                        price="9,20 €",
                    ),
                ],
            ),
            DayMenu(
                id="d3",
                day_key="wed",
                date="2026-12-23",
                dishes=[
                    Dish(
                        id="5",
                        category="glavna_jed",
                        main_type="vegi",
                        is_riko=True,
                        for_general=False,
                        has_gluten=True,
                        is_spicy=True,
                        name_sl="Riko samo vegi jed",
                        name_en="Riko only veggie dish",
                        price="9,80 €",
                    ),
                ],
            ),
        ],
    )


def test_excel_template_and_import():
    xlsx_bytes = generate_sample_xlsx()
    assert xlsx_bytes[:2] == b"PK"
    menu, warnings = parse_menu_spreadsheet("vzorec.xlsx", xlsx_bytes)
    assert len(menu.days) >= 5
    total_dishes = sum(len(d.dishes) for d in menu.days)
    assert total_dishes == 11
    mon_types = [d.main_type for d in menu.days[0].dishes if d.category == "glavna_jed"]
    assert mon_types == ["mesna", "vegi", "riba"]
    assert warnings == []


def test_pdf_generation_all_three_types(tmp_path):
    menu = _sample_menu()
    settings = AppSettings(
        company_info="Barlito d.o.o., Slovenska cesta 10, Ljubljana\nTel: 01 234 56 78",
    )

    logo_path = tmp_path / "logo.png"
    img = Image.new("RGBA", (120, 60), (140, 109, 70, 255))
    img.save(logo_path)

    pdf_sl = generate_styled_pdf(
        menu, settings, "sl", ["juha", "glavna_jed", "sladica"], logo_path
    )
    assert pdf_sl.startswith(b"%PDF")
    assert len(pdf_sl) > 5000

    pdf_en = generate_styled_pdf(
        menu, settings, "en", ["glavna_jed"], logo_path
    )
    assert pdf_en.startswith(b"%PDF")
    assert len(pdf_en) > 3000

    pdf_email = generate_email_pdf(menu, settings, ["juha", "glavna_jed"])
    assert pdf_email.startswith(b"%PDF")
    assert len(pdf_email) > 2000


def test_api_workflow():
    client = TestClient(app)

    # Unauthenticated request is rejected
    res = client.get("/api/menus")
    assert res.status_code == 401

    # Initial setup sets access code and logs in
    res = client.post("/api/auth/setup", json={"code": "barlito2026"})
    assert res.status_code == 200
    assert res.json()["authenticated"] is True

    # Logout, reject wrong code, accept right code
    client.post("/api/auth/logout")
    assert client.get("/api/menus").status_code == 401
    assert client.post("/api/auth/login", json={"code": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", json={"code": "barlito2026"}).status_code == 200

    # Save menu
    menu = _sample_menu()
    res = client.post("/api/menus", json=menu.model_dump())
    assert res.status_code == 200
    saved = res.json()
    assert saved["id"] == "testweek"

    # List & load
    res = client.get("/api/menus")
    assert res.status_code == 200
    assert len(res.json()["menus"]) == 1

    res = client.get("/api/menus/testweek")
    assert res.status_code == 200
    assert res.json()["title"] == menu.title

    # Upload logo
    buf = io.BytesIO()
    Image.new("RGB", (80, 40), (100, 80, 60)).save(buf, format="PNG")
    res = client.post(
        "/api/settings/logo",
        files={"file": ("logo.png", buf.getvalue(), "image/png")},
    )
    assert res.status_code == 200
    assert res.json()["has_logo"] is True

    # Export all 4 PDFs via API
    for payload in [
        {"menu": saved, "doc_type": "styled", "language": "sl", "categories": ["juha", "glavna_jed", "sladica"]},
        {"menu": saved, "doc_type": "styled", "language": "en", "categories": ["glavna_jed", "sladica"]},
        {"menu": saved, "doc_type": "email", "language": "sl", "categories": ["glavna_jed"]},
        {"menu": saved, "doc_type": "list", "language": "sl", "categories": ["juha", "glavna_jed", "sladica"], "orientation": "portrait", "include_prices": True},
        {"menu": saved, "doc_type": "list", "language": "sl", "categories": ["glavna_jed"], "orientation": "portrait", "include_prices": False, "only_riko": True},
    ]:
        r = client.post("/api/export-pdf", json=payload)
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/pdf"
        assert r.content.startswith(b"%PDF")

    # Translate endpoint
    res = client.post("/api/translate", json={"texts": ["Goveja juha z rezanci", "Pečen piščanec s praženim krompirjem"]})
    assert res.status_code == 200
    tr = res.json()["translations"]
    assert len(tr) == 2
    assert "soup" in tr[0]["translated_text"].lower()
    assert "chicken" in tr[1]["translated_text"].lower()

    # Stateless preview works even if in-memory PREVIEW_CACHE is cleared (Vercel serverless)
    from backend.app import PREVIEW_CACHE
    r_prev = client.post("/api/preview-pdf", json={"menu": saved, "doc_type": "styled", "language": "sl", "categories": ["juha", "glavna_jed", "sladica"]})
    assert r_prev.status_code == 200
    PREVIEW_CACHE.clear()
    r_get = client.get(r_prev.json()["url"])
    assert r_get.status_code == 200
    assert r_get.content.startswith(b"%PDF")

    # Delete menu
    res = client.delete("/api/menus/testweek")
    assert res.status_code == 200

