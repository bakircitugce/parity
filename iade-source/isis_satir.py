"""
ISIS iade faturası: satır (Birim, Birim fiyat, KDV) ve Kaydet adımları.
Elle yapılan playwright codegen kaydına göre yazıldı.

Kullanım (isis_bot.py içinde, "Miktar" adımından SONRA):
    from isis_satir import attach_debug_listeners, get_invoice_frame, fill_line_rest, save_draft

    attach_debug_listeners(page, log)
    frame = get_invoice_frame(page)
    fill_line_rest(page, frame, unit_price="500,00", vat_rate=20, log=log)
    mesaj = save_draft(page, frame, log)
"""
import re

from playwright.sync_api import Error as PlaywrightError

TIMEOUT = 15000

COL_UNIT = 5
COL_PRICE = 6
COL_VAT = 21
COL_EXEMPTION = 24


class ManualInterventionRequired(RuntimeError):
    pass


def attach_debug_listeners(page, log):
    """Sayfa kapanırsa veya tarayıcı uyarısı çıkarsa loga yazar."""
    page.on("close", lambda _p: log("UYARI: ISIS sayfası kapandı.", "warn"))

    def _on_dialog(dialog):
        log(f"Tarayıcı uyarısı: {dialog.message}", "warn")
        dialog.accept()

    page.on("dialog", _on_dialog)


def get_invoice_frame(page):
    """En son açılan fatura sekmesinin iframe'i (58_IFrame, 59_IFrame ...)."""
    iframe = page.locator('iframe[name$="_IFrame"]').last
    iframe.wait_for(state="attached", timeout=TIMEOUT)
    return iframe.content_frame


def _to_number(value):
    """'500,00' -> '500.00' | '1.225,50' -> '1225.50' | 20 -> '20'"""
    s = str(value).strip().replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return s


def _current_row(frame):
    selected = frame.locator(".x-grid3-row.x-grid3-row-selected")
    if selected.count() > 0:
        return selected.first
    return frame.locator(".x-grid3-row").last


def _start_edit(frame, col):
    """Satırdaki hücreye çift tıklar, açılan editör input'unu döndürür."""
    row = _current_row(frame)
    cell = row.locator(f".x-grid3-td-{col}")
    cell.wait_for(state="visible", timeout=TIMEOUT)
    try:
        cell.scroll_into_view_if_needed(timeout=5000)
    except PlaywrightError:
        try:
            cell.scroll_into_view_if_needed(timeout=TIMEOUT, force=True)
        except PlaywrightError:
            pass
    try:
        cell.dblclick(timeout=5000)
    except PlaywrightError:
        cell.dblclick(timeout=TIMEOUT, force=True)
    editor = frame.locator("input:focus")
    editor.wait_for(state="visible", timeout=TIMEOUT)
    return row, editor


def _finish_edit(frame):
    editor = frame.locator("input:focus")
    if editor.count() > 0:
        editor.press("Enter")


def _cell_text(row, col):
    try:
        return row.locator(f".x-grid3-td-{col}").inner_text(timeout=3000).strip()
    except PlaywrightError:
        return ""


def _select_exemption_record(cell, code):
    return cell.evaluate(
        r"""async (cell, code) => {
            const win = cell.ownerDocument.defaultView;
            const Ext = win && win.Ext;
            if (!Ext || !Ext.ComponentMgr || !Ext.ComponentMgr.all) {
                return { ok: false, reason: "ExtJS bileşenleri bulunamadı." };
            }

            const targetGrid = cell.closest(".x-grid3");
            const grids = Ext.ComponentMgr.all.items.filter(component => {
                if (!component.getColumnModel || !component.getStore || !component.activeEditor) return false;
                const root = component.el && component.el.dom;
                const field = component.activeEditor.field;
                return !!root && !!field && (root.contains(cell) ||
                    (targetGrid && (root.contains(targetGrid) || targetGrid.contains(root))));
            });
            if (grids.length !== 1) {
                return { ok: false, reason: `Aktif düzenleyici tablosu tekil değil (${grids.length}).` };
            }

            const field = grids[0].activeEditor.field;
            const store = field.store;
            const valueField = field.valueField || field.displayField;
            const records = () => {
                const data = store && ((store.snapshot && store.snapshot.items) ||
                    (store.data && store.data.items));
                return data || [];
            };
            const matches = () => {
                const items = records();
                const valueMatches = items.filter(record =>
                    String(record.data[valueField] == null ? "" : record.data[valueField]).trim() === code);
                if (valueMatches.length) return valueMatches;

                const exactMatches = items.filter(record =>
                    Object.keys(record.data).some(key =>
                        String(record.data[key] == null ? "" : record.data[key]).trim() === code));
                if (exactMatches.length) return exactMatches;

                const escaped = code.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
                const codePattern = new RegExp(`(^|[^0-9])${escaped}([^0-9]|$)`);
                return items.filter(record =>
                    Object.keys(record.data).some(key =>
                        codePattern.test(String(record.data[key] == null ? "" : record.data[key]).trim())));
            };
            const waitForQuery = query => new Promise(resolve => {
                let finished = false;
                let timer;
                const remote = field.mode !== "local" && store && typeof store.on === "function";
                const finish = () => {
                    if (finished) return;
                    finished = true;
                    clearTimeout(timer);
                    if (store && typeof store.un === "function") {
                        store.un("load", finish);
                        store.un("exception", finish);
                    }
                    resolve();
                };
                timer = setTimeout(finish, remote ? 8000 : 80);
                if (remote) {
                    store.on("load", finish);
                    store.on("exception", finish);
                }
                try {
                    if (!field.doQuery) {
                        finish();
                        return;
                    }
                    field.lastQuery = null;
                    field.doQuery(query === "" ? (field.allQuery || "") : query, true);
                } catch (_error) {
                    finish();
                }
            });

            if (!store) return { ok: false, reason: "İstisna seçeneklerinin listesi bulunamadı." };
            let found = matches();
            for (const query of [code, field.allQuery || ""]) {
                if (found.length) break;
                await waitForQuery(query);
                found = matches();
            }
            const matchesFound = found;
            if (matchesFound.length !== 1) {
                return { ok: false, reason: matchesFound.length
                    ? `Kod ${code} listede birden fazla kayıtla eşleşti.`
                    : `Kod ${code} listede bulunamadı.` };
            }

            const record = matchesFound[0];
            const index = store.indexOf ? store.indexOf(record) : records().indexOf(record);
            if (field.onSelect) field.onSelect(record, index);
            else {
                field.setValue(record.data[valueField]);
                field.fireEvent("select", field, record, index);
            }
            if (field.collapse) field.collapse();

            const label = record.data[field.displayField || valueField];
            return { ok: true, code: code, label: String(label == null ? "" : label) };
        }""",
        code,
    )


def _open_unit_editor(page, frame):
    """Miktar editörü açıksa Tab ile Birim'e geç; değilse hücreyi aç."""
    focused = frame.locator("input:focus")
    if focused.count() > 0:
        focused.press("Tab")
        page.wait_for_timeout(500)
        editor = frame.locator("input:focus")
        if editor.count() > 0:
            return _current_row(frame), editor
    return _start_edit(frame, COL_UNIT)


def set_unit(page, frame, unit, log):
    row, editor = _open_unit_editor(page, frame)
    editor.fill("")
    editor.press_sequentially(unit[:3], delay=120)

    pattern = re.compile(rf"^\s*{re.escape(unit)}\s*$", re.IGNORECASE)
    item = frame.locator(".x-combo-list-item:visible").filter(has_text=pattern).first
    try:
        item.wait_for(state="visible", timeout=5000)
    except PlaywrightError:
        editor.press("ArrowDown")
        item.wait_for(state="visible", timeout=TIMEOUT)
    item.click(timeout=TIMEOUT)

    page.wait_for_timeout(300)
    _finish_edit(frame)
    page.wait_for_timeout(300)

    got = _cell_text(row, COL_UNIT)
    if unit.lower() not in got.lower():
        raise RuntimeError(f"Birim '{unit}' seçilemedi (hücrede görünen: '{got}')")
    log(f"Birim: {got}")


def set_number_cell(page, frame, col, value, name, log):
    row, editor = _start_edit(frame, col)
    editor.fill(_to_number(value))
    editor.press("Enter")
    page.wait_for_timeout(300)
    log(f"{name}: {_cell_text(row, col) or value}")


def _find_col_by_header(frame, keywords, default):
    """Sütun numarasını başlık metninden bulur."""
    headers = frame.locator(".x-grid3-hd-row td")
    for index in range(headers.count()):
        header = headers.nth(index)
        try:
            text = header.inner_text(timeout=1000).lower()
        except PlaywrightError:
            continue
        if any(keyword in text for keyword in keywords):
            match = re.search(r"x-grid3-td-(\d+)", header.get_attribute("class") or "")
            if match:
                return int(match.group(1))
    return default


def _exemption_cell(frame, col):
    row = _current_row(frame)
    cell = row.locator(f".x-grid3-td-{col}")
    if cell.count() == 0:
        row = frame.locator(".x-grid3-row").last
        cell = row.locator(f".x-grid3-td-{col}")
    if cell.count() == 0:
        raise RuntimeError(f"İstisna hücresi bulunamadı (sütun {col}).")
    return row, cell


def _scroll_cell_into_view(page, cell):
    try:
        cell.scroll_into_view_if_needed(timeout=5000)
    except PlaywrightError as scroll_error:
        try:
            cell.evaluate(
                "(element) => element.scrollIntoView({ block: 'center', inline: 'center' })"
            )
            page.wait_for_timeout(200)
        except PlaywrightError as fallback_error:
            raise RuntimeError(
                f"Normal kaydırma başarısız: {scroll_error}; "
                f"tarayıcı içi kaydırma başarısız: {fallback_error}"
            ) from fallback_error


def set_exemption(page, frame, reason_text, log):
    """KDV %0 satır için ExtJS listesinden 351 kodlu istisnayı seçer."""
    col = _find_col_by_header(frame, ["stisna", "muaf"], COL_EXEMPTION)
    exact_pattern = re.compile(r"(?:^|\b)351(?:\b|$)", re.IGNORECASE)
    row, cell = _exemption_cell(frame, col)
    existing_value = _cell_text(row, col)
    if exact_pattern.search(existing_value):
        log(f"İstisna (351): {existing_value}")
        return

    for attempt in range(3):
        _, cell = _exemption_cell(frame, col)
        try:
            _scroll_cell_into_view(page, cell)
            break
        except PlaywrightError as error:
            if attempt == 2:
                raise RuntimeError(f"İstisna hücresi ekrana getirilemedi: {error}") from error
            page.wait_for_timeout(300)
        except RuntimeError as error:
            if attempt == 2:
                raise RuntimeError(f"İstisna hücresi ekrana getirilemedi: {error}") from error
            page.wait_for_timeout(300)

    _, cell = _exemption_cell(frame, col)
    try:
        cell.dblclick(timeout=5000)
    except PlaywrightError:
        _, cell = _exemption_cell(frame, col)
        cell.dblclick(timeout=TIMEOUT, force=True)
    page.wait_for_timeout(400)

    _, cell = _exemption_cell(frame, col)
    result = _select_exemption_record(cell, "351")
    selected = (result.get("label") or "351") if result.get("ok") else None

    def click_visible_code():
        for scope in (frame, page):
            for selector in (".x-combo-list-item:visible", ".x-boundlist-item:visible"):
                items = scope.locator(selector)
                for i in range(items.count()):
                    item = items.nth(i)
                    if not item.is_visible():
                        continue
                    try:
                        text = item.inner_text(timeout=3000).strip()
                    except PlaywrightError:
                        continue
                    if exact_pattern.search(text):
                        item.click(timeout=TIMEOUT)
                        return text
        return None

    if not selected:
        selected = click_visible_code()

    if not selected:
        triggers = frame.locator(".x-editor:visible .x-form-trigger")
        for i in range(triggers.count()):
            trigger = triggers.nth(i)
            if trigger.is_visible():
                try:
                    trigger.click(timeout=5000)
                    page.wait_for_timeout(500)
                    break
                except PlaywrightError:
                    pass
        page.wait_for_timeout(500)
        selected = click_visible_code()

    if not selected:
        shown = []
        for scope in (frame, page):
            for selector in (".x-combo-list-item:visible", ".x-boundlist-item:visible"):
                items = scope.locator(selector)
                shown.extend(
                    items.nth(i).inner_text(timeout=1000).strip()
                    for i in range(items.count()) if items.nth(i).is_visible()
                )
        raise RuntimeError(
            "Vergi muafiyeti 351 seçilemedi. "
            f"{result.get('reason', 'Kodlu kayıt seçilemedi.')}"
            f" Beklenen: {reason_text}. "
            f"Ekrandaki seçenekler: {', '.join(shown[:12]) if shown else 'liste açılmadı'}"
        )

    page.wait_for_timeout(300)
    _finish_edit(frame)
    page.wait_for_timeout(300)
    row, _ = _exemption_cell(frame, col)
    selected_text = _cell_text(row, col)
    if "351" not in selected_text and "istisna" not in selected_text.lower() and "muaf" not in selected_text.lower():
        raise RuntimeError(
            f"Vergi muafiyeti seçimi doğrulanamadı. Hücrede '{selected_text or 'boş'}' görünüyor."
        )
    log(f"İstisna (351): {selected_text or selected}")


def fill_line_rest(page, frame, unit_price, vat_rate, log, unit="Adet",
                   exemption="İstisna Olmayan Diğer"):
    """Miktar girildikten sonra: Birim -> Birim fiyat -> KDV -> (KDV %0 ise) İstisna."""
    set_unit(page, frame, unit, log)
    set_number_cell(page, frame, COL_PRICE, unit_price, "Birim fiyat", log)
    set_number_cell(page, frame, COL_VAT, vat_rate, "KDV oranı", log)
    try:
        is_zero = float(_to_number(vat_rate)) == 0
    except ValueError:
        is_zero = False
    if is_zero and exemption:
        try:
            set_exemption(page, frame, exemption, log)
        except ManualInterventionRequired:
            raise
        except Exception as error:
            raise ManualInterventionRequired(
                f"KDV %0 için 351 otomatik seçilemedi: {error}"
            ) from error


def save_draft(page, frame, log):
    """Sadece 'Kaydet' (taslak). 'Kaydet ve Gönder' gibi butonlara basmaz."""
    save_clicked = False

    # ExtJS sürümlerinde Kaydet bazen role=button, bazen table/cell veya x-btn text'i olur.
    locators = (
        frame.get_by_role("button", name=re.compile(r"^\s*Kaydet\s*$", re.I)),
        frame.get_by_role("cell", name=re.compile(r"^\s*Kaydet\s*$", re.I)),
        frame.get_by_text(re.compile(r"^\s*Kaydet\s*$", re.I)),
        frame.locator(".x-btn").filter(has_text=re.compile(r"^\s*Kaydet\s*$", re.I)),
    )
    for locator in locators:
        try:
            for i in range(min(locator.count(), 20)):
                candidate = locator.nth(i)
                if candidate.is_visible():
                    candidate.click(timeout=10000)
                    save_clicked = True
                    break
        except PlaywrightError:
            pass
        if save_clicked:
            break

    if not save_clicked:
        raise RuntimeError("Kaydet butonu bulunamadı.")

    log("Kaydet'e basıldı.")
    page.wait_for_timeout(1500)

    dlg = frame.locator(".x-window-dlg:visible").first
    msg = ""
    if dlg.count() > 0:
        try:
            dlg.wait_for(state="visible", timeout=30000)
            try:
                msg = dlg.locator(".ext-mb-text").inner_text(timeout=5000).strip()
            except PlaywrightError:
                msg = ""
            if msg:
                log(f"ISIS mesajı: {msg}")

            for button_name in ("Tamam", "OK", "Evet"):
                try:
                    ok = dlg.get_by_role("button", name=re.compile(rf"^\s*{button_name}\s*$", re.I)).first
                    if ok.is_visible():
                        ok.click(timeout=10000)
                        break
                except PlaywrightError:
                    pass
        except PlaywrightError as error:
            raise RuntimeError(f"Kaydet sonrası ISIS uyarı penceresi doğrulanamadı: {error}")
    else:
        log("Kaydet sonrası uyarı penceresi görünmedi; taslak durumu kontrol ediliyor.")

    page.wait_for_timeout(1000)
    return msg
