from __future__ import annotations

import io
import math
from datetime import date
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, Path as GPath, Polygon, Rect
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

from .models import AppSettings, CategoryType, DayMenu, Dish, MainType, WeeklyMenu

RIKO_ICON_PATH = Path(__file__).resolve().parent / "assets" / "riko_icon.png"

CATEGORY_LABELS = {
    "sl": {
        "juha": "Juha",
        "glavna_jed": "Glavna jed",
        "sladica": "Sladica",
    },
    "en": {
        "juha": "Soup",
        "glavna_jed": "Main Course",
        "sladica": "Dessert",
    },
}

MAIN_TYPE_LABELS = {
    "sl": {
        "mesna": "Mesna",
        "vegi": "Vegi",
        "riba": "Riba",
    },
    "en": {
        "mesna": "Meat",
        "vegi": "Veggie",
        "riba": "Fish",
    },
}

CATEGORY_FIXED_PRICES: dict[CategoryType, str] = {
    "juha": "1,5 / 1,95 €",
    "glavna_jed": "4,9 / 6,37 €",
    "sladica": "1,5 / 1,95 €",
}

MAIN_TYPE_ORDER = {"vegi": 0, "riba": 1, "mesna": 2, "": 3}

DAY_NAMES = {
    "sl": {
        "mon": "Ponedeljek",
        "tue": "Torek",
        "wed": "Sreda",
        "thu": "Četrtek",
        "fri": "Petek",
        "sat": "Sobota",
        "sun": "Nedelja",
    },
    "en": {
        "mon": "Monday",
        "tue": "Tuesday",
        "wed": "Wednesday",
        "thu": "Thursday",
        "fri": "Friday",
        "sat": "Saturday",
        "sun": "Sunday",
    },
}

CATEGORY_LABELS = {
    "sl": {
        "juha": "Juha",
        "glavna_jed": "Glavna jed",
        "sladica": "Sladica",
    },
    "en": {
        "juha": "Soup",
        "glavna_jed": "Main Course",
        "sladica": "Dessert",
    },
}

CATEGORY_ORDER: list[CategoryType] = ["juha", "glavna_jed", "sladica"]

_FONTS_REGISTERED = False


def _find_font(candidates: list[str]) -> Optional[str]:
    for path in candidates:
        if Path(path).exists():
            return path
    return None


def _ensure_fonts() -> None:
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return

    fonts_dir = Path(__file__).resolve().parent / "assets" / "fonts"

    sans_regular = _find_font(
        [
            str(fonts_dir / "Arial.ttf"),
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/Library/Fonts/Arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    sans_bold = _find_font(
        [
            str(fonts_dir / "Arial Bold.ttf"),
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/Library/Fonts/Arial Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    )
    sans_italic = _find_font(
        [
            str(fonts_dir / "Arial Italic.ttf"),
            "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
            "/Library/Fonts/Arial Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
        ]
    )
    serif_bold = _find_font(
        [
            str(fonts_dir / "Georgia Bold.ttf"),
            "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
            "/Library/Fonts/Georgia Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        ]
    )
    serif_regular = _find_font(
        [
            str(fonts_dir / "Georgia.ttf"),
            "/System/Library/Fonts/Supplemental/Georgia.ttf",
            "/Library/Fonts/Georgia.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        ]
    )

    if not sans_regular:
        raise RuntimeError("Ni mogoče najti sistemske pisave TTF s podporo za č, š, ž.")

    pdfmetrics.registerFont(TTFont("MenuSans", sans_regular))
    pdfmetrics.registerFont(TTFont("MenuSansBold", sans_bold or sans_regular))
    pdfmetrics.registerFont(TTFont("MenuSansItalic", sans_italic or sans_regular))
    pdfmetrics.registerFont(TTFont("MenuSerif", serif_regular or sans_regular))
    pdfmetrics.registerFont(TTFont("MenuSerifBold", serif_bold or sans_bold or sans_regular))
    _FONTS_REGISTERED = True


def _hex_to_color(hex_str: str, fallback: str = "#8C6D46") -> colors.Color:
    try:
        s = hex_str.strip()
        if not s.startswith("#"):
            s = f"#{s}"
        return colors.HexColor(s)
    except Exception:
        return colors.HexColor(fallback)


def _format_display_date(iso_str: str, lang: str) -> str:
    if not iso_str:
        return ""
    try:
        d = date.fromisoformat(iso_str)
        if lang == "en":
            return d.strftime("%d %b %Y")
        return d.strftime("%d. %m. %Y")
    except ValueError:
        return iso_str


def _format_date_range(menu: WeeklyMenu, lang: str) -> str:
    dates = [d.date for d in menu.days if d.date]
    if not dates:
        return ""
    try:
        start_d = date.fromisoformat(dates[0])
        end_d = date.fromisoformat(dates[-1])
        if lang == "en":
            return f"{start_d.strftime('%d %b')} - {end_d.strftime('%d %b %Y')}"
        return f"{start_d.strftime('%d. %m.')} - {end_d.strftime('%d. %m. %Y')}"
    except ValueError:
        return ""


def _draw_category_icon(c: canvas.Canvas, category: CategoryType, x: float, y: float, accent: colors.Color) -> None:
    """Draw a discrete ~9x9 pt vector icon for soup, main course, or dessert."""
    c.saveState()
    c.setStrokeColor(accent)
    c.setFillColor(accent)
    c.setLineWidth(0.85)

    if category == "juha":
        # Minimal bowl + 2 steam lines
        p = c.beginPath()
        p.moveTo(x + 1, y + 4.5)
        p.curveTo(x + 1, y + 1, x + 8, y + 1, x + 8, y + 4.5)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.line(x + 2.5, y + 1.2, x + 6.5, y + 1.2)
        c.line(x + 3.2, y + 6, x + 3.2, y + 8.2)
        c.line(x + 5.8, y + 6, x + 5.8, y + 8.2)
    elif category == "glavna_jed":
        # Minimal plate (concentric circles)
        c.circle(x + 4.5, y + 4.5, 3.8, stroke=1, fill=0)
        c.setLineWidth(0.6)
        c.circle(x + 4.5, y + 4.5, 2.0, stroke=1, fill=0)
    else:
        # Minimal dessert (triangle cake slice / diamond)
        p = c.beginPath()
        p.moveTo(x + 1.2, y + 2.0)
        p.lineTo(x + 8.0, y + 2.0)
        p.lineTo(x + 8.0, y + 5.6)
        p.lineTo(x + 1.2, y + 2.0)
        c.drawPath(p, stroke=1, fill=0)
        c.circle(x + 5.8, y + 6.8, 1.0, stroke=0, fill=1)

    c.restoreState()


def _filter_dishes(
    day: DayMenu,
    categories: list[CategoryType],
    lang: str,
    main_types: Optional[list[str]] = None,
    only_riko: bool = False,
    respect_for_general: bool = False,
) -> list[Dish]:
    allowed = set(categories)
    allowed_mains = set(main_types) if main_types is not None else {"mesna", "vegi", "riba"}
    dishes = []
    for cat in CATEGORY_ORDER:
        if cat not in allowed:
            continue
        cat_dishes = []
        for dish in day.dishes:
            if dish.category != cat:
                continue
            if only_riko:
                if not (cat == "glavna_jed" and dish.is_riko):
                    continue
            elif respect_for_general and cat == "glavna_jed" and not dish.for_general:
                continue
            if cat == "glavna_jed" and dish.main_type and dish.main_type not in allowed_mains:
                continue
            name = dish.name_sl.strip() if lang == "sl" else dish.name_en.strip()
            if name:
                cat_dishes.append(dish)
        if cat == "glavna_jed":
            cat_dishes.sort(key=lambda d: MAIN_TYPE_ORDER.get(d.main_type, 3))
        dishes.extend(cat_dishes)
    return dishes


def generate_styled_pdf(
    menu: WeeklyMenu,
    settings: AppSettings,
    language: str,
    categories: list[CategoryType],
    logo_path: Optional[Path] = None,
    main_types: Optional[list[str]] = None,
    orientation: str = "landscape",
    include_prices: bool = True,
    only_riko: bool = False,
) -> bytes:
    _ensure_fonts()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    page_w, page_h = pagesize
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)

    bg_color = colors.HexColor("#FAF8F4")
    text_dark = colors.HexColor("#2B2623")
    text_muted = colors.HexColor("#6E655F")
    accent = _hex_to_color(settings.accent_color, "#8C6D46")

    # Background
    c.setFillColor(bg_color)
    c.rect(0, 0, page_w, page_h, stroke=0, fill=1)

    margin_x = 16 * mm
    top_y = page_h - 16 * mm
    content_w = page_w - 2 * margin_x

    # Header
    title_text = "Dnevna ponudba" if language == "sl" else "Daily Menu"
    c.setFillColor(text_dark)
    c.setFont("MenuSerifBold", 25)
    c.drawString(margin_x, top_y, title_text)

    # Week range in upper right
    date_range = _format_date_range(menu, language)

    c.setFont("MenuSans", 10.5)
    c.setFillColor(text_muted)
    if date_range:
        c.drawRightString(page_w - margin_x, top_y + 3, date_range)

    # Thin line under title
    line_y = top_y - 13
    c.setStrokeColor(accent)
    c.setLineWidth(0.9)
    c.line(margin_x, line_y, page_w - margin_x, line_y)

    # Two-column layout for days
    col_gap = 12 * mm
    col_w = (content_w - col_gap) / 2.0
    left_x = margin_x
    right_x = margin_x + col_w + col_gap

    days = menu.days
    split_idx = math.ceil(len(days) / 2) if days else 0
    left_days = days[:split_idx]
    right_days = days[split_idx:]

    footer_top_y = 22 * mm
    start_cols_y = line_y - 22

    dish_style = ParagraphStyle(
        "DishName",
        fontName="MenuSans",
        fontSize=10.0,
        leading=12.8,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    cat_style = ParagraphStyle(
        "CatLabel",
        fontName="MenuSansItalic",
        fontSize=8.0,
        leading=10.0,
        textColor=accent,
        alignment=TA_LEFT,
    )
    price_style = ParagraphStyle(
        "DishPrice",
        fontName="MenuSansBold",
        fontSize=10.0,
        leading=12.8,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )

    def render_column(col_days: list[DayMenu], x_start: float) -> None:
        curr_y = start_cols_y
        icon_col_w = 13
        price_col_w = 74
        name_col_w = col_w - icon_col_w - price_col_w

        for d_idx, day in enumerate(col_days):
            if curr_y < footer_top_y + 18:
                break

            day_label = DAY_NAMES[language].get(day.day_key, day.day_key)
            date_label = _format_display_date(day.date, language)

            # Day header
            c.setFillColor(text_dark)
            c.setFont("MenuSerifBold", 12.5)
            c.drawString(x_start, curr_y, day_label)

            if date_label:
                c.setFillColor(text_muted)
                c.setFont("MenuSans", 9.5)
                c.drawRightString(x_start + col_w, curr_y + 1, date_label)

            curr_y -= 5.5

            # Dotted divider line under day header
            c.saveState()
            c.setStrokeColor(accent)
            c.setLineWidth(0.6)
            c.setDash(1.5, 2.5)
            c.line(x_start, curr_y, x_start + col_w, curr_y)
            c.restoreState()

            curr_y -= 10

            dishes = _filter_dishes(day, categories, language, main_types, only_riko, respect_for_general=True)
            if not dishes:
                c.setFillColor(text_muted)
                c.setFont("MenuSansItalic", 8.2)
                empty_msg = "Ni vnesenih jedi za izbrane kategorije." if language == "sl" else "No dishes for selected categories."
                c.drawString(x_start, curr_y, empty_msg)
                curr_y -= 20
                continue

            last_cat: Optional[CategoryType] = None
            for dish in dishes:
                raw_name = dish.name_sl if language == "sl" else dish.name_en
                safe_name = escape(raw_name.strip())
                if dish.category == "glavna_jed" and dish.main_type:
                    mtype_lbl = MAIN_TYPE_LABELS[language].get(dish.main_type, "")
                    if mtype_lbl:
                        safe_name = f'<font color="#8C6D46"><b>{escape(mtype_lbl)}:</b></font> {safe_name}'

                # Show category label + fixed category price when category changes
                if dish.category != last_cat:
                    cat_text = CATEGORY_LABELS[language][dish.category]
                    cat_price = CATEGORY_FIXED_PRICES.get(dish.category, "")
                    p_cat = Paragraph(escape(cat_text), cat_style)
                    _, cat_h = p_cat.wrap(name_col_w, 20)
                    if curr_y - cat_h < footer_top_y:
                        break
                    _draw_category_icon(c, dish.category, x_start + 1, curr_y - cat_h + 1, accent)
                    p_cat.drawOn(c, x_start + icon_col_w, curr_y - cat_h)
                    if cat_price:
                        p_cat_price = Paragraph(escape(cat_price), price_style)
                        _, cph = p_cat_price.wrap(price_col_w, 20)
                        p_cat_price.drawOn(c, x_start + icon_col_w + name_col_w, curr_y - cph)
                    curr_y -= cat_h + 2
                    last_cat = dish.category

                p_name = Paragraph(safe_name, dish_style)
                _, nh = p_name.wrap(col_w - icon_col_w, 120)

                if curr_y - nh < footer_top_y:
                    break

                p_name.drawOn(c, x_start + icon_col_w, curr_y - nh)

                curr_y -= nh + 5.5

            # Extra spacing between days
            curr_y -= 14
            if d_idx < len(col_days) - 1 and curr_y > footer_top_y + 18:
                c.saveState()
                c.setStrokeColor(colors.HexColor("#DDD6CC"))
                c.setLineWidth(0.5)
                c.setDash(1, 3)
                c.line(x_start, curr_y + 7, x_start + col_w, curr_y + 7)
                c.restoreState()
                curr_y -= 9

    render_column(left_days, left_x)
    render_column(right_days, right_x)

    # Bottom footer: company info (fine print) + logo in bottom-right corner
    footer_line_y = 20 * mm
    c.setStrokeColor(colors.HexColor("#DFD8CE"))
    c.setLineWidth(0.5)
    c.line(margin_x, footer_line_y, page_w - margin_x, footer_line_y)

    if settings.company_info.strip():
        footer_style = ParagraphStyle(
            "FooterInfo",
            fontName="MenuSans",
            fontSize=7.8,
            leading=10.5,
            textColor=text_muted,
            alignment=TA_LEFT,
        )
        info_html = "<br/>".join(
            escape(ln.strip())
            for ln in settings.company_info.strip().splitlines()
            if ln.strip()
        )
        footer_max_w = content_w - 100
        p_footer = Paragraph(info_html, footer_style)
        _, fh = p_footer.wrap(footer_max_w, 40)
        p_footer.drawOn(c, margin_x, max(4 * mm, footer_line_y - 4 - fh))

    if logo_path and logo_path.exists():
        try:
            img = ImageReader(str(logo_path))
            iw, ih = img.getSize()
            max_w, max_h = 85.0, 34.0
            scale = min(max_w / iw, max_h / ih)
            draw_w = iw * scale
            draw_h = ih * scale
            logo_x = page_w - margin_x - draw_w
            logo_y = 5.5 * mm
            c.drawImage(
                img,
                logo_x,
                logo_y,
                width=draw_w,
                height=draw_h,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            pass

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_list_pdf(
    menu: WeeklyMenu,
    settings: AppSettings,
    categories: list[CategoryType],
    main_types: Optional[list[str]] = None,
    orientation: str = "portrait",
    include_prices: bool = True,
    only_riko: bool = False,
) -> bytes:
    """Clean portrait A4 Slovenian PDF listing dishes, with selectable categories and prices."""
    _ensure_fonts()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    page_w, page_h = pagesize
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)

    margin_x = 18 * mm
    content_w = page_w - 2 * margin_x
    text_dark = colors.HexColor("#1A1A1A")
    text_muted = colors.HexColor("#555555")

    def draw_header() -> float:
        y = page_h - 20 * mm
        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 16)
        base_title = (menu.title.strip() or "Tedenski jedilnik").replace("—", "-").replace("–", "-")
        title = f"Riko - {base_title}" if only_riko else base_title
        c.drawString(margin_x, y, title)
        y -= 12

        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.setLineWidth(0.6)
        c.line(margin_x, y, page_w - margin_x, y)
        return y - 20

    curr_y = draw_header()
    bottom_limit = 18 * mm

    dish_style = ParagraphStyle(
        "ListDish",
        fontName="MenuSans",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    price_style = ParagraphStyle(
        "ListPrice",
        fontName="MenuSansBold",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )

    price_w = 0
    name_w = content_w - 8

    for day in menu.days:
        dishes = _filter_dishes(day, categories, "sl", main_types, only_riko, respect_for_general=True)
        if curr_y < bottom_limit + 35:
            c.showPage()
            curr_y = draw_header()

        day_label = DAY_NAMES["sl"].get(day.day_key, day.day_key)
        date_label = _format_display_date(day.date, "sl")
        header_str = f"{day_label}, {date_label}" if date_label else day_label

        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 11.5)
        c.drawString(margin_x, curr_y, header_str)
        curr_y -= 16

        if not dishes:
            c.setFillColor(text_muted)
            c.setFont("MenuSansItalic", 9.5)
            c.drawString(margin_x + 8, curr_y, "Ni jedi za izbrane kategorije.")
            curr_y -= 24
            continue

        for dish in dishes:
            if dish.category == "glavna_jed" and dish.main_type:
                cat_label = MAIN_TYPE_LABELS["sl"].get(dish.main_type, "Glavna jed")
            else:
                cat_label = CATEGORY_LABELS["sl"][dish.category]
            allergen_tags = ""
            if only_riko:
                tags: list[str] = []
                if dish.has_gluten:
                    tags.append('<font color="#8C5A2B"><b>[Gluten]</b></font>')
                if dish.is_spicy:
                    tags.append('<font color="#B43C32"><b>[Pekoče]</b></font>')
                if tags:
                    allergen_tags = "  " + " ".join(tags)
            full_text = f"<b>{escape(cat_label)}:</b> {escape(dish.name_sl.strip())}{allergen_tags}"
            p_name = Paragraph(full_text, dish_style)
            _, nh = p_name.wrap(name_w, 120)

            if curr_y - nh < bottom_limit:
                c.showPage()
                curr_y = draw_header()

            p_name.drawOn(c, margin_x + 6, curr_y - nh)
            curr_y -= nh + 6

        curr_y -= 20

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_list_pdf(
    menu: WeeklyMenu,
    settings: AppSettings,
    categories: list[CategoryType],
    main_types: Optional[list[str]] = None,
    orientation: str = "portrait",
    include_prices: bool = True,
    only_riko: bool = False,
) -> bytes:
    """Clean portrait A4 Slovenian PDF listing dishes, with selectable categories and prices."""
    _ensure_fonts()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    page_w, page_h = pagesize
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)

    margin_x = 18 * mm
    content_w = page_w - 2 * margin_x
    text_dark = colors.HexColor("#1A1A1A")
    text_muted = colors.HexColor("#555555")

    def draw_header() -> float:
        y = page_h - 20 * mm
        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 16)
        base_title = (menu.title.strip() or "Tedenski jedilnik").replace("—", "-").replace("–", "-")
        title = f"Riko - {base_title}" if only_riko else base_title
        c.drawString(margin_x, y, title)
        y -= 12

        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.setLineWidth(0.6)
        c.line(margin_x, y, page_w - margin_x, y)
        return y - 20

    curr_y = draw_header()
    bottom_limit = 18 * mm

    dish_style = ParagraphStyle(
        "ListDish",
        fontName="MenuSans",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    price_style = ParagraphStyle(
        "ListPrice",
        fontName="MenuSansBold",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )

    price_w = 0
    name_w = content_w - 8

    for day in menu.days:
        dishes = _filter_dishes(day, categories, "sl", main_types, only_riko, respect_for_general=True)
        if curr_y < bottom_limit + 35:
            c.showPage()
            curr_y = draw_header()

        day_label = DAY_NAMES["sl"].get(day.day_key, day.day_key)
        date_label = _format_display_date(day.date, "sl")
        header_str = f"{day_label}, {date_label}" if date_label else day_label

        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 11.5)
        c.drawString(margin_x, curr_y, header_str)
        curr_y -= 16

        if not dishes:
            c.setFillColor(text_muted)
            c.setFont("MenuSansItalic", 9.5)
            c.drawString(margin_x + 8, curr_y, "Ni jedi za izbrane kategorije.")
            curr_y -= 24
            continue

        for dish in dishes:
            if dish.category == "glavna_jed" and dish.main_type:
                cat_label = MAIN_TYPE_LABELS["sl"].get(dish.main_type, "Glavna jed")
            else:
                cat_label = CATEGORY_LABELS["sl"][dish.category]
            allergen_tags = ""
            if only_riko:
                tags: list[str] = []
                if dish.has_gluten:
                    tags.append('<font color="#8C5A2B"><b>[Gluten]</b></font>')
                if dish.is_spicy:
                    tags.append('<font color="#B43C32"><b>[Pekoče]</b></font>')
                if tags:
                    allergen_tags = "  " + " ".join(tags)
            full_text = f"<b>{escape(cat_label)}:</b> {escape(dish.name_sl.strip())}{allergen_tags}"
            p_name = Paragraph(full_text, dish_style)
            _, nh = p_name.wrap(name_w, 120)

            if curr_y - nh < bottom_limit:
                c.showPage()
                curr_y = draw_header()

            p_name.drawOn(c, margin_x + 6, curr_y - nh)
            curr_y -= nh + 6

        curr_y -= 20

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_email_pdf(
    menu: WeeklyMenu,
    settings: AppSettings,
    categories: list[CategoryType],
    main_types: Optional[list[str]] = None,
    orientation: str = "landscape",
) -> bytes:
    """Clean, large-font Slovenian kitchen/email table PDF (days as columns, categories as rows)."""
    _ensure_fonts()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    page_w, page_h = pagesize
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)

    margin_x = 12 * mm
    margin_y = 12 * mm
    content_w = page_w - 2 * margin_x

    # Title line above table
    title = (menu.title.strip() or "Tedenski jedilnik").replace("—", "-").replace("–", "-")
    c.setFillColor(colors.HexColor("#1F2922"))
    c.setFont("MenuSansBold", 14)
    c.drawString(margin_x, page_h - margin_y - 4, title)

    days = menu.days
    if not days:
        c.showPage()
        c.save()
        return buf.getvalue()

    allowed_cats = set(categories)
    allowed_mains = set(main_types) if main_types is not None else {"mesna", "vegi", "riba"}

    # Build row definitions: (row_label, category, main_type_filter)
    row_defs: list[tuple[str, CategoryType, Optional[str]]] = []
    if "juha" in allowed_cats:
        row_defs.append(("juha", "juha", None))
    if "glavna_jed" in allowed_cats:
        if "vegi" in allowed_mains:
            row_defs.append(("vegi", "glavna_jed", "vegi"))
        if "riba" in allowed_mains:
            row_defs.append(("riba", "glavna_jed", "riba"))
        if "mesna" in allowed_mains:
            row_defs.append(("mesna", "glavna_jed", "mesna"))
        has_untagged = any(
            d.category == "glavna_jed" and not d.main_type and d.name_sl.strip()
            for day in days
            for d in day.dishes
        )
        if has_untagged:
            row_defs.append(("glavna jed", "glavna_jed", ""))
    if "sladica" in allowed_cats:
        row_defs.append(("sladica", "sladica", None))

    header_style = ParagraphStyle(
        "KitchenHeader",
        fontName="MenuSansBold",
        fontSize=12,
        leading=14,
        textColor=colors.white,
        alignment=TA_LEFT,
    )
    row_label_style = ParagraphStyle(
        "KitchenRowLabel",
        fontName="MenuSansBold",
        fontSize=11.5,
        leading=14,
        textColor=colors.HexColor("#1F2922"),
        alignment=TA_LEFT,
    )
    cell_style = ParagraphStyle(
        "KitchenCell",
        fontName="MenuSans",
        fontSize=10.8,
        leading=14,
        textColor=colors.HexColor("#1A1A1A"),
        alignment=TA_LEFT,
    )

    # Header row
    week_num_label = ""
    if menu.week_start:
        try:
            wn = date.fromisoformat(menu.week_start).isocalendar().week
            week_num_label = f"T{wn}"
        except ValueError:
            pass

    header_row = [Paragraph(escape(week_num_label), header_style)]
    for day in days:
        day_lbl = DAY_NAMES["sl"].get(day.day_key, day.day_key).lower()
        date_short = ""
        if day.date:
            try:
                dt = date.fromisoformat(day.date)
                date_short = dt.strftime("%d. %m.")
            except ValueError:
                pass
        hdr_html = f"{escape(day_lbl)}" + (
            f'<br/><font size="8.5" color="#D6E2D9">{escape(date_short)}</font>'
            if date_short
            else ""
        )
        header_row.append(Paragraph(hdr_html, header_style))

    table_data = [header_row]
    fit_cells: list[tuple[int, int]] = []
    riko_cells: list[tuple[int, int]] = []
    riko_img_tag = (
        f'<img src="{escape(str(RIKO_ICON_PATH))}" width="11" height="11" valign="middle"/> '
        if RIKO_ICON_PATH.exists()
        else '<font color="#1B2A52"><b>[RIKO]</b></font> '
    )

    for r_offset, (row_label, cat, mtype_filter) in enumerate(row_defs, start=1):
        row_cells = [Paragraph(escape(row_label), row_label_style)]
        for c_offset, day in enumerate(days, start=1):
            matching: list[str] = []
            has_fit = False
            has_riko = False
            for dish in day.dishes:
                if dish.category != cat:
                    continue
                if mtype_filter is not None and (dish.main_type or "") != mtype_filter:
                    continue
                name = dish.name_sl.strip()
                if name:
                    prefix = ""
                    if cat == "glavna_jed" and dish.is_fit:
                        has_fit = True
                        prefix += '<font color="#2E7D32">■</font> '
                    if cat == "glavna_jed" and dish.is_riko:
                        has_riko = True
                        prefix += riko_img_tag
                    matching.append(f"{prefix}{escape(name)}")
            if has_fit:
                fit_cells.append((c_offset, r_offset))
            elif has_riko:
                riko_cells.append((c_offset, r_offset))
            cell_html = "<br/><br/>".join(matching) if matching else ""
            row_cells.append(Paragraph(cell_html, cell_style))
        table_data.append(row_cells)

    label_col_w = 28 * mm
    day_col_w = (content_w - label_col_w) / len(days)
    col_widths = [label_col_w] + [day_col_w] * len(days)

    # Stretch row heights nicely to fill the landscape page while respecting content height
    available_h = page_h - 2 * margin_y - 18
    n_body_rows = max(1, len(row_defs))
    header_h = 13 * mm
    min_body_h = max(24 * mm, (available_h - header_h) / n_body_rows)

    tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#3D5A45")),
        ("BACKGROUND", (0, 1), (0, -1), colors.HexColor("#F5F6F4")),
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("VALIGN", (0, 1), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("GRID", (0, 0), (-1, -1), 0.7, colors.HexColor("#CFD5D0")),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, colors.HexColor("#2C4333")),
    ]
    # Subtle alternating row tint for readability
    for r_idx in range(1, len(table_data)):
        if r_idx % 2 == 0:
            style_cmds.append(("BACKGROUND", (1, r_idx), (-1, r_idx), colors.HexColor("#FAFBFA")))
    # Highlight Riko cells with a soft navy-blue tint and Fit cells with a soft green tint
    for col_i, row_i in riko_cells:
        style_cmds.append(("BACKGROUND", (col_i, row_i), (col_i, row_i), colors.HexColor("#EDF1F7")))
    for col_i, row_i in fit_cells:
        style_cmds.append(("BACKGROUND", (col_i, row_i), (col_i, row_i), colors.HexColor("#E4F1E5")))
    tbl.setStyle(TableStyle(style_cmds))

    _, actual_h = tbl.wrapOn(c, content_w, available_h)
    if actual_h < available_h and len(row_defs) > 0:
        # Expand body rows evenly to fill page height cleanly
        extra_per_row = (available_h - actual_h) / len(row_defs)
        row_heights = [None] + [None] * len(row_defs)
        # Measure natural heights and add extra padding
        natural_heights = tbl._rowHeights if hasattr(tbl, "_rowHeights") else None
        if natural_heights and len(natural_heights) == len(table_data):
            row_heights = [natural_heights[0]] + [
                h + extra_per_row for h in natural_heights[1:]
            ]
            tbl = Table(table_data, colWidths=col_widths, rowHeights=row_heights, repeatRows=1)
            tbl.setStyle(TableStyle(style_cmds))
            _, actual_h = tbl.wrapOn(c, content_w, available_h)

    draw_y = page_h - margin_y - 16 - actual_h
    if draw_y < margin_y:
        draw_y = margin_y
    tbl.drawOn(c, margin_x, draw_y)

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_list_pdf(
    menu: WeeklyMenu,
    settings: AppSettings,
    categories: list[CategoryType],
    main_types: Optional[list[str]] = None,
    orientation: str = "portrait",
    include_prices: bool = True,
    only_riko: bool = False,
) -> bytes:
    """Clean portrait A4 Slovenian PDF listing dishes, with selectable categories and prices."""
    _ensure_fonts()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    page_w, page_h = pagesize
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)

    margin_x = 18 * mm
    content_w = page_w - 2 * margin_x
    text_dark = colors.HexColor("#1A1A1A")
    text_muted = colors.HexColor("#555555")

    def draw_header() -> float:
        y = page_h - 20 * mm
        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 16)
        base_title = (menu.title.strip() or "Tedenski jedilnik").replace("—", "-").replace("–", "-")
        title = f"Riko - {base_title}" if only_riko else base_title
        c.drawString(margin_x, y, title)
        y -= 12

        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.setLineWidth(0.6)
        c.line(margin_x, y, page_w - margin_x, y)
        return y - 20

    curr_y = draw_header()
    bottom_limit = 18 * mm

    dish_style = ParagraphStyle(
        "ListDish",
        fontName="MenuSans",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    price_style = ParagraphStyle(
        "ListPrice",
        fontName="MenuSansBold",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )

    price_w = 0
    name_w = content_w - 8

    for day in menu.days:
        dishes = _filter_dishes(day, categories, "sl", main_types, only_riko, respect_for_general=True)
        if curr_y < bottom_limit + 35:
            c.showPage()
            curr_y = draw_header()

        day_label = DAY_NAMES["sl"].get(day.day_key, day.day_key)
        date_label = _format_display_date(day.date, "sl")
        header_str = f"{day_label}, {date_label}" if date_label else day_label

        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 11.5)
        c.drawString(margin_x, curr_y, header_str)
        curr_y -= 16

        if not dishes:
            c.setFillColor(text_muted)
            c.setFont("MenuSansItalic", 9.5)
            c.drawString(margin_x + 8, curr_y, "Ni jedi za izbrane kategorije.")
            curr_y -= 24
            continue

        for dish in dishes:
            if dish.category == "glavna_jed" and dish.main_type:
                cat_label = MAIN_TYPE_LABELS["sl"].get(dish.main_type, "Glavna jed")
            else:
                cat_label = CATEGORY_LABELS["sl"][dish.category]
            allergen_tags = ""
            if only_riko:
                tags: list[str] = []
                if dish.has_gluten:
                    tags.append('<font color="#8C5A2B"><b>[Gluten]</b></font>')
                if dish.is_spicy:
                    tags.append('<font color="#B43C32"><b>[Pekoče]</b></font>')
                if tags:
                    allergen_tags = "  " + " ".join(tags)
            full_text = f"<b>{escape(cat_label)}:</b> {escape(dish.name_sl.strip())}{allergen_tags}"
            p_name = Paragraph(full_text, dish_style)
            _, nh = p_name.wrap(name_w, 120)

            if curr_y - nh < bottom_limit:
                c.showPage()
                curr_y = draw_header()

            p_name.drawOn(c, margin_x + 6, curr_y - nh)
            curr_y -= nh + 6

        curr_y -= 20

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_list_pdf(
    menu: WeeklyMenu,
    settings: AppSettings,
    categories: list[CategoryType],
    main_types: Optional[list[str]] = None,
    orientation: str = "portrait",
    include_prices: bool = True,
    only_riko: bool = False,
) -> bytes:
    """Clean portrait A4 Slovenian PDF listing dishes, with selectable categories and prices."""
    _ensure_fonts()
    pagesize = landscape(A4) if orientation == "landscape" else A4
    page_w, page_h = pagesize
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)

    margin_x = 18 * mm
    content_w = page_w - 2 * margin_x
    text_dark = colors.HexColor("#1A1A1A")
    text_muted = colors.HexColor("#555555")

    def draw_header() -> float:
        y = page_h - 20 * mm
        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 16)
        base_title = (menu.title.strip() or "Tedenski jedilnik").replace("—", "-").replace("–", "-")
        title = f"Riko - {base_title}" if only_riko else base_title
        c.drawString(margin_x, y, title)
        y -= 12

        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.setLineWidth(0.6)
        c.line(margin_x, y, page_w - margin_x, y)
        return y - 20

    curr_y = draw_header()
    bottom_limit = 18 * mm

    dish_style = ParagraphStyle(
        "ListDish",
        fontName="MenuSans",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_LEFT,
    )
    price_style = ParagraphStyle(
        "ListPrice",
        fontName="MenuSansBold",
        fontSize=10,
        leading=13.5,
        textColor=text_dark,
        alignment=TA_RIGHT,
    )

    price_w = 0
    name_w = content_w - 8

    for day in menu.days:
        dishes = _filter_dishes(day, categories, "sl", main_types, only_riko, respect_for_general=True)
        if curr_y < bottom_limit + 35:
            c.showPage()
            curr_y = draw_header()

        day_label = DAY_NAMES["sl"].get(day.day_key, day.day_key)
        date_label = _format_display_date(day.date, "sl")
        header_str = f"{day_label}, {date_label}" if date_label else day_label

        c.setFillColor(text_dark)
        c.setFont("MenuSansBold", 11.5)
        c.drawString(margin_x, curr_y, header_str)
        curr_y -= 16

        if not dishes:
            c.setFillColor(text_muted)
            c.setFont("MenuSansItalic", 9.5)
            c.drawString(margin_x + 8, curr_y, "Ni jedi za izbrane kategorije.")
            curr_y -= 24
            continue

        for dish in dishes:
            if dish.category == "glavna_jed" and dish.main_type:
                cat_label = MAIN_TYPE_LABELS["sl"].get(dish.main_type, "Glavna jed")
            else:
                cat_label = CATEGORY_LABELS["sl"][dish.category]
            allergen_tags = ""
            if only_riko:
                tags: list[str] = []
                if dish.has_gluten:
                    tags.append('<font color="#8C5A2B"><b>[Gluten]</b></font>')
                if dish.is_spicy:
                    tags.append('<font color="#B43C32"><b>[Pekoče]</b></font>')
                if tags:
                    allergen_tags = "  " + " ".join(tags)
            full_text = f"<b>{escape(cat_label)}:</b> {escape(dish.name_sl.strip())}{allergen_tags}"
            p_name = Paragraph(full_text, dish_style)
            _, nh = p_name.wrap(name_w, 120)

            if curr_y - nh < bottom_limit:
                c.showPage()
                curr_y = draw_header()

            p_name.drawOn(c, margin_x + 6, curr_y - nh)
            curr_y -= nh + 6

        curr_y -= 20

    c.showPage()
    c.save()
    return buf.getvalue()
