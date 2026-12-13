"""ISIS portalında iade faturası oluşturan Playwright botu.

Arayüzden başlatılır, ayrı bir iş parçacığında çalışır; durumu arayüz
/api/status üzerinden okur, Kaydet/Atla/Durdur kararlarını /api/decision ile verir.
"""
import copy
import re
import unicodedata
from pathlib import Path
import threading
import time
from datetime import datetime

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from core import norm_currency
from config import (BROWSER_CHANNEL, CURRENCY_LABELS, CURRENCY_TARGET_LABEL, EXEMPTION_TEXT,
                    ISIS_COMPANY, ISIS_URL, LOGIN_TIMEOUT_MINUTES, SLOW_MO_MS)
import isis_satir

MAIN_BUTTON_RX = re.compile(r"^\s*Fatura Oluştur\s*$", re.IGNORECASE)


class StopRequested(Exception):
    pass


# ============================================================
# ISIS EKRAN İŞLEMLERİ (orijinal betikten)
# ============================================================

def main_button(page):
    return page.locator("div").filter(has_text=MAIN_BUTTON_RX).first


def open_invoice_creation(page):
    button = main_button(page)
    button.wait_for(state="visible", timeout=30000)
    button.click()
    frame = isis_satir.get_invoice_frame(page)
    frame.locator("#txtVKN").wait_for(state="visible", timeout=90000)   # form tamamen yüklensin
    wait_not_loading(page, frame)
    return frame


def fill_required(frame, selector, value, log, description):
    locator = frame.locator(selector).first
    locator.wait_for(state="visible", timeout=15000)
    locator.fill(str(value))
    log(f"{description}: {value}")


def fill_original_invoice_table(page, frame, original_date, original_no, log):
    """İadeye konu faturayı gpIadeFatura tablosuna satır ekleyerek doldurur."""
    add_button = frame.locator("#btnAddIadeFatura").first
    add_button.wait_for(state="visible", timeout=10000)
    add_button.click(timeout=10000)
    page.wait_for_timeout(500)

    grid = frame.locator("#gpIadeFatura").first
    grid.wait_for(state="visible", timeout=10000)
    row = grid.locator(".x-grid3-row").last
    row.wait_for(state="visible", timeout=10000)

    date_cell = row.locator(".x-grid3-td-IssueDate, [class*='IssueDate']").last
    no_cell = row.locator(".x-grid3-td-ID, [class*='x-grid3-td-ID']").last

    date_cell.dblclick(timeout=5000)
    page.wait_for_timeout(300)
    date_editor = frame.locator(".x-grid-editor:visible input, .x-editor:visible input").last
    date_editor.fill(original_date)
    date_editor.press("Tab")
    page.wait_for_timeout(300)

    no_cell.dblclick(timeout=5000)
    page.wait_for_timeout(300)
    no_editor = frame.locator(".x-grid-editor:visible input, .x-editor:visible input").last
    no_editor.fill(original_no)
    no_editor.press("Tab")
    page.wait_for_timeout(500)

    log(f"İadeye konu fatura satırı: {original_no} - {original_date}")


def set_invoice_date(page, frame, log):
    today = datetime.now().strftime("%d.%m.%Y")
    try:
        frame.locator("#ext-gen681").click(timeout=5000)
        page.wait_for_timeout(500)
        frame.get_by_role("button", name="Bugün").click(timeout=5000)
        log(f"Fatura tarihi: {today}")
        return
    except Exception:
        pass
    for selector in ["input[id*='IssueDate']", "input[name*='IssueDate']", "input[id*='Date']"]:
        try:
            elements = frame.locator(selector)
            for i in range(elements.count()):
                field = elements.nth(i)
                if field.is_visible():
                    field.click()
                    field.press("Control+A")
                    field.fill(today)
                    field.press("Tab")
                    log(f"Fatura tarihi: {today}")
                    return
        except Exception:
            continue
    raise RuntimeError(f"Fatura tarihi otomatik seçilemedi: {today}")


def fill_any(frame, selectors, value, log, description, required=True):
    """Birden fazla olası alan kimliğinden görünür olana yazar."""
    for selector in selectors:
        locator = frame.locator(selector).first
        try:
            locator.wait_for(state="visible", timeout=4000 if required else 1500)
            locator.fill(str(value))
            log(f"{description}: {value}")
            return True
        except Exception:
            continue
    if required:
        raise RuntimeError(f"{description} alanı bulunamadı ({', '.join(selectors)})")
    return False


LOADING_RX = re.compile(r"(Yükleniyor|Loading)", re.IGNORECASE)


def on_screen(locator):
    """ExtJS gizlediği listeleri silmez, ekran dışına (-10000px) taşır. Sadece gerçekten görüneni say."""
    try:
        if not locator.is_visible():
            return False
        box = locator.bounding_box(timeout=500)
    except Exception:
        return False
    return bool(box) and box["width"] > 0 and box["height"] > 0 and box["x"] > -50 and box["y"] > -50


def _visible_matches(frame, selector, pattern=None, limit=40):
    loc = frame.locator(selector)
    if pattern is not None:
        loc = loc.filter(has_text=pattern)
    found = []
    try:
        count = min(loc.count(), limit)
    except Exception:
        return found
    for i in range(count):
        item = loc.nth(i)
        if on_screen(item):
            found.append(item)
    return found


def wait_not_loading(page, frame, timeout_s=20):
    """Ekranda görünen bir 'Yükleniyor…' kalmayana kadar bekler."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        busy = (_visible_matches(frame, ".x-mask-loading")
                or _visible_matches(frame, ".x-combo-list", LOADING_RX)
                or _visible_matches(frame, ".ext-el-mask-msg", LOADING_RX))
        if not busy:
            return True
        page.wait_for_timeout(400)
    return False


def pick_list_item(page, frame, texts, description, timeout_s=30, log=None, wait_for_loading=True):
    """Ekranda açık listeden öğeyi seçer. texts: metin ya da derlenmiş regex listesi."""
    patterns = [t if isinstance(t, re.Pattern) else re.compile(rf"^\s*{re.escape(t)}\s*$", re.IGNORECASE)
                for t in texts]
    deadline = time.time() + timeout_s
    warned = False
    while time.time() < deadline:
        if wait_for_loading:
            wait_not_loading(page, frame, timeout_s=3)
        for pattern in patterns:
            for scope in (frame, page):
                for selector in (".x-combo-list-item", ".x-boundlist-item", ".x-menu-item"):
                    items = _visible_matches(scope, selector, pattern)
                    if items:
                        selected_text = items[0].inner_text().strip()
                        items[0].click(timeout=5000)
                        return selected_text
        if log and not warned and time.time() > deadline - timeout_s + 5:
            log(f"{description} listesi bekleniyor…", "warn")
            warned = True
        page.wait_for_timeout(500)
    shown = []
    for scope in (frame, page):
        for selector in (".x-combo-list-item", ".x-boundlist-item", ".x-menu-item"):
            for item in _visible_matches(scope, selector)[:8]:
                text = item.inner_text().strip()[:40]
                if text and text not in shown:
                    shown.append(text)
    raise RuntimeError(f"{description}: {timeout_s} sn içinde seçilemedi. Ekrandaki seçenekler: "
                       f"{', '.join(shown) if shown else 'liste açılmadı'}")


def _city_key(value):
    normalized = unicodedata.normalize("NFKD", value)
    return "".join(char for char in normalized if not unicodedata.combining(char)).casefold()


def select_city(page, frame, city_combo, city, log=None):
    """Yerel select veya ExtJS açılır listesinden şehir seçer."""
    if city_combo.evaluate("(element) => element.tagName.toLowerCase()") == "select":
        options = city_combo.locator("option")
        matches = []
        for index in range(options.count()):
            option = options.nth(index)
            label = option.inner_text().strip()
            if label and _city_key(label) == _city_key(city):
                matches.append(label)
        if len(matches) != 1:
            raise RuntimeError(
                f"Yerel şehir listesinde '{city}' için tek eşleşme bulunamadı. "
                f"Seçenekler: {', '.join(matches) if matches else 'şehir seçeneği yok'}"
            )
        city_combo.select_option(label=matches[0])
        return matches[0]

    city_combo.click(timeout=30000)
    return pick_list_item(page, frame, [city], "Şehir", log=log)


def set_currency(page, frame, data, log):
    """Para birimini seçip alan değerini doğrular; kur yalnızca döviz faturasında girilir."""
    currency = norm_currency(data.get("currency") or "TRY")
    if currency == "TRY":
        if data.get("exchange_rate") or data.get("rate_date"):
            log("TRY faturası: döviz kuru ve kur tarihi alanları atlandı.")
        return
    labels = CURRENCY_LABELS.get(currency)
    if not labels:
        raise RuntimeError(f"Desteklenmeyen döviz cinsi: {currency}")

    currency_combo = _find_combo_field(
        frame,
        re.compile(r"^\s*Döviz\s*:?\s*$", re.IGNORECASE),
        "#ext-gen702",
        "Döviz",
    )
    currency_combo.click(timeout=10000)
    pick_list_item(page, frame, labels, "Döviz", log=log)
    selected_currency = _read_combo_value(currency_combo)
    if not selected_currency:
        log(f"Döviz seçimi doğrulanamadı: {currency} seçildi ancak alan değeri okunamadı.", "warn")
    elif currency not in selected_currency.upper() and not any(
        label.casefold() in selected_currency.casefold() for label in labels
    ):
        log(
            f"Döviz seçimi doğrulanamadı: {currency} beklenirken "
            f"'{selected_currency}' okundu; işleme devam ediliyor.",
            "warn",
        )
    else:
        log(f"Döviz: {selected_currency}")

    target_combo = _find_combo_field(
        frame,
        re.compile(r"^\s*(?:Döviz\s*Karşılığı|Karşılık)\s*:?\s*$", re.IGNORECASE),
        "#ext-gen708",
        "Karşılık para birimi",
    )
    target_combo.click(timeout=10000)
    pick_list_item(page, frame, [CURRENCY_TARGET_LABEL], "Karşılık para birimi", log=log)
    selected_target = _read_combo_value(target_combo)
    if not selected_target:
        log("Karşılık para birimi seçimi doğrulanamadı; işleme devam ediliyor.", "warn")
    elif CURRENCY_TARGET_LABEL.casefold() not in selected_target.casefold():
        log(
            f"Karşılık para birimi doğrulanamadı: '{CURRENCY_TARGET_LABEL}' beklenirken "
            f"'{selected_target}' okundu; işleme devam ediliyor.",
            "warn",
        )
    else:
        log(f"Karşılık: {selected_target}")

    if not str(data.get("exchange_rate") or "").strip():
        raise RuntimeError(f"{currency} faturasında döviz kuru boş.")
    if not str(data.get("rate_date") or "").strip():
        raise RuntimeError(f"{currency} faturasında kur tarihi boş.")
    fill_any(frame, ["#nmbDOVIZKURU"], data["exchange_rate"], log, "Döviz kuru")
    fill_any(frame, ["#dfDovizTarihi"], data["rate_date"], log, "Kur tarihi")
    frame.locator("#dfDovizTarihi").press("Tab")


def _read_combo_value(locator):
    try:
        fields = locator.locator("input, textarea, select")
        for index in range(fields.count()):
            field = fields.nth(index)
            if not on_screen(field):
                continue
            value = field.input_value(timeout=1000).strip()
            if value:
                return value
    except PlaywrightError:
        pass

    try:
        value = locator.input_value(timeout=1000).strip()
        if value:
            return value
    except PlaywrightError:
        pass

    for read_text in (locator.inner_text, locator.text_content):
        try:
            value = (read_text(timeout=1000) or "").strip()
        except PlaywrightError:
            continue
        if value:
            return value
    return ""


def _find_combo_field(frame, label_pattern, fallback_selector, description):
    for locator in (
        frame.get_by_role("combobox", name=label_pattern),
        frame.get_by_label(label_pattern),
        frame.locator(fallback_selector),
    ):
        matches = [locator.nth(i) for i in range(locator.count()) if on_screen(locator.nth(i))]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise RuntimeError(f"{description} alanı seçicisi birden fazla görünür öğe buldu.")
    raise RuntimeError(f"{description} alanı bulunamadı ({fallback_selector}).")


def add_line(page, frame, line, number, log):
    log(f"Satır {number}: {line['amount']} — KDV %{line['vat_rate']}")
    frame.locator("#ext-gen1325").click(timeout=5000)          # yeni satır
    page.wait_for_timeout(500)
    fill_required(frame, "#ext-comp-1135", "IADE FATURASI", log, "Mal/Hizmet kodu")
    frame.locator("#ext-comp-1135").press("Tab")
    fill_required(frame, "#ext-comp-1137", "IADE FATURASI", log, "Mal/Hizmet açıklaması")
    frame.locator("#ext-comp-1137").press("Tab")
    fill_required(frame, "#ext-comp-1141", "1", log, "Miktar")
    isis_satir.fill_line_rest(
        page,
        frame,
        unit_price=line["amount"],
        vat_rate=line["vat_rate"],
        log=log,
        unit="Adet",
        exemption=EXEMPTION_TEXT,
    )


def fill_invoice_form(page, data, log):
    frame = open_invoice_creation(page)

    try:
        frame.get_by_role("textbox", name="Tasarım Kodu:").click(timeout=60000)
        pick_list_item(page, frame, ["PHILSA_MANUEL"], "Tasarım kodu", log=log)
        log("Tasarım: PHILSA_MANUEL")
    except Exception as error:
        raise RuntimeError(f"PHILSA_MANUEL seçilemedi: {error}")

    fill_any(frame, ["#txtVKN"], data["vkn"], log, "VKN")
    fill_any(frame, ["#txtStreet"], data["street"], log, "Cadde/Sokak")
    fill_any(frame, ["#txtBuildingNo", "#txtBuilding"], data["building"], log, "Bina no", required=False)
    if data.get("postal_code"):
        fill_any(frame, ["#txtPostalCode"], data["postal_code"], log, "Posta kodu", required=False)
    fill_any(frame, ["#txtDistinct"], data["district"], log, "İlçe")
    fill_any(frame, ["#txtTaxOffice"], data["tax_office"], log, "Vergi dairesi")

    try:
        city_combo = _find_combo_field(
            frame,
            re.compile(r"^\s*(?:Şehir|İl)\s*:?\s*$", re.IGNORECASE),
            "#ext-gen591",
            "Şehir",
        )
        log("Şehir alanı bulundu; şehir seçiliyor…")
        selected_city = select_city(page, frame, city_combo, data["city"], log=log)
        if not wait_not_loading(page, frame, timeout_s=30):
            raise RuntimeError("Şehir seçildi ancak portal yüklenmeyi tamamlamadı.")
        log(f"Şehir: {selected_city}")
    except Exception as error:
        raise RuntimeError(f"Şehir seçilemedi: {error}")

    try:
        invoice_type = _find_combo_field(
            frame,
            re.compile(r"^\s*Fatura Tipi\s*:?\s*$", re.IGNORECASE),
            "#ext-gen687",
            "Fatura tipi",
        )
        invoice_type.click(timeout=30000)
        pick_list_item(page, frame, ["İade"], "Fatura tipi", log=log)
        log("Fatura tipi: İade")
    except Exception as error:
        raise RuntimeError(f"Fatura tipi İade seçilemedi: {error}")

    set_invoice_date(page, frame, log)

    try:
        scenario = _find_combo_field(
            frame,
            re.compile(r"^\s*Senaryo\s*:?\s*$", re.IGNORECASE),
            "#ext-gen673",
            "Senaryo",
        )
        scenario.click(timeout=30000)
        pick_list_item(page, frame, ["Temel Fatura"], "Senaryo", log=log)
        log("Senaryo: Temel Fatura")
    except Exception as error:
        raise RuntimeError(f"Temel Fatura seçilemedi: {error}")

    try:
        series = _find_combo_field(
            frame,
            re.compile(r"^\s*(?:Ft\.?\s*)?Seri(?:\s*Kodu)?\s*:?\s*$", re.IGNORECASE),
            "#ext-gen651",
            "Seri",
        )
        series.click(timeout=30000)
        pick_list_item(
            page,
            frame,
            [re.compile(r"^\s*BAF\s*-")],
            "Seri",
            log=log,
            wait_for_loading=False,
        )
        log("Seri: BAF")
    except Exception as error:
        raise RuntimeError(f"BAF serisi seçilemedi: {error}")

    set_currency(page, frame, data, log)

    original_date = str(data["original_invoice_date"]).strip()
    original_no = str(data["original_invoice_no"]).strip()
    if not original_date:
        raise RuntimeError("Orijinal fatura tarihi bulunamadı.")
    if not original_no:
        raise RuntimeError("Orijinal fatura numarası bulunamadı.")

    fill_original_invoice_table(page, frame, original_date, original_no, log)

    try:
        scenario = _find_combo_field(
            frame,
            re.compile(r"^\s*Senaryo\s*:?\s*$", re.IGNORECASE),
            "#ext-gen673",
            "Senaryo",
        )
        scenario.click(timeout=30000)
        pick_list_item(page, frame, ["Temel Fatura"], "Senaryo", log=log)
        log("Senaryo yeniden doğrulandı: Temel Fatura")
    except Exception as error:
        raise RuntimeError(f"Temel Fatura son doğrulaması yapılamadı: {error}")

    try:
        frame.locator("#ext-gen838").click()
    except Exception:
        pass

    for number, line in enumerate(data["lines"], start=1):
        add_line(page, frame, line, number, log)
    return frame


# ============================================================
# ÇALIŞTIRICI
# ============================================================

class IsisRunner:
    def __init__(self):
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._thread = None
        self.on_result = None   # öğrenme kaydı için (app.py bağlar)
        self.payloads = []
        self._reset()

    def _reset(self):
        self.state = {
            "phase": "idle",        # idle | starting | login | filling | awaiting | saving | done
            "message": "",
            "mode": "auto",
            "index": 0,
            "total": 0,
            "current": None,
            "results": [],
            "log": [],
            "browser_open": False,
        }
        self._decision = None
        self._stop = False

    # --- durum ---
    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self.state)

    def _set(self, **kwargs):
        with self._lock:
            self.state.update(kwargs)

    def _log(self, text, level="info"):
        with self._lock:
            self.state["log"].append({"t": datetime.now().strftime("%H:%M:%S"), "level": level, "text": text})
            self.state["log"] = self.state["log"][-400:]

    def _result(self, data, status, message=""):
        with self._lock:
            self.state["results"].append({
                "id": data["id"], "pdf_name": data["pdf_name"],
                "invoice_no": data["original_invoice_no"], "status": status, "message": message,
            })
        if self.on_result:
            try:
                self.on_result(data, status, message)
            except Exception:
                pass

    @property
    def running(self):
        with self._lock:
            return self.state["phase"] not in ("idle", "done")

    # --- kontrol ---
    def start(self, invoices, mode):
        if self.running:
            raise RuntimeError("Bir işlem zaten çalışıyor.")
        self._reset()
        self.payloads = list(invoices)
        self._event.clear()
        self.state.update({"phase": "starting", "mode": mode, "total": len(invoices),
                           "queue": [{"id": i["id"], "pdf_name": i["pdf_name"],
                                      "invoice_no": i["original_invoice_no"]} for i in invoices]})
        self._thread = threading.Thread(target=self._run, args=(invoices, mode), daemon=True)
        self._thread.start()

    def decide(self, action):
        if action == "stop":
            self._stop = True
        self._decision = action
        self._event.set()

    def _check_stop(self):
        if self._stop:
            raise StopRequested()

    def _wait_decision(self, allowed):
        while True:
            self._event.wait()
            self._event.clear()
            action = self._decision
            if action == "stop":
                raise StopRequested()
            if action in allowed:
                return action

    def _pick_company(self, page):
        """Giriş/yenileme sonrası şirket seçimi penceresi çıkarsa şirketi seçer."""
        try:
            cell = page.get_by_role("cell", name=re.compile(re.escape(ISIS_COMPANY), re.I)).first
            if not cell.is_visible():
                opener = page.locator("#ext-gen43")
                if opener.is_visible():
                    opener.click()
                    page.wait_for_timeout(500)
            if cell.is_visible():
                cell.click()
                page.get_by_role("button", name="Tamam").click(timeout=3000)
                self._log("Şirket seçildi.")
        except Exception:
            pass

    def _wait_main_screen(self, page, minutes, auto_company=False):
        deadline = time.time() + minutes * 60
        button = main_button(page)
        while time.time() < deadline:
            self._check_stop()
            try:
                button.wait_for(state="visible", timeout=2000)
                return True
            except PlaywrightTimeoutError:
                if auto_company:
                    self._pick_company(page)
                continue
        return False

    def _new_page(self, session):
        browser = session["browser"]
        context = session["context"]
        if not browser.is_connected():
            self._log("Tarayıcı kapanmış; yeni tarayıcı oturumu açılıyor.", "warn")
            browser = self._launch(session["playwright"])
            context = browser.new_context(viewport={"width": 1500, "height": 900})

        try:
            page = context.new_page()
        except PlaywrightError as error:
            self._log(f"Tarayıcı bağlamı kullanılamıyor; yenisi açılıyor: {error}", "warn")
            context = browser.new_context(viewport={"width": 1500, "height": 900})
            page = context.new_page()

        session.update(browser=browser, context=context, page=page)
        isis_satir.attach_debug_listeners(page, self._log)
        return page

    def _back_to_main(self, session):
        """Yeni fatura için portalı ana ekrana götürür; kapalı oturumu yeniler."""
        page = session["page"]
        if not session["browser"].is_connected() or page.is_closed():
            page = self._new_page(session)

        try:
            page.goto(ISIS_URL, wait_until="domcontentloaded", timeout=60000)
        except PlaywrightError as error:
            message = str(error).casefold()
            if not any(term in message for term in ("closed", "err_aborted", "frame was detached")):
                raise
            self._log(f"Sayfa geçişi kesildi; yeni sayfada ISIS yeniden açılıyor: {error}", "warn")
            page = self._new_page(session)
            page.goto(ISIS_URL, wait_until="domcontentloaded", timeout=60000)

        if not self._wait_main_screen(page, 0.5, auto_company=True):
            self._set(phase="login", message="Oturum düştü. Tarayıcıda tekrar giriş yap.")
            self._log("Ana ekran gelmedi, tekrar giriş bekleniyor.", "warn")
            if not self._wait_main_screen(page, LOGIN_TIMEOUT_MINUTES):
                raise RuntimeError("Tekrar giriş süresi doldu.")
        session["page"] = page
        self._log("ISIS ana ekranı hazır; sonraki fatura için yeni taslak açılacak.")

    def _screenshot(self, page, data):
        try:
            if page.is_closed():
                self._log("Ekran görüntüsü alınamadı: fatura sayfası kapalı.", "error")
                return
            folder = Path(__file__).resolve().parent / "hatalar"
            folder.mkdir(parents=True, exist_ok=True)
            invoice_no = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(data["original_invoice_no"]))
            path = folder / f"{datetime.now():%Y%m%d_%H%M%S}_{invoice_no}.png"
            page.screenshot(path=str(path), full_page=True)
            self._log(f"Ekran görüntüsü kaydedildi: hatalar\\{path.name}", "warn")
        except Exception as error:
            self._log(f"Ekran görüntüsü kaydedilemedi: {error}", "error")

    def _launch(self, playwright):
        options = {"headless": False, "slow_mo": SLOW_MO_MS}
        if BROWSER_CHANNEL:
            try:
                return playwright.chromium.launch(channel=BROWSER_CHANNEL, **options)
            except Exception as error:
                self._log(f"{BROWSER_CHANNEL} açılamadı ({error}); Chromium deneniyor.", "warn")
        return playwright.chromium.launch(**options)

    def _run(self, invoices, mode):
        try:
            with sync_playwright() as playwright:
                browser = self._launch(playwright)
                self._set(browser_open=True)
                context = browser.new_context(viewport={"width": 1500, "height": 900})
                page = context.new_page()
                isis_satir.attach_debug_listeners(page, self._log)
                session = {
                    "playwright": playwright,
                    "browser": browser,
                    "context": context,
                    "page": page,
                }
                try:
                    self._process(session, invoices, mode)
                    self._set(phase="done", current=None,
                              message="Bitti. Sonuçları ISIS'te kontrol et, sonra tarayıcıyı kapat.")
                    self._log("Tüm faturalar işlendi.")
                except StopRequested:
                    self._log("Kullanıcı durdurdu.", "warn")
                finally:
                    try:
                        session["context"].close()
                        session["browser"].close()
                    except Exception:
                        pass
        except Exception as error:
            self._log(f"Beklenmeyen hata: {error}", "error")
            self._set(message=f"Beklenmeyen hata: {error}")
        finally:
            done_ids = {r["id"] for r in self.state["results"]}
            for data in invoices:
                if data["id"] not in done_ids:
                    self._result(data, "not_run", "İşlenmedi")
            self._set(phase="done", current=None, browser_open=False)

    def _process(self, session, invoices, mode):
        page = session["page"]
        self._set(phase="login", message="Açılan tarayıcıda ISIS'e kullanıcı adı, şifre ve CAPTCHA ile giriş yap.")
        self._log("ISIS açılıyor…")
        page.goto(ISIS_URL, wait_until="domcontentloaded", timeout=60000)
        if not self._wait_main_screen(page, LOGIN_TIMEOUT_MINUTES):
            raise RuntimeError(f"{LOGIN_TIMEOUT_MINUTES} dakikada giriş yapılmadı.")
        self._log("Giriş algılandı.")

        for index, data in enumerate(invoices, start=1):
            page = session["page"]
            self._check_stop()
            self._set(phase="filling", index=index, current=data,
                      message=f"{data['original_invoice_no']} dolduruluyor…")
            self._log(f"[{index}/{len(invoices)}] {data['pdf_name']} — {data['original_invoice_no']}")
            manual_action = None
            try:
                frame = fill_invoice_form(page, data, self._log)
            except isis_satir.ManualInterventionRequired as error:
                if mode == "auto":
                    self._log(f"Otomatik doldurma tamamlanamadı: {error}", "error")
                    self._screenshot(page, data)
                    self._result(data, "error", str(error).split("\n")[0][:300])
                    self._back_to_main(session)
                    continue
                self._log(f"351 otomatik seçilemedi; form açık bırakıldı: {error}", "warn")
                self._set(
                    phase="awaiting",
                    message=("ISIS penceresinde KDV istisnası 351'i elle seçin. "
                             "Ardından bu ekrandaki Kaydet'e basın; ISIS'teki Kaydet'e basmayın."),
                )
                manual_action = self._wait_decision({"save", "skip"})
                if manual_action == "save":
                    try:
                        frame = isis_satir.get_invoice_frame(page)
                    except Exception as frame_error:
                        self._log(f"Fatura formu tekrar bulunamadı: {frame_error}", "error")
                        self._screenshot(page, data)
                        self._result(data, "error", str(frame_error).split("\n")[0][:300])
                        self._back_to_main(session)
                        continue
            except StopRequested:
                raise
            except Exception as error:
                self._log(f"Doldurulamadı: {str(error).splitlines()[0]}", "error")
                self._screenshot(page, data)
                self._result(data, "error", str(error).split("\n")[0][:300])
                self._back_to_main(session)
                continue

            needs_recovery = False
            if manual_action is not None:
                action = manual_action
            elif mode == "confirm":
                self._set(phase="awaiting",
                          message="Form dolduruldu. Tarayıcıda kontrol et, sonra Kaydet ya da Atla.")
                action = self._wait_decision({"save", "skip"})
            else:
                action = "save"

            if action == "skip":
                self._log("Atlandı, kaydedilmedi.", "warn")
                self._result(data, "skipped", "Kullanıcı atladı")
            else:
                self._set(phase="saving", message="Kaydediliyor…")
                try:
                    isis_satir.save_draft(page, frame, self._log)
                    self._result(data, "saved", "Kaydet tıklandı")
                except Exception as error:
                    self._log(f"Kaydedilemedi: {str(error).splitlines()[0]}", "error")
                    self._screenshot(page, data)
                    self._result(data, "error", str(error).split("\n")[0][:300])
                    needs_recovery = True

            if needs_recovery or index < len(invoices):
                self._back_to_main(session)
