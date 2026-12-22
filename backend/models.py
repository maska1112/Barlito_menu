from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

CategoryType = Literal["juha", "glavna_jed", "sladica"]
MainType = Literal["", "mesna", "vegi", "riba"]


class Dish(BaseModel):
    id: str
    category: CategoryType = "glavna_jed"
    main_type: MainType = ""
    is_fit: bool = False
    is_riko: bool = False
    for_general: bool = True
    has_gluten: bool = False
    is_spicy: bool = False
    name_sl: str = ""
    name_en: str = ""
    price: str = ""


class DayMenu(BaseModel):
    id: str
    day_key: str  # mon, tue, wed, thu, fri, sat, sun
    date: str = ""  # YYYY-MM-DD
    dishes: list[Dish] = Field(default_factory=list)


class WeeklyMenu(BaseModel):
    id: str
    title: str = ""
    week_start: str = ""  # YYYY-MM-DD
    days: list[DayMenu] = Field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""


class AppSettings(BaseModel):
    company_info: str = ""
    accent_color: str = "#8C6D46"
    logo_filename: Optional[str] = None


class PdfExportRequest(BaseModel):
    menu: WeeklyMenu
    doc_type: Literal["styled", "email", "list"] = "styled"
    language: Literal["sl", "en"] = "sl"
    categories: list[CategoryType] = Field(
        default_factory=lambda: ["juha", "glavna_jed", "sladica"]
    )
    main_types: list[Literal["mesna", "vegi", "riba"]] = Field(
        default_factory=lambda: ["mesna", "vegi", "riba"]
    )
    orientation: Literal["landscape", "portrait"] = "landscape"
    include_prices: bool = True
    only_riko: bool = False

