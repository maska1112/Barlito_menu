from __future__ import annotations

import csv
import io
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from typing import Optional
from xml.sax.saxutils import escape

from .models import CategoryType, DayMenu, Dish, MainType, WeeklyMenu

DAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DAY_ALIASES: dict[str, str] = {
    "ponedeljek": "mon",
    "pon": "mon",
    "monday": "mon",
    "mon": "mon",
    "torek": "tue",
    "tor": "tue",
    "tuesday": "tue",
    "tue": "tue",
    "sreda": "wed",
    "sre": "wed",
    "wednesday": "wed",
    "wed": "wed",
    "četrtek": "thu",
    "cetrtek": "thu",
    "čet": "thu",
    "cet": "thu",
    "thursday": "thu",
    "thu": "thu",
    "petek": "fri",
    "pet": "fri",
    "friday": "fri",
    "fri": "fri",
    "sobota": "sat",
    "sob": "sat",
    "saturday": "sat",
    "sat": "sat",
    "nedelja": "sun",
    "ned": "sun",
    "sunday": "sun",
    "sun": "sun",
}


def _col_letters_to_index(col_ref: str) -> int:
    idx = 0
    for ch in col_ref:
        if ch.isalpha():
            idx = idx * 26 + (ord(ch.upper()) - ord("A") + 1)
    return idx - 1


def _read_xlsx_rows(content: bytes) -> list[list[str]]:
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall(".//{*}si"):
                parts = [t.text or "" for t in si.findall(".//{*}t")]
                shared_strings.append("".join(parts))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in zf.namelist():
            candidates = sorted(
                n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            )
            if not candidates:
                raise ValueError("Excel datoteka ne vsebuje delovnega lista.")
            sheet_name = candidates[0]

        sheet_root = ET.fromstring(zf.read(sheet_name))
        rows: list[list[str]] = []
        for row_el in sheet_root.findall(".//{*}sheetData/{*}row"):
            row_map: dict[int, str] = {}
            max_col = -1
            for cell in row_el.findall("{*}c"):
                ref = cell.attrib.get("r", "")
                col_match = re.match(r"([A-Za-z]+)", ref)
                col_idx = _col_letters_to_index(col_match.group(1)) if col_match else (max_col + 1)
                max_col = max(max_col, col_idx)

                cell_type = cell.attrib.get("t", "")
                val = ""
                if cell_type == "s":
                    v_el = cell.find("{*}v")
                    if v_el is not None and v_el.text is not None:
                        s_idx = int(v_el.text)
                        if 0 <= s_idx < len(shared_strings):
                            val = shared_strings[s_idx]
                elif cell_type == "inlineStr":
                    parts = [t.text or "" for t in cell.findall(".//{*}t")]
                    val = "".join(parts)
                else:
                    v_el = cell.find("{*}v")
                    if v_el is not None and v_el.text is not None:
                        val = v_el.text
                row_map[col_idx] = val.strip()

            if max_col >= 0:
                row_list = [row_map.get(i, "") for i in range(max_col + 1)]
                if any(cell != "" for cell in row_list):
                    rows.append(row_list)
        return rows


def _read_csv_rows(content: bytes) -> list[list[str]]:
    text = ""
    for enc in ("utf-8-sig", "utf-8", "cp1250", "latin1"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        raise ValueError("Datoteke CSV ni bilo mogoče prebrati.")

    sample = text[:2048]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [[c.strip() for c in row] for row in reader if any(c.strip() for c in row)]


def _normalize_category_and_main_type(raw_cat: str, raw_type: str = "") -> tuple[CategoryType, MainType]:
    val = f"{raw_cat} {raw_type}".strip().lower()
    if any(k in val for k in ("juha", "juh", "soup")):
        return "juha", ""
    if any(k in val for k in ("sladic", "desert", "dessert", "sweet")):
        return "sladica", ""
    if any(k in val for k in ("mesn", "meat")):
        return "glavna_jed", "mesna"
    if any(k in val for k in ("vegi", "vege", "vegetar")):
        return "glavna_jed", "vegi"
    if any(k in val for k in ("rib", "fish")):
        return "glavna_jed", "riba"
    return "glavna_jed", ""


def _parse_date_str(raw: str) -> str:
    s = raw.strip()
    if not s:
        return ""
    # Excel serial number (e.g. 46000 or 46000.0)
    if re.fullmatch(r"\d+(\.0+)?", s):
        serial = int(float(s))
        if 30000 <= serial <= 70000:
            d = date(1899, 12, 30) + timedelta(days=serial)
            return d.isoformat()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d. %m. %Y", "%d/%m/%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def _normalize_day_key(raw_day: str, parsed_date: str) -> Optional[str]:
    val = raw_day.strip().lower()
    if val in DAY_ALIASES:
        return DAY_ALIASES[val]
    for alias, key in DAY_ALIASES.items():
        if len(alias) >= 3 and alias in val:
            return key
    if parsed_date:
        try:
            d = date.fromisoformat(parsed_date)
            return DAY_ORDER[d.weekday()]
        except ValueError:
            pass
    return None


def _format_price(raw: str) -> str:
    s = raw.strip()
    if not s:
        return ""
    # If plain float from Excel like "8.5" or "8.50", format as "8,50 €"
    cleaned = s.replace(",", ".")
    if re.fullmatch(r"\d+(\.\d+)?", cleaned):
        num = float(cleaned)
        return f"{num:.2f}".replace(".", ",") + " €"
    return s


def parse_menu_spreadsheet(filename: str, content: bytes) -> tuple[WeeklyMenu, list[str]]:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext == "xlsx":
        rows = _read_xlsx_rows(content)
    elif ext in ("csv", "txt"):
        rows = _read_csv_rows(content)
    else:
        raise ValueError("Podprti sta samo datoteki .xlsx in .csv.")

    if not rows:
        raise ValueError("Datoteka je prazna.")

    warnings: list[str] = []

    # Detect header row
    header = [c.lower() for c in rows[0]]
    col_map: dict[str, int] = {}
    header_keywords = {
        "day": ("dan", "day"),
        "date": ("datum", "date"),
        "category": ("kategorija", "category", "kat"),
        "main_type": ("vrsta", "tip", "type"),
        "name_sl": ("jed sl", "jed (sl)", "slovensko", "ime sl", "sloven", "dish sl", "jed"),
        "name_en": ("jed en", "jed (en)", "angleško", "anglesko", "ime en", "english", "dish en", "prevod"),
        "price": ("cena", "price", "znesek"),
        "is_fit": ("fit",),
        "is_riko": ("riko",),
        "for_general": ("za vse", "splošno", "splosno"),
        "has_gluten": ("gluten",),
        "is_spicy": ("pekoče", "pekoce", "spicy"),
    }

    has_header = False
    for idx, h in enumerate(header):
        for field, kws in header_keywords.items():
            if field not in col_map and any(kw in h for kw in kws):
                col_map[field] = idx
                has_header = True
                break

    data_rows = rows[1:] if has_header else rows
    if not has_header:
        # Positional fallback: Dan | Datum | Kategorija | Jed SL | Jed EN | Cena
        col_map = {"day": 0, "date": 1, "category": 2, "name_sl": 3, "name_en": 4, "price": 5}

    days_by_key: dict[str, DayMenu] = {}
    for key in ["mon", "tue", "wed", "thu", "fri"]:
        days_by_key[key] = DayMenu(id=str(uuid.uuid4())[:8], day_key=key, date="", dishes=[])

    last_day_key = "mon"
    imported_count = 0

    for row_idx, row in enumerate(data_rows, start=2 if has_header else 1):
        def get_col(name: str) -> str:
            idx = col_map.get(name)
            if idx is None or idx >= len(row):
                return ""
            return row[idx].strip()

        raw_day = get_col("day")
        raw_date = get_col("date")
        raw_cat = get_col("category")
        raw_type = get_col("main_type")
        name_sl = get_col("name_sl")
        name_en = get_col("name_en")
        raw_price = get_col("price")

        if not any([raw_day, raw_date, name_sl, name_en]):
            continue

        parsed_date = _parse_date_str(raw_date)
        day_key = _normalize_day_key(raw_day, parsed_date)
        if day_key is None:
            if raw_day:
                warnings.append(f"Vrstica {row_idx}: neznan dan '{raw_day}', uporabljam prejšnji dan.")
            day_key = last_day_key
        last_day_key = day_key

        if day_key not in days_by_key:
            days_by_key[day_key] = DayMenu(id=str(uuid.uuid4())[:8], day_key=day_key, date="", dishes=[])

        if parsed_date and not days_by_key[day_key].date:
            days_by_key[day_key].date = parsed_date

        def _parse_bool(val: str, default: bool = False) -> bool:
            v = val.strip().lower()
            if not v:
                return default
            if v in ("da", "yes", "true", "1", "x", "✓"):
                return True
            if v in ("ne", "no", "false", "0"):
                return False
            return default

        if name_sl or name_en:
            cat, mtype = _normalize_category_and_main_type(raw_cat, raw_type)
            dish = Dish(
                id=str(uuid.uuid4())[:8],
                category=cat,
                main_type=mtype,
                is_fit=_parse_bool(get_col("is_fit"), False) if cat == "glavna_jed" else False,
                is_riko=_parse_bool(get_col("is_riko"), False) if cat == "glavna_jed" else False,
                for_general=_parse_bool(get_col("for_general"), True) if cat == "glavna_jed" else True,
                has_gluten=_parse_bool(get_col("has_gluten"), False) if cat == "glavna_jed" else False,
                is_spicy=_parse_bool(get_col("is_spicy"), False) if cat == "glavna_jed" else False,
                name_sl=name_sl,
                name_en=name_en,
                price=_format_price(raw_price),
            )
            days_by_key[day_key].dishes.append(dish)
            imported_count += 1

    if imported_count == 0:
        raise ValueError("V datoteki ni bilo najdenih nobenih jedi.")

    ordered_days = [days_by_key[k] for k in DAY_ORDER if k in days_by_key]

    # Infer week_start from Monday or earliest date
    week_start = ""
    for d in ordered_days:
        if d.date:
            try:
                dt = date.fromisoformat(d.date)
                monday = dt - timedelta(days=dt.weekday())
                week_start = monday.isoformat()
                break
            except ValueError:
                pass
    if not week_start:
        today = date.today()
        week_start = (today - timedelta(days=today.weekday())).isoformat()

    # Fill missing dates based on week_start
    monday_dt = date.fromisoformat(week_start)
    for d in ordered_days:
        if not d.date:
            offset = DAY_ORDER.index(d.day_key)
            d.date = (monday_dt + timedelta(days=offset)).isoformat()

    week_num = monday_dt.isocalendar().week
    end_dt = monday_dt + timedelta(days=len(ordered_days) - 1)
    title = f"Teden {week_num} ({monday_dt.strftime('%d. %m.')} – {end_dt.strftime('%d. %m. %Y')})"

    menu = WeeklyMenu(
        id=str(uuid.uuid4())[:8],
        title=title,
        week_start=week_start,
        days=ordered_days,
    )
    return menu, warnings


def _build_xlsx_bytes(rows: list[list[str]], sheet_name: str = "Tedenski meni") -> bytes:
    """Build a valid minimal .xlsx workbook from rows of strings."""
    def col_letter(idx: int) -> str:
        return chr(ord("A") + idx)

    sheet_rows_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells_xml = []
        for c_idx, val in enumerate(row):
            ref = f"{col_letter(c_idx)}{r_idx}"
            cells_xml.append(
                f'<c r="{ref}" t="inlineStr"><is><t>{escape(val)}</t></is></c>'
            )
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def export_menu_to_xlsx(menu: WeeklyMenu) -> bytes:
    """Export a full weekly menu to an Excel (.xlsx) spreadsheet."""
    day_names_sl = {
        "mon": "Ponedeljek",
        "tue": "Torek",
        "wed": "Sreda",
        "thu": "Četrtek",
        "fri": "Petek",
        "sat": "Sobota",
        "sun": "Nedelja",
    }
    cat_names_sl = {
        "juha": "Juha",
        "glavna_jed": "Glavna jed",
        "sladica": "Sladica",
    }
    type_names_sl = {
        "vegi": "Vegi",
        "riba": "Riba",
        "mesna": "Mesna",
        "": "",
    }

    rows: list[list[str]] = [
        ["Dan", "Datum", "Kategorija", "Vrsta", "Jed (SL)", "Jed (EN)", "Fit", "Riko", "Za vse", "Gluten", "Pekoče"]
    ]
    for day in menu.days:
        day_lbl = day_names_sl.get(day.day_key, day.day_key)
        date_lbl = day.date
        if date_lbl:
            try:
                date_lbl = date.fromisoformat(date_lbl).strftime("%d.%m.%Y")
            except ValueError:
                pass
        for dish in day.dishes:
            is_main = dish.category == "glavna_jed"
            rows.append([
                day_lbl,
                date_lbl,
                cat_names_sl.get(dish.category, dish.category),
                type_names_sl.get(dish.main_type, "") if is_main else "",
                dish.name_sl,
                dish.name_en,
                "Da" if (is_main and dish.is_fit) else "",
                "Da" if (is_main and dish.is_riko) else "",
                ("Da" if dish.for_general else "Ne") if is_main else "",
                "Da" if (is_main and dish.has_gluten) else "",
                "Da" if (is_main and dish.is_spicy) else "",
            ])
    return _build_xlsx_bytes(rows, sheet_name="Tedenski meni")


def generate_sample_xlsx() -> bytes:
    """Create a valid minimal .xlsx template with Slovenian headers and sample rows."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())

    rows = [
        ["Dan", "Datum", "Kategorija", "Vrsta", "Jed (SL)", "Jed (EN)", "Cena"],
        ["Ponedeljek", monday.strftime("%d.%m.%Y"), "Juha", "", "Goveja juha z rezanci", "Beef soup with noodles", "3,50 €"],
        ["Ponedeljek", monday.strftime("%d.%m.%Y"), "Glavna jed", "Mesna", "Pečen piščanec s praženim krompirjem in solato", "Roasted chicken with sautéed potatoes and salad", "9,50 €"],
        ["Ponedeljek", monday.strftime("%d.%m.%Y"), "Glavna jed", "Vegi", "Zelenjavni polpeti s kvinojo in solato", "Vegetable patties with quinoa and salad", "8,90 €"],
        ["Ponedeljek", monday.strftime("%d.%m.%Y"), "Glavna jed", "Riba", "File orade na žaru z blitvo in krompirjem", "Grilled sea bream fillet with Swiss chard and potatoes", "11,50 €"],
        ["Ponedeljek", monday.strftime("%d.%m.%Y"), "Sladica", "", "Jabolčni zavitek", "Apple strudel", "3,80 €"],
        ["Torek", (monday + timedelta(days=1)).strftime("%d.%m.%Y"), "Juha", "", "Kremna gobova juha", "Creamy mushroom soup", "3,50 €"],
        ["Torek", (monday + timedelta(days=1)).strftime("%d.%m.%Y"), "Glavna jed", "Mesna", "Dunajski zrezek s krompirjevo solato", "Wiener schnitzel with potato salad", "10,20 €"],
        ["Sreda", (monday + timedelta(days=2)).strftime("%d.%m.%Y"), "Glavna jed", "Vegi", "Zelenjavna rižota s parmezanom", "Vegetable risotto with parmesan", "8,90 €"],
        ["Četrtek", (monday + timedelta(days=3)).strftime("%d.%m.%Y"), "Glavna jed", "Mesna", "Goveji golaž s polento", "Beef goulash with polenta", "9,80 €"],
        ["Petek", (monday + timedelta(days=4)).strftime("%d.%m.%Y"), "Glavna jed", "Riba", "Ocvrt oslič s krompirjevo solato", "Fried hake with potato salad", "9,90 €"],
        ["Petek", (monday + timedelta(days=4)).strftime("%d.%m.%Y"), "Sladica", "", "Palačinke z marmelado", "Pancakes with jam", "3,50 €"],
    ]

    def col_letter(idx: int) -> str:
        return chr(ord("A") + idx)

    sheet_rows_xml = []
    for r_idx, row in enumerate(rows, start=1):
        cells_xml = []
        for c_idx, val in enumerate(row):
            ref = f"{col_letter(c_idx)}{r_idx}"
            cells_xml.append(
                f'<c r="{ref}" t="inlineStr"><is><t>{escape(val)}</t></is></c>'
            )
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        "</worksheet>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Tedenski meni" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )

    workbook_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()

