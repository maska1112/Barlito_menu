const DAY_LABELS_SL = {
  mon: "Ponedeljek",
  tue: "Torek",
  wed: "Sreda",
  thu: "Četrtek",
  fri: "Petek",
  sat: "Sobota",
  sun: "Nedelja",
};

const CATEGORY_LABELS_SL = {
  juha: "Juha",
  glavna_jed: "Glavna jed",
  sladica: "Sladica",
};

const MAIN_TYPE_LABELS_SL = {
  mesna: "Mesna",
  vegi: "Vegi",
  riba: "Riba",
  "": "Brez oznake",
};

const WEEKDAYS_5 = ["mon", "tue", "wed", "thu", "fri"];
const WEEKDAYS_7 = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

let currentMenu = null;
let currentSettings = null;
let previewBlobUrl = null;
let previewDebounceTimer = null;
let dragState = null;
let pendingFocusDishId = null;

function uid() {
  return Math.random().toString(36).slice(2, 10);
}

function getMonday(d) {
  const dt = new Date(d.getTime());
  const day = dt.getDay();
  const diff = dt.getDate() - day + (day === 0 ? -6 : 1);
  dt.setDate(diff);
  return dt;
}

function toIsoDate(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatSlDateShort(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  return `${Number(d)}. ${Number(m)}.`;
}

function formatSlDateFull(iso) {
  if (!iso) return "";
  const [y, m, d] = iso.split("-");
  return `${Number(d)}. ${Number(m)}. ${y}`;
}

function getIsoWeekNumber(dateStr) {
  const d = new Date(dateStr + "T00:00:00");
  d.setUTCDate(d.getUTCDate() + 4 - (d.getUTCDay() || 7));
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  return Math.ceil(((d - yearStart) / 86400000 + 1) / 7);
}

function createEmptyMenu(includeWeekend = false) {
  const monday = getMonday(new Date());
  const weekStart = toIsoDate(monday);
  const keys = includeWeekend ? WEEKDAYS_7 : WEEKDAYS_5;
  const days = keys.map((key, idx) => {
    const dt = new Date(monday.getTime());
    dt.setDate(monday.getDate() + idx);
    return {
      id: uid(),
      day_key: key,
      date: toIsoDate(dt),
      dishes: [],
    };
  });
  const endDate = days[days.length - 1].date;
  const weekNum = getIsoWeekNumber(weekStart);
  return {
    id: uid(),
    title: `Teden ${weekNum} (${formatSlDateShort(weekStart)} – ${formatSlDateFull(endDate)})`,
    week_start: weekStart,
    days,
    created_at: "",
    updated_at: "",
  };
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(el._timer);
  el._timer = setTimeout(() => el.classList.add("hidden"), 3200);
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });
  if (tabName === "export") {
    updateValidationWarnings();
    refreshPdfPreview();
  } else if (tabName === "saved") {
    loadSavedMenusList();
  }
}

const DRAFT_STORAGE_KEY = "barlito_menu_draft_v1";
const SAVED_MENUS_KEY = "barlito_saved_menus_v1";
const AUTH_TOKEN_KEY = "barlito_auth_token_v1";

function loadLocalSavedMenus() {
  try {
    const raw = localStorage.getItem(SAVED_MENUS_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch (_) {
    return {};
  }
}

function saveLocalMenuCopy(menu) {
  try {
    if (!menu || !menu.id) return;
    const all = loadLocalSavedMenus();
    all[menu.id] = menu;
    localStorage.setItem(SAVED_MENUS_KEY, JSON.stringify(all));
  } catch (_) {}
}

function deleteLocalMenuCopy(menuId) {
  try {
    const all = loadLocalSavedMenus();
    delete all[menuId];
    localStorage.setItem(SAVED_MENUS_KEY, JSON.stringify(all));
  } catch (_) {}
}

function getAuthToken() {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY) || "";
  } catch (_) {
    return "";
  }
}

function setAuthToken(tok) {
  try {
    if (tok) localStorage.setItem(AUTH_TOKEN_KEY, tok);
    else localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch (_) {}
}

const _origFetch = window.fetch.bind(window);
window.fetch = (input, init = {}) => {
  const url = typeof input === "string" ? input : input?.url || "";
  if (url.startsWith("/api/")) {
    const tok = getAuthToken();
    const headers = new Headers(init.headers || {});
    if (tok && !headers.has("X-Auth-Token")) {
      headers.set("X-Auth-Token", tok);
    }
    return _origFetch(input, { ...init, headers, credentials: "same-origin" });
  }
  return _origFetch(input, init);
};

function saveDraft() {
  try {
    if (currentMenu) {
      localStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(currentMenu));
    }
  } catch (_) {}
}

function loadDraft() {
  try {
    const raw = localStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && Array.isArray(parsed.days)) return parsed;
  } catch (_) {}
  return null;
}

function renderEditor() {
  saveDraft();
  document.getElementById("menu-title").value = currentMenu.title || "";
  document.getElementById("week-start").value = currentMenu.week_start || "";

  const container = document.getElementById("days-container");
  container.innerHTML = "";

  currentMenu.days.forEach((day, dayIdx) => {
    const card = document.createElement("div");
    card.className = "day-card";

    const header = document.createElement("div");
    header.className = "day-header";

    const titleWrap = document.createElement("div");
    titleWrap.className = "day-title";
    const h3 = document.createElement("h3");
    h3.textContent = DAY_LABELS_SL[day.day_key] || day.day_key;
    const dateInput = document.createElement("input");
    dateInput.type = "date";
    dateInput.className = "day-date-input";
    dateInput.value = day.date || "";
    dateInput.addEventListener("change", (e) => {
      currentMenu.days[dayIdx].date = e.target.value;
    });
    titleWrap.append(h3, dateInput);

    const quickAdd = document.createElement("div");
    quickAdd.className = "quick-add";
    [
      ["juha", "", "+ Juha"],
      ["glavna_jed", "vegi", "+ Vegi"],
      ["glavna_jed", "riba", "+ Riba"],
      ["glavna_jed", "mesna", "+ Mesna"],
      ["sladica", "", "+ Sladica"],
    ].forEach(([cat, mtype, label]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-secondary btn-sm";
      btn.textContent = label;
      btn.addEventListener("click", () => {
        const newId = uid();
        pendingFocusDishId = newId;
        currentMenu.days[dayIdx].dishes.push({
          id: newId,
          category: cat,
          main_type: mtype,
          is_fit: false,
          is_riko: false,
          for_general: true,
          has_gluten: false,
          is_spicy: false,
          name_sl: "",
          name_en: "",
          price: "",
        });
        renderEditor();
      });
      quickAdd.appendChild(btn);
    });

    header.append(titleWrap, quickAdd);
    card.appendChild(header);

    const list = document.createElement("div");
    list.className = "dish-list";

    if (day.dishes.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-day";
      empty.textContent = "Ta dan še nima jedi. Dodajte jed z zgornjimi gumbi.";
      list.appendChild(empty);
    } else {
      day.dishes.forEach((dish, dishIdx) => {
        const row = document.createElement("div");
        row.className = "dish-row";
        if (!dish.name_sl.trim()) {
          row.classList.add("missing-sl");
        }
        row.draggable = true;

        row.addEventListener("dragstart", (e) => {
          // Avoid starting drag if user is selecting text inside an input
          if (e.target && e.target.tagName === "INPUT") {
            e.preventDefault();
            return;
          }
          dragState = { dayIdx, dishIdx };
          row.classList.add("dragging");
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", `${dayIdx}:${dishIdx}`);
        });

        row.addEventListener("dragend", () => {
          dragState = null;
          row.classList.remove("dragging");
          list.querySelectorAll(".drag-over").forEach((el) => el.classList.remove("drag-over"));
        });

        row.addEventListener("dragover", (e) => {
          if (!dragState || dragState.dayIdx !== dayIdx || dragState.dishIdx === dishIdx) return;
          e.preventDefault();
          e.dataTransfer.dropEffect = "move";
          row.classList.add("drag-over");
        });

        row.addEventListener("dragleave", () => {
          row.classList.remove("drag-over");
        });

        row.addEventListener("drop", (e) => {
          e.preventDefault();
          row.classList.remove("drag-over");
          if (!dragState || dragState.dayIdx !== dayIdx || dragState.dishIdx === dishIdx) return;
          const dishesArr = currentMenu.days[dayIdx].dishes;
          const [moved] = dishesArr.splice(dragState.dishIdx, 1);
          dishesArr.splice(dishIdx, 0, moved);
          dragState = null;
          saveDraft();
          renderEditor();
        });

        const handle = document.createElement("span");
        handle.className = "drag-handle";
        handle.title = "Povlecite z miško za spremembo vrstnega reda";
        handle.textContent = "⋮⋮";

        const badge = document.createElement("span");
        badge.className = "dish-badge";
        if (dish.category === "glavna_jed" && dish.main_type) {
          badge.textContent = MAIN_TYPE_LABELS_SL[dish.main_type] || "Glavna jed";
        } else {
          badge.textContent = CATEGORY_LABELS_SL[dish.category] || dish.category;
        }

        const fitLabel = document.createElement("label");
        fitLabel.className = "fit-toggle";
        fitLabel.title = "Označi kot Fit jed (samo za glavne jedi)";
        const fitCb = document.createElement("input");
        fitCb.type = "checkbox";
        fitCb.checked = dish.category === "glavna_jed" && Boolean(dish.is_fit);
        fitCb.disabled = dish.category !== "glavna_jed";
        fitLabel.classList.toggle("disabled", dish.category !== "glavna_jed");
        fitCb.addEventListener("change", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].is_fit = e.target.checked;
          saveDraft();
        });
        fitLabel.append(fitCb, document.createTextNode("Fit"));

        const rikoLabel = document.createElement("label");
        rikoLabel.className = "fit-toggle riko-toggle";
        rikoLabel.title = "Označi kot Riko jed (samo za glavne jedi)";
        const rikoCb = document.createElement("input");
        rikoCb.type = "checkbox";
        rikoCb.checked = dish.category === "glavna_jed" && Boolean(dish.is_riko);
        rikoCb.disabled = dish.category !== "glavna_jed";
        rikoLabel.classList.toggle("disabled", dish.category !== "glavna_jed");
        rikoCb.addEventListener("change", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].is_riko = e.target.checked;
          saveDraft();
        });
        rikoLabel.append(rikoCb, document.createTextNode("Riko"));

        const genLabel = document.createElement("label");
        genLabel.className = "fit-toggle general-toggle";
        genLabel.title = "Prikaži na splošnih menijih (odkljukajte, če je jed samo za Riko)";
        const genCb = document.createElement("input");
        genCb.type = "checkbox";
        genCb.checked = dish.category === "glavna_jed" ? dish.for_general !== false : true;
        genCb.disabled = dish.category !== "glavna_jed";
        genLabel.classList.toggle("disabled", dish.category !== "glavna_jed");
        genCb.addEventListener("change", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].for_general = e.target.checked;
          saveDraft();
        });
        genLabel.append(genCb, document.createTextNode("Za vse"));

        const glutenLabel = document.createElement("label");
        glutenLabel.className = "fit-toggle gluten-toggle";
        glutenLabel.title = "Alergen Gluten (prikaže se na Riko izvozu)";
        const glutenCb = document.createElement("input");
        glutenCb.type = "checkbox";
        glutenCb.checked = dish.category === "glavna_jed" && Boolean(dish.has_gluten);
        glutenCb.disabled = dish.category !== "glavna_jed";
        glutenLabel.classList.toggle("disabled", dish.category !== "glavna_jed");
        glutenCb.addEventListener("change", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].has_gluten = e.target.checked;
          saveDraft();
        });
        glutenLabel.append(glutenCb, document.createTextNode("Gluten"));

        const spicyLabel = document.createElement("label");
        spicyLabel.className = "fit-toggle spicy-toggle";
        spicyLabel.title = "Oznaka Pekoče (prikaže se na Riko izvozu)";
        const spicyCb = document.createElement("input");
        spicyCb.type = "checkbox";
        spicyCb.checked = dish.category === "glavna_jed" && Boolean(dish.is_spicy);
        spicyCb.disabled = dish.category !== "glavna_jed";
        spicyLabel.classList.toggle("disabled", dish.category !== "glavna_jed");
        spicyCb.addEventListener("change", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].is_spicy = e.target.checked;
          saveDraft();
        });
        spicyLabel.append(spicyCb, document.createTextNode("Pekoče"));

        const slInput = document.createElement("input");
        slInput.type = "text";
        slInput.name = `dish_sl_${dayIdx}_${dishIdx}`;
        slInput.autocomplete = "off";
        slInput.setAttribute("data-lpignore", "true");
        slInput.placeholder = "Slovensko ime jedi *";
        slInput.value = dish.name_sl || "";

        const enInput = document.createElement("input");
        enInput.type = "text";
        enInput.name = `dish_en_${dayIdx}_${dishIdx}`;
        enInput.autocomplete = "off";
        enInput.setAttribute("data-lpignore", "true");
        enInput.placeholder = "Angleško ime jedi (English)";
        enInput.value = dish.name_en || "";
        let enManuallyEdited = Boolean((dish.name_en || "").trim());
        let lastAutoSl = "";
        enInput.addEventListener("input", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].name_en = e.target.value;
          enManuallyEdited = Boolean(e.target.value.trim());
          saveDraft();
        });

        let slTranslateTimer = null;
        const triggerAutoTranslate = async () => {
          const autoEnabled = document.getElementById("toggle-auto-translate")?.checked;
          const slText = (currentMenu.days[dayIdx].dishes[dishIdx].name_sl || "").trim();
          const enText = (currentMenu.days[dayIdx].dishes[dishIdx].name_en || "").trim();
          if (!autoEnabled || !slText) return;
          if (enManuallyEdited && enText) return;
          if (slText === lastAutoSl && enText) return;
          const translated = await translateSingleText(slText);
          const latestSl = (currentMenu.days[dayIdx].dishes[dishIdx].name_sl || "").trim();
          if (translated && latestSl === slText && !enManuallyEdited) {
            lastAutoSl = slText;
            currentMenu.days[dayIdx].dishes[dishIdx].name_en = translated;
            enInput.value = translated;
            saveDraft();
          }
        };

        slInput.addEventListener("input", (e) => {
          currentMenu.days[dayIdx].dishes[dishIdx].name_sl = e.target.value;
          row.classList.toggle("missing-sl", !e.target.value.trim());
          saveDraft();
          clearTimeout(slTranslateTimer);
          slTranslateTimer = setTimeout(triggerAutoTranslate, 1300);
        });
        slInput.addEventListener("blur", () => {
          clearTimeout(slTranslateTimer);
          triggerAutoTranslate();
        });

        const rmBtn = document.createElement("button");
        rmBtn.type = "button";
        rmBtn.className = "btn-remove-dish";
        rmBtn.title = "Odstrani jed";
        rmBtn.textContent = "×";
        rmBtn.addEventListener("click", () => {
          currentMenu.days[dayIdx].dishes.splice(dishIdx, 1);
          renderEditor();
        });

        const mainLine = document.createElement("div");
        mainLine.className = "dish-main-line";
        mainLine.append(handle, badge, slInput, enInput, rmBtn);
        row.appendChild(mainLine);

        if (pendingFocusDishId && dish.id === pendingFocusDishId) {
          pendingFocusDishId = null;
          requestAnimationFrame(() => {
            slInput.scrollIntoView({ block: "nearest", behavior: "smooth" });
            slInput.focus();
          });
        }

        if (dish.category === "glavna_jed") {
          const optsLine = document.createElement("div");
          optsLine.className = "dish-options-line";
          const optsLbl = document.createElement("span");
          optsLbl.className = "dish-options-label";
          optsLbl.textContent = "Možnosti:";
          optsLine.append(optsLbl, fitLabel, rikoLabel, genLabel, glutenLabel, spicyLabel);
          row.appendChild(optsLine);
        }
        list.appendChild(row);
      });
    }

    card.appendChild(list);
    container.appendChild(card);
  });
}

function getExportOptions() {
  const preset = document.querySelector('input[name="export-preset"]:checked')?.value || "styled_sl";
  const categories = Array.from(document.querySelectorAll(".export-cat:checked")).map(
    (cb) => cb.value
  );
  const main_types = Array.from(document.querySelectorAll(".export-main-type:checked")).map(
    (cb) => cb.value
  );
  const orientation = document.getElementById("export-orientation")?.value || "landscape";
  const include_prices = document.getElementById("export-include-prices")?.checked ?? true;
  if (preset === "styled_en") {
    return { doc_type: "styled", language: "en", categories, main_types, orientation, include_prices };
  }
  if (preset === "email_sl") {
    return { doc_type: "email", language: "sl", categories, main_types, orientation, include_prices };
  }
  if (preset === "list_sl") {
    return { doc_type: "list", language: "sl", categories, main_types, orientation, include_prices, only_riko: false };
  }
  if (preset === "riko_sl") {
    return {
      doc_type: "list",
      language: "sl",
      categories: ["glavna_jed"],
      main_types,
      orientation,
      include_prices,
      only_riko: true,
    };
  }
  return { doc_type: "styled", language: "sl", categories, main_types, orientation, include_prices, only_riko: false };
}

function updateValidationWarnings() {
  const box = document.getElementById("validation-box");
  const { language, categories } = getExportOptions();
  const catSet = new Set(categories);

  const emptyNames = [];
  const missingEn = [];

  currentMenu.days.forEach((day) => {
    const dayLbl = DAY_LABELS_SL[day.day_key] || day.day_key;
    day.dishes.forEach((dish) => {
      if (!catSet.has(dish.category)) return;
      const sl = (dish.name_sl || "").trim();
      const en = (dish.name_en || "").trim();
      if (!sl) {
        emptyNames.push(`${dayLbl} (${CATEGORY_LABELS_SL[dish.category]})`);
      } else if (!en) {
        missingEn.push(`${dayLbl}: »${sl}«`);
      }
    });
  });

  if (categories.length === 0) {
    box.innerHTML = "<strong>Izberite vsaj eno kategorijo jedi za izvoz.</strong>";
    box.classList.remove("hidden");
    return;
  }

  if (emptyNames.length === 0 && missingEn.length === 0) {
    box.classList.add("hidden");
    box.innerHTML = "";
    return;
  }

  let html = "<strong>Opozorilo pred izvozom:</strong><ul>";
  if (emptyNames.length > 0) {
    html += `<li>Prazna slovenska imena jedi (${emptyNames.length}): ${emptyNames.slice(0, 4).join(", ")}${emptyNames.length > 4 ? " …" : ""}</li>`;
  }
  if (missingEn.length > 0) {
    const note = language === "en" ? " (v angleškem PDF-ju ne bodo prikazane!)" : "";
    html += `<li>Manjkajoči angleški prevodi (${missingEn.length})${note}: ${missingEn.slice(0, 4).join(", ")}${missingEn.length > 4 ? " …" : ""}</li>`;
  }
  html += "</ul>";
  box.innerHTML = html;
  box.classList.remove("hidden");
}

async function refreshPdfPreview() {
  const opts = getExportOptions();
  const statusEl = document.getElementById("preview-status");
  if (opts.categories.length === 0) {
    statusEl.textContent = "Izberite vsaj eno kategorijo.";
    return;
  }

  statusEl.textContent = "Pripravljam predogled …";
  try {
    const res = await fetch("/api/preview-pdf", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        menu: currentMenu,
        ...opts,
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Napaka pri pripravi PDF-ja.");
    }
    const data = await res.json();
    const tok = getAuthToken();
    const sep = data.url.includes("?") ? "&" : "?";
    document.getElementById("pdf-preview-frame").src = tok
      ? `${data.url}${sep}token=${encodeURIComponent(tok)}`
      : data.url;
    statusEl.textContent = "Predogled posodobljen";
  } catch (err) {
    statusEl.textContent = err.message;
  }
}

function getMenuDateTag(menu) {
  const dates = (menu.days || []).map((d) => d.date).filter(Boolean);
  if (dates.length >= 2) {
    const fmt = (iso) => {
      const [y, m, d] = iso.split("-");
      return `${Number(d)}.${Number(m)}.`;
    };
    const [endY] = dates[dates.length - 1].split("-");
    return `${fmt(dates[0])}-${fmt(dates[dates.length - 1])}${endY}`;
  }
  if (dates.length === 1) {
    const [y, m, d] = dates[0].split("-");
    return `${Number(d)}.${Number(m)}.${y}`;
  }
  return menu.week_start || "teden";
}

async function downloadPdf() {
  const opts = getExportOptions();
  if (opts.categories.length === 0) {
    showToast("Izberite vsaj eno kategorijo jedi.");
    return;
  }

  try {
    const res = await fetch("/api/export-pdf?download=1", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        menu: currentMenu,
        ...opts,
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Napaka pri prenosu PDF-ja.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const dateTag = getMenuDateTag(currentMenu);
    if (opts.doc_type === "email") {
      a.download = `Kuhinja_${dateTag}.pdf`;
    } else if (opts.doc_type === "list") {
      a.download = opts.only_riko ? `Riko_${dateTag}.pdf` : `Zunanji_${dateTag}.pdf`;
    } else {
      a.download = opts.language === "en" ? `BRAGG_ANG_${dateTag}.pdf` : `BRAGG_SLO_${dateTag}.pdf`;
    }
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showToast("PDF je prenesen.");
  } catch (err) {
    showToast(err.message);
  }
}

async function translateFromBrowser(slText) {
  // Try Google Translate directly from browser (works even if local backend is offline/sandboxed)
  try {
    const url =
      "https://translate.googleapis.com/translate_a/single?client=gtx&sl=sl&tl=en&dt=t&q=" +
      encodeURIComponent(slText);
    const res = await fetch(url);
    if (res.ok) {
      const data = await res.json();
      if (Array.isArray(data) && Array.isArray(data[0])) {
        const joined = data[0]
          .map((seg) => (Array.isArray(seg) ? seg[0] || "" : ""))
          .join("")
          .trim();
        if (joined) {
          return joined.charAt(0).toUpperCase() + joined.slice(1);
        }
      }
    }
  } catch (_) {}

  // Fallback: MyMemory free translation API
  try {
    const url =
      "https://api.mymemory.translated.net/get?q=" +
      encodeURIComponent(slText) +
      "&langpair=sl|en";
    const res = await fetch(url);
    if (res.ok) {
      const data = await res.json();
      const txt = (data?.responseData?.translatedText || "").trim();
      if (txt) {
        return txt.charAt(0).toUpperCase() + txt.slice(1);
      }
    }
  } catch (_) {}

  return "";
}

async function translateSingleText(slText) {
  let backendFallback = "";
  try {
    const res = await fetch("/api/translate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ texts: [slText] }),
    });
    if (res.ok) {
      const data = await res.json();
      const item = data.translations?.[0];
      if (item && (item.source === "cache" || item.source === "online") && item.translated_text) {
        return item.translated_text;
      }
      backendFallback = item?.translated_text || "";
    }
  } catch (_) {}

  const browserTr = await translateFromBrowser(slText);
  if (browserTr) {
    fetch("/api/translate/cache", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_text: slText, translated_text: browserTr }),
    }).catch(() => {});
    return browserTr;
  }

  return backendFallback;
}

async function translateAllMissing() {
  const targets = [];
  currentMenu.days.forEach((day, dayIdx) => {
    day.dishes.forEach((dish, dishIdx) => {
      if ((dish.name_sl || "").trim() && !(dish.name_en || "").trim()) {
        targets.push({ dayIdx, dishIdx, text: dish.name_sl.trim() });
      }
    });
  });
  if (targets.length === 0) {
    showToast("Vse jedi že imajo angleški prevod.");
    return;
  }
  showToast(`Prevajam ${targets.length} jedi …`);
  let count = 0;
  for (const t of targets) {
    const tr = await translateSingleText(t.text);
    if (tr) {
      currentMenu.days[t.dayIdx].dishes[t.dishIdx].name_en = tr;
      count += 1;
    }
  }
  renderEditor();
  showToast(`Prevedenih jedi: ${count}. Preverite prevode.`);
}

async function saveCurrentMenu() {
  saveLocalMenuCopy(currentMenu);
  try {
    const res = await fetch("/api/menus", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(currentMenu),
    });
    if (!res.ok) throw new Error("Shranjevanje ni uspelo.");
    currentMenu = await res.json();
    saveLocalMenuCopy(currentMenu);
    showToast("Tedenski meni je shranjen.");
  } catch (err) {
    showToast(err.message);
  }
}

async function loadSavedMenusList() {
  const listEl = document.getElementById("saved-menus-list");
  listEl.innerHTML = '<p class="muted">Nalagam …</p>';
  try {
    const [res, statusRes] = await Promise.all([
      fetch("/api/menus"),
      fetch("/api/storage-status").catch(() => null),
    ]);
    let storageBanner = "";
    if (statusRes && statusRes.ok) {
      const st = await statusRes.json();
      if (st.mongodb_configured && st.mongodb_ok === false) {
        storageBanner = `<div class="alert alert-warning"><strong>Povezava z MongoDB bazo ni uspela:</strong> ${st.error || "Preverite MONGODB_URI."}</div>`;
      } else if (!st.mongodb_configured) {
        storageBanner = `<div class="alert alert-warning">Strežnik trenutno nima nastavljene MongoDB baze (<code>MONGODB_URI</code>), zato se meniji med različnimi računalniki ne delijo.</div>`;
      }
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      storageBanner += `<div class="alert alert-warning">Napaka strežnika pri branju menijev: ${err.detail || res.status}</div>`;
    }
    const data = res.ok ? await res.json() : { menus: [] };
    const serverMenus = data.menus || [];
    const serverIds = new Set(serverMenus.map((m) => m.id));
    const localMap = loadLocalSavedMenus();

    const byId = new Map();
    Object.values(localMap).forEach((m) => {
      const dishCount = (m.days || []).reduce((acc, d) => acc + (d.dishes || []).length, 0);
      byId.set(m.id, {
        id: m.id,
        title: m.title || "Neimenovan meni",
        week_start: m.week_start || "",
        updated_at: m.updated_at || "",
        day_count: (m.days || []).length,
        dish_count: dishCount,
      });
    });
    serverMenus.forEach((m) => byId.set(m.id, m));

    const merged = Array.from(byId.values()).sort((a, b) =>
      (b.updated_at || "").localeCompare(a.updated_at || "")
    );

    if (merged.length === 0) {
      listEl.innerHTML = storageBanner + '<p class="muted">Še nimate shranjenih menijev.</p>';
      return;
    }
    listEl.innerHTML = storageBanner;
    const unsyncedLocal = Object.values(localMap).filter((m) => !serverIds.has(m.id));
    if (unsyncedLocal.length > 0 && res.ok) {
      const syncWrap = document.createElement("div");
      syncWrap.className = "alert alert-warning";
      syncWrap.innerHTML = `<strong>${unsyncedLocal.length} shranjen(ih) menijev je samo v tem brskalniku.</strong> `;
      const syncBtn = document.createElement("button");
      syncBtn.type = "button";
      syncBtn.className = "btn btn-primary btn-sm";
      syncBtn.textContent = "Shrani v bazo za vse računalnike";
      syncBtn.addEventListener("click", async () => {
        for (const m of unsyncedLocal) {
          await fetch("/api/menus", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(m),
          });
        }
        showToast("Meniji so sinhronizirani v bazo.");
        loadSavedMenusList();
      });
      syncWrap.appendChild(syncBtn);
      listEl.appendChild(syncWrap);
    }
    merged.forEach((m) => {
      const item = document.createElement("div");
      item.className = "saved-item";

      const info = document.createElement("div");
      info.innerHTML = `<strong>${m.title || "Neimenovan meni"}</strong>
        <div class="saved-meta">Št. dni: ${m.day_count} | Št. jedi: ${m.dish_count} | Posodobljeno: ${(m.updated_at || "").replace("T", " ").replace("+00:00", "")}</div>`;

      const actions = document.createElement("div");
      actions.className = "action-group";

      const openBtn = document.createElement("button");
      openBtn.className = "btn btn-primary btn-sm";
      openBtn.textContent = "Odpri meni";
      openBtn.addEventListener("click", async () => {
        const r = await fetch(`/api/menus/${m.id}`);
        if (r.ok) {
          currentMenu = await r.json();
          saveLocalMenuCopy(currentMenu);
          renderEditor();
          switchTab("editor");
          showToast("Meni je naložen.");
        } else if (localMap[m.id]) {
          currentMenu = localMap[m.id];
          renderEditor();
          switchTab("editor");
          showToast("Meni je naložen iz brskalnika.");
        }
      });

      const delBtn = document.createElement("button");
      delBtn.className = "btn btn-danger btn-sm";
      delBtn.textContent = "Izbriši";
      delBtn.addEventListener("click", async () => {
        if (!confirm(`Ali res želite izbrisati meni »${m.title}«?`)) return;
        deleteLocalMenuCopy(m.id);
        await fetch(`/api/menus/${m.id}`, { method: "DELETE" }).catch(() => {});
        showToast("Meni je izbrisan.");
        loadSavedMenusList();
      });

      actions.append(openBtn, delBtn);
      item.append(info, actions);
      listEl.appendChild(item);
    });
  } catch (err) {
    listEl.innerHTML = '<p class="muted">Napaka pri nalaganju shranjenih menijev.</p>';
  }
}

async function loadSettings() {
  const res = await fetch("/api/settings");
  currentSettings = await res.json();
  document.getElementById("set-company-info").value = currentSettings.company_info || "";
  document.getElementById("set-accent").value = currentSettings.accent_color || "#8C6D46";
  document.getElementById("set-accent-hex").textContent = currentSettings.accent_color || "#8C6D46";
  renderLogoPreview(currentSettings.has_logo, currentSettings.logo_url);
}

function renderLogoPreview(hasLogo, logoUrl) {
  const box = document.getElementById("logo-preview-box");
  const delBtn = document.getElementById("btn-delete-logo");
  if (hasLogo && logoUrl) {
    box.innerHTML = `<img src="${logoUrl}?t=${Date.now()}" alt="Logotip podjetja" />`;
    delBtn.classList.remove("hidden");
  } else {
    box.innerHTML = '<span class="muted">Logotip še ni naložen.</span>';
    delBtn.classList.add("hidden");
  }
}

function schedulePreviewRefresh() {
  updateValidationWarnings();
  clearTimeout(previewDebounceTimer);
  previewDebounceTimer = setTimeout(refreshPdfPreview, 250);
}

function bindEvents() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("menu-title").addEventListener("input", (e) => {
    currentMenu.title = e.target.value;
  });

  document.getElementById("week-start").addEventListener("change", (e) => {
    const val = e.target.value;
    if (!val) return;
    currentMenu.week_start = val;
    const base = new Date(val + "T00:00:00");
    currentMenu.days.forEach((d, idx) => {
      const dt = new Date(base.getTime());
      dt.setDate(base.getDate() + idx);
      d.date = toIsoDate(dt);
    });
    const endIso = currentMenu.days[currentMenu.days.length - 1].date;
    const wn = getIsoWeekNumber(val);
    currentMenu.title = `Teden ${wn} (${formatSlDateShort(val)} – ${formatSlDateFull(endIso)})`;
    renderEditor();
  });

  document.getElementById("btn-save-menu").addEventListener("click", saveCurrentMenu);
  document.getElementById("btn-translate-missing").addEventListener("click", translateAllMissing);
  document.getElementById("btn-new-menu").addEventListener("click", () => {
    currentMenu = createEmptyMenu(false);
    document.getElementById("import-warnings").classList.add("hidden");
    renderEditor();
    showToast("Ustvarjen je nov prazen tedenski meni.");
  });

  document.getElementById("btn-go-export").addEventListener("click", () => {
    switchTab("export");
  });

  // Excel import
  const excelInput = document.getElementById("excel-file-input");
  document.getElementById("btn-import-excel").addEventListener("click", () => excelInput.click());
  excelInput.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await fetch("/api/import-excel", { method: "POST", body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Uvoz ni uspel.");
      currentMenu = data.menu;
      renderEditor();

      const warnEl = document.getElementById("import-warnings");
      if (data.warnings && data.warnings.length > 0) {
        warnEl.innerHTML =
          "<strong>Opozorila pri uvozu (preverite in po potrebi popravite):</strong><ul>" +
          data.warnings.map((w) => `<li>${w}</li>`).join("") +
          "</ul>";
        warnEl.classList.remove("hidden");
      } else {
        warnEl.classList.add("hidden");
      }
      showToast("Excel meni je uvožen. Preglejte in po potrebi popravite podatke.");
    } catch (err) {
      const warnEl = document.getElementById("import-warnings");
      if (warnEl) {
        warnEl.innerHTML = `<strong>Napaka pri uvozu Excel datoteke:</strong> ${err.message}`;
        warnEl.classList.remove("hidden");
      }
      showToast(err.message);
    } finally {
      excelInput.value = "";
    }
  });

  // Export controls
  document.querySelectorAll('input[name="export-preset"]').forEach((r) => {
    r.addEventListener("change", () => {
      const orientSel = document.getElementById("export-orientation");
      if (orientSel) {
        orientSel.value = r.value === "list_sl" || r.value === "riko_sl" ? "portrait" : "landscape";
      }
      schedulePreviewRefresh();
    });
  });
  document.getElementById("export-include-prices")?.addEventListener("change", schedulePreviewRefresh);
  document.querySelectorAll(".export-cat").forEach((cb) => {
    cb.addEventListener("change", () => {
      const hasMain = document.querySelector('.export-cat[value="glavna_jed"]')?.checked;
      document.getElementById("main-type-subfilters")?.classList.toggle("hidden", !hasMain);
      schedulePreviewRefresh();
    });
  });
  document.querySelectorAll(".export-main-type").forEach((cb) => {
    cb.addEventListener("change", schedulePreviewRefresh);
  });
  document.getElementById("export-orientation")?.addEventListener("change", schedulePreviewRefresh);
  document.querySelectorAll(".chip[data-cats]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const wanted = new Set(chip.dataset.cats.split(","));
      document.querySelectorAll(".export-cat").forEach((cb) => {
        cb.checked = wanted.has(cb.value);
      });
      document
        .getElementById("main-type-subfilters")
        ?.classList.toggle("hidden", !wanted.has("glavna_jed"));
      schedulePreviewRefresh();
    });
  });

  document.getElementById("btn-refresh-preview").addEventListener("click", refreshPdfPreview);
  document.getElementById("btn-download-pdf").addEventListener("click", downloadPdf);
  document.getElementById("btn-refresh-saved").addEventListener("click", loadSavedMenusList);

  // Settings
  document.getElementById("set-accent").addEventListener("input", (e) => {
    document.getElementById("set-accent-hex").textContent = e.target.value;
  });

  document.getElementById("btn-save-settings").addEventListener("click", async () => {
    const payload = {
      company_info: document.getElementById("set-company-info").value,
      accent_color: document.getElementById("set-accent").value,
    };
    const res = await fetch("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      currentSettings = await res.json();
      showToast("Nastavitve so shranjene.");
    }
  });

  const logoInput = document.getElementById("logo-file-input");
  document.getElementById("btn-upload-logo").addEventListener("click", () => logoInput.click());
  logoInput.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/settings/logo", { method: "POST", body: fd });
    const data = await res.json();
    if (res.ok) {
      renderLogoPreview(data.has_logo, data.logo_url);
      showToast("Logotip je naložen.");
    } else {
      showToast(data.detail || "Napaka pri nalaganju logotipa.");
    }
    logoInput.value = "";
  });

  document.getElementById("btn-delete-logo").addEventListener("click", async () => {
    const res = await fetch("/api/settings/logo", { method: "DELETE" });
    if (res.ok) {
      renderLogoPreview(false, null);
      showToast("Logotip je odstranjen.");
    }
  });
}

async function checkAuthAndBoot() {
  const res = await fetch("/api/auth/status");
  const status = await res.json();
  const overlay = document.getElementById("auth-overlay");
  const logoutBtn = document.getElementById("btn-logout");

  if (status.authenticated) {
    overlay.classList.add("hidden");
    logoutBtn.classList.remove("hidden");
    await loadSettings();
    return;
  }

  logoutBtn.classList.add("hidden");
  overlay.classList.remove("hidden");
  const isSetup = !status.configured;
  document.getElementById("auth-title").textContent = isSetup
    ? "Prva nastavitev dostopa"
    : "Prijava v Tedenski jedilnik";
  document.getElementById("auth-desc").textContent = isSetup
    ? "Nastavite kodo za dostop do programa (uporabite jo ob vsaki prijavi)."
    : "Vnesite kodo za dostop do programa.";
  document.getElementById("auth-confirm-wrap").classList.toggle("hidden", !isSetup);
  document.getElementById("auth-submit-btn").textContent = isSetup ? "Nastavi kodo in vstopi" : "Prijava";
  document.getElementById("auth-code-input").focus();
}

async function init() {
  currentMenu = loadDraft() || createEmptyMenu(false);
  bindEvents();

  document.getElementById("auth-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("auth-error");
    errEl.classList.add("hidden");

    const code = document.getElementById("auth-code-input").value;
    const isSetup = !document.getElementById("auth-confirm-wrap").classList.contains("hidden");
    if (isSetup) {
      const confirmVal = document.getElementById("auth-code-confirm").value;
      if (code !== confirmVal) {
        errEl.textContent = "Kodi se ne ujemata.";
        errEl.classList.remove("hidden");
        return;
      }
    }

    const endpoint = isSetup ? "/api/auth/setup" : "/api/auth/login";
    let res = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code }),
    });
    let data = await res.json().catch(() => ({}));
    if (!res.ok && isSetup && res.status === 400) {
      res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code }),
      });
      data = await res.json().catch(() => ({}));
      if (!res.ok) {
        await checkAuthAndBoot();
      }
    }
    if (!res.ok) {
      errEl.textContent = data.detail || "Prijava ni uspela.";
      errEl.classList.remove("hidden");
      return;
    }
    if (data.token) {
      setAuthToken(data.token);
    }
    document.getElementById("auth-code-input").value = "";
    document.getElementById("auth-code-confirm").value = "";
    document.getElementById("auth-overlay").classList.add("hidden");
    document.getElementById("btn-logout").classList.remove("hidden");
    try {
      await loadSettings();
    } catch (_) {}
  });

  document.getElementById("btn-logout").addEventListener("click", async () => {
    setAuthToken("");
    await fetch("/api/auth/logout", { method: "POST" });
    await checkAuthAndBoot();
  });

  document.getElementById("btn-change-code").addEventListener("click", async () => {
    const current_code = document.getElementById("sec-current-code").value;
    const new_code = document.getElementById("sec-new-code").value;
    const res = await fetch("/api/auth/change-code", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_code, new_code }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      document.getElementById("sec-current-code").value = "";
      document.getElementById("sec-new-code").value = "";
      showToast("Koda za dostop je spremenjena.");
    } else {
      showToast(data.detail || "Sprememba kode ni uspela.");
    }
  });

  document.querySelectorAll(".toggle-pw").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.target);
      if (!target) return;
      const show = target.type === "password";
      target.type = show ? "text" : "password";
      btn.textContent = show ? "Skrij" : "Pokaži";
    });
  });

  renderEditor();
  await checkAuthAndBoot();
}

init();

