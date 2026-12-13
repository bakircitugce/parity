"""ISIS portalında iade faturası oluşturan Playwright botu.

Arayüzden başlatılır, ayrı bir iş parçacığında çalışır; durumu arayüz
/api/status üzerinden okur, Kaydet/Atla/Durdur kararlarını /api/decision ile verir.
"""
import copy
import re
from pathlib import Path
import threading
import time
from datetime import datetime

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from config import (BROWSER_CHANNEL, CURRENCY_LABELS, CURRENCY_TARGET_LABEL, EXEMPTION_TEXT,
                    ISIS_COMPANY, ISIS_URL, LOGIN_TIMEOUT_MINUTES, SLOW_MO_MS)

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
    page.locator('iframe[name="58_IFrame"]').wait_for(state="attached", timeout=60000)
    frame = page.frame_locator('iframe[name="58_IFrame"]')
    frame.locator("#txtVKN").wait_for(state="visible", timeout=90000)   # form tamamen yüklensin
    wait_not_loading(page, frame)
    return frame


def fill_required(frame, selector, value, log, description):
    locator = frame.locator(selector).first
    locator.wait_for(state="visible", timeout=15000)
    locator.fill(str(value))
    log(f"{description}: {value}")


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


def set_unit_adet(page, frame, log):
    unit = frame.locator("#ext-comp-1143").first
    unit.wait_for(state="visible", timeout=15000)

    try:
        unit.click()
        page.wait_for_timeout(300)
        trigger = unit.locator("xpath=following-sibling::*[contains(@class,'x-form-trigger')]").first
        if trigger.count() > 0:
            trigger.click()
        else:
            trigger = unit.locator(
                "xpath=ancestor::td[1]/following-sibling::td//img[contains(@class,'x-form-trigger')]"
            ).first
            if trigger.count() > 0:
                trigger.click()
        page.wait_for_timeout(700)
        for selector in ["div.x-combo-list-item:visible", "div.x-boundlist-item:visible",
                         "li.x-boundlist-item:visible", ".x-combo-list-item:visible"]:
            options = frame.locator(selector)
            for index in range(options.count()):
                option = options.nth(index)
                try:
                    text = option.inner_text().strip().upper()
                    if "ADET" in text or "C62" in text:
                        option.click()
                        page.wait_for_timeout(500)
                        log(f"Birim: {(unit.input_value() or 'ADET').strip()}")
                        return
                except Exception:
                    continue
    except Exception:
        pass

    try:
        unit.click()
        unit.press("Control+A")
        unit.fill("ADET")
        page.wait_for_timeout(800)
        unit.press("ArrowDown")
        page.wait_for_timeout(300)
        unit.press("Enter")
        page.wait_for_timeout(500)
        unit.press("Tab")
        value = (unit.input_value() or "").strip().upper()
        if "ADET" in value or "C62" in value:
            log(f"Birim: {value}")
            return
    except Exception:
        pass

    result = unit.evaluate("""
    element => {
        if (typeof Ext === 'undefined' || !Ext.getCmp) return {success: false, message: 'ExtJS bulunamadı'};
        const c = Ext.getCmp(element.id);
        if (!c || !c.store) return {success: false, message: 'Birim listesi bulunamadı'};
        let rec = null;
        c.store.each(function(r) {
            const all = Object.values(r.data).filter(v => v != null).map(v => String(v).toUpperCase()).join(' ');
            if (all.includes('ADET') || all.includes('C62')) { rec = r; return false; }
        });
        if (!rec) return {success: false, message: 'ADET kaydı bulunamadı'};
        const v = c.valueField ? rec.get(c.valueField) : rec.get(c.displayField);
        c.setValue(v);
        if (c.fireEvent) { c.fireEvent('select', c, rec, 0); c.fireEvent('change', c, v); }
        if (c.collapse) c.collapse();
        return {success: true, value: c.getRawValue ? c.getRawValue() : v};
    }
    """)
    if result.get("success"):
        log(f"Birim: {result.get('value', 'ADET')}")
        return
    raise RuntimeError("Birim ADET seçilemedi: " + str(result.get("message")))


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


def pick_list_item(page, frame, texts, description, timeout_s=30, log=None):
    """Ekranda açık listeden öğeyi seçer. texts: metin ya da derlenmiş regex listesi."""
    patterns = [t if isinstance(t, re.Pattern) else re.compile(rf"^\s*{re.escape(t)}\s*$", re.IGNORECASE)
                for t in texts]
    deadline = time.time() + timeout_s
    warned = False
    while time.time() < deadline:
        wait_not_loading(page, frame, timeout_s=3)
        for pattern in patterns:
            for selector in (".x-combo-list-item", ".x-boundlist-item", ".x-menu-item"):
                items = _visible_matches(frame, selector, pattern)
                if items:
                    items[0].click(timeout=5000)
                    return items[0].inner_text().strip()
        if log and not warned and time.time() > deadline - timeout_s + 5:
            log(f"{description} listesi bekleniyor…", "warn")
            warned = True
        page.wait_for_timeout(500)
    shown = [i.inner_text().strip()[:40] for i in _visible_matches(frame, ".x-combo-list-item")[:8]]
    raise RuntimeError(f"{description}: {timeout_s} sn içinde seçilemedi. Ekrandaki seçenekler: "
                       f"{', '.join(shown) if shown else 'liste açılmadı'}")


def set_currency(page, frame, data, log):
    """Kayıttan: #ext-gen702 döviz (Dolar), #ext-gen708 karşılık (TRY), kur ve kur tarihi."""
    if data["currency"] == "TRY":
        return
    frame.locator("#ext-gen702").click(timeout=10000)
    chosen = pick_list_item(page, frame, CURRENCY_LABELS[data["currency"]], "Döviz", log=log)
    log(f"Döviz: {chosen}")
    frame.locator("#ext-gen708").click(timeout=10000)
    pick_list_item(page, frame, [CURRENCY_TARGET_LABEL], "Karşılık para birimi", log=log)
    log(f"Karşılık: {CURRENCY_TARGET_LABEL}")
    fill_any(frame, ["#nmbDOVIZKURU"], data["exchange_rate"], log, "Döviz kuru")
    fill_any(frame, ["#dfDovizTarihi"], data["rate_date"], log, "Kur tarihi")
    frame.locator("#dfDovizTarihi").press("Tab")


def last_grid_row(frame):
    scoped = frame.locator("#ext-gen1316 .x-grid3-row")
    if scoped.count() > 0:
        return scoped.last
    return frame.locator(".x-grid3-row-last").last


def finish_cell_edit(page, frame):
    try:
        frame.locator("#ext-gen1316").click(timeout=3000)
    except Exception:
        pass
    page.wait_for_timeout(300)


def set_exemption(page, frame, row, log):
    """KDV %0 satırında istisna sütununa (td-24) 351 'İstisna Olmayan Diğer' seçer."""
    row.locator(".x-grid3-col.x-grid3-cell.x-grid3-td-24").dblclick(timeout=10000)
    page.wait_for_timeout(500)
    opened = False
    # 1) Açık hücre düzenleyicisinin açılır-liste düğmesi (kimliği değişse de çalışır)
    for trigger in _visible_matches(frame, ".x-editor .x-form-trigger"):
        try:
            trigger.click(timeout=2000)
            opened = True
            break
        except Exception:
            pass
    # 2) Kayıttaki kimlik — sadece gerçekten bir liste düğmesiyse
    if not opened:
        candidate = frame.locator("#ext-gen1425")
        try:
            if "x-form-trigger" in (candidate.get_attribute("class", timeout=1500) or ""):
                candidate.click()
                opened = True
        except Exception:
            pass
    if not opened:
        raise RuntimeError("İstisna listesi açılamadı.")
    page.wait_for_timeout(400)
    pick_list_item(page, frame, [re.compile(re.escape(EXEMPTION_TEXT), re.IGNORECASE)], "İstisna", log=log)
    log(f"İstisna: {EXEMPTION_TEXT}")


def add_line(page, frame, line, number, log):
    log(f"Satır {number}: {line['amount']} — KDV %{line['vat_rate']}")
    frame.locator("#ext-gen1325").click(timeout=5000)          # yeni satır
    page.wait_for_timeout(500)
    fill_required(frame, "#ext-comp-1135", "IADE FATURASI", log, "Mal/Hizmet kodu")
    frame.locator("#ext-comp-1135").press("Tab")
    fill_required(frame, "#ext-comp-1137", "IADE FATURASI", log, "Mal/Hizmet açıklaması")
    frame.locator("#ext-comp-1137").press("Tab")
    fill_required(frame, "#ext-comp-1141", "1", log, "Miktar")
    frame.locator("#ext-comp-1141").press("Tab")
    set_unit_adet(page, frame, log)
    finish_cell_edit(page, frame)

    row = last_grid_row(frame)
    row.locator(".x-grid3-col.x-grid3-cell.x-grid3-td-6").dblclick(timeout=10000)
    fill_required(frame, "#ext-comp-1145", line["amount"], log, "Birim fiyat")
    frame.locator("#ext-comp-1145").press("Enter")
    finish_cell_edit(page, frame)

    row = last_grid_row(frame)
    row.locator(".x-grid3-col.x-grid3-cell.x-grid3-td-21").dblclick(timeout=10000)
    fill_required(frame, "#ext-comp-1167", line["vat_rate"], log, "KDV oranı")
    frame.locator("#ext-comp-1167").press("Enter")
    finish_cell_edit(page, frame)

    if line["vat_rate"] == "0":
        set_exemption(page, frame, last_grid_row(frame), log)
        finish_cell_edit(page, frame)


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
        frame.locator("#ext-gen591").click(timeout=30000)
        pick_list_item(page, frame, [data["city"], data["city"].upper()], "Şehir", log=log)
        log(f"Şehir: {data['city']}")
    except Exception as error:
        raise RuntimeError(f"Şehir seçilemedi: {error}")

    try:
        frame.locator("#ext-gen687").click(timeout=30000)
        pick_list_item(page, frame, ["İade"], "Fatura tipi", log=log)
        log("Fatura tipi: İade")
    except Exception as error:
        raise RuntimeError(f"Fatura tipi İade seçilemedi: {error}")

    set_invoice_date(page, frame, log)

    try:
        frame.locator("#ext-gen673").click(timeout=30000)
        pick_list_item(page, frame, ["Temel Fatura"], "Senaryo", log=log)
        log("Senaryo: Temel Fatura")
    except Exception as error:
        raise RuntimeError(f"Temel Fatura seçilemedi: {error}")

    try:
        frame.locator("#ext-gen651").click(timeout=30000)
        pick_list_item(page, frame, [re.compile(r"^\s*BAF\s*-")], "Seri", log=log)
        log("Seri: BAF")
    except Exception as error:
        raise RuntimeError(f"BAF serisi seçilemedi: {error}")

    set_currency(page, frame, data, log)

    try:
        frame.locator("#ext-gen847").click()
    except Exception:
        pass
    fill_any(frame, ["#dfIadeFaturaIssueDate"], data["original_invoice_date"], log, "Orijinal fatura tarihi")
    frame.locator("#dfIadeFaturaIssueDate").press("Tab")
    fill_any(frame, ["#txtiadeFaturaid"], data["original_invoice_no"], log, "Orijinal fatura no")

    try:
        frame.locator("#ext-gen838").click()
    except Exception:
        pass

    for number, line in enumerate(data["lines"], start=1):
        add_line(page, frame, line, number, log)
    return frame


def click_save(frame, log):
    frame.get_by_role("cell", name="Kaydet", exact=True).click(timeout=10000)
    log("Kaydet'e basıldı.")
    try:
        frame.locator("#ext-comp-1253 > .x-btn-small > tr:nth-child(3) > .x-btn-bc").click(timeout=5000)
    except Exception:
        pass
    try:
        frame.get_by_role("button", name="Tamam", exact=True).click(timeout=5000)
    except Exception:
        pass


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
            "mode": "confirm",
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
        return self._thread is not None and self._thread.is_alive()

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

    def _back_to_main(self, page):
        """Her faturadan sonra sayfayı yeniler.

        ExtJS alan kimlikleri (#ext-gen…, #ext-comp-…) sayfa açıldıktan sonra
        oluşturulan bileşen sayısına göre artar; yenilemeden ikinci faturada
        aynı kimlikler başka alanlara denk gelebilir.
        """
        page.wait_for_timeout(1500)
        page.reload(wait_until="domcontentloaded", timeout=60000)
        if not self._wait_main_screen(page, 0.5, auto_company=True):
            self._set(phase="login", message="Oturum düştü. Tarayıcıda tekrar giriş yap.")
            self._log("Ana ekran gelmedi, tekrar giriş bekleniyor.", "warn")
            if not self._wait_main_screen(page, LOGIN_TIMEOUT_MINUTES):
                raise RuntimeError("Tekrar giriş süresi doldu.")

    def _screenshot(self, page, data):
        try:
            folder = Path(__file__).resolve().parent / "hatalar"
            folder.mkdir(exist_ok=True)
            path = folder / f"{datetime.now():%Y%m%d_%H%M%S}_{data['original_invoice_no']}.png"
            page.screenshot(path=str(path), full_page=True)
            self._log(f"Ekran görüntüsü kaydedildi: hatalar\\{path.name}", "warn")
        except Exception:
            pass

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
                try:
                    self._process(page, invoices, mode)
                    self._set(phase="done", current=None,
                              message="Bitti. Sonuçları ISIS'te kontrol et, sonra tarayıcıyı kapat.")
                    self._log("Tüm faturalar işlendi.")
                    self._wait_decision({"close"})
                except StopRequested:
                    self._log("Kullanıcı durdurdu.", "warn")
                finally:
                    try:
                        context.close()
                        browser.close()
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

    def _process(self, page, invoices, mode):
        self._set(phase="login", message="Açılan tarayıcıda ISIS'e kullanıcı adı, şifre ve CAPTCHA ile giriş yap.")
        self._log("ISIS açılıyor…")
        page.goto(ISIS_URL, wait_until="domcontentloaded", timeout=60000)
        if not self._wait_main_screen(page, LOGIN_TIMEOUT_MINUTES):
            raise RuntimeError(f"{LOGIN_TIMEOUT_MINUTES} dakikada giriş yapılmadı.")
        self._log("Giriş algılandı.")

        for index, data in enumerate(invoices, start=1):
            self._check_stop()
            self._set(phase="filling", index=index, current=data,
                      message=f"{data['original_invoice_no']} dolduruluyor…")
            self._log(f"[{index}/{len(invoices)}] {data['pdf_name']} — {data['original_invoice_no']}")
            try:
                frame = fill_invoice_form(page, data, self._log)
            except StopRequested:
                raise
            except Exception as error:
                self._log(f"Doldurulamadı: {str(error).splitlines()[0]}", "error")
                self._screenshot(page, data)
                self._result(data, "error", str(error).split("\n")[0][:300])
                self._back_to_main(page)
                continue

            if mode == "confirm":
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
                    click_save(frame, self._log)
                    self._result(data, "saved", "Kaydet tıklandı")
                except Exception as error:
                    self._log(f"Kaydedilemedi: {str(error).splitlines()[0]}", "error")
                    self._result(data, "error", str(error).split("\n")[0][:300])

            if index < len(invoices):
                self._back_to_main(page)
