"""PDF okuma, SAP dökümünü okuma ve faturaları SAP ile karşılaştırma."""
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import pandas as pd
from pypdf import PdfReader

import json
import urllib.request
import xml.etree.ElementTree as ET

from config import (ADDRESS_BOOK_FILE, AMOUNT_TOLERANCE, CURRENCY_LABELS,
                    DEFAULT_VAT_RATE, OWN_VKNS, TCMB_DAY_OFFSET, TCMB_RATE_FIELD)

CENT = Decimal("0.01")
ALLOWED_VAT = {0, 1, 8, 10, 18, 20}


# ============================================================
# SAYI / TARİH YARDIMCILARI
# ============================================================

def parse_amount(value):
    """'51.656,07', '51656.07', '1.234', 51656.07, '1.234,50-' -> Decimal (veya None)."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and value != value:  # NaN
            return None
        return Decimal(str(round(value, 2)))

    s = str(value).strip()
    for token in ("TRY", "TL", "₺", "EUR", "USD", "GBP", "€", "$", " ", "\xa0"):
        s = s.replace(token, "")
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative, s = True, s[1:-1]
    if s.endswith("-"):          # SAP sondaki eksi
        negative, s = True, s[:-1]
    if s.startswith("-"):
        negative, s = True, s[1:]
    s = s.rstrip(".,")
    if not s or not re.fullmatch(r"[\d.,]+", s):
        return None

    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        s = parts[0] + "." + parts[1] if len(parts) == 2 else s.replace(",", "")
    elif "." in s:
        parts = s.split(".")
        if not (len(parts) == 2 and len(parts[1]) in (1, 2)):
            s = s.replace(".", "")  # binlik ayraç

    try:
        number = Decimal(s)
    except InvalidOperation:
        return None
    return -number if negative else number


def q2(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP) if value is not None else None


def fmt_isis(value):
    """ISIS'e yazılacak biçim: 51656,07"""
    return f"{q2(value):.2f}".replace(".", ",")


def fmt_tr(value):
    if value is None:
        return "-"
    return f"{q2(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def dec_str(value):
    return f"{q2(value):.2f}" if value is not None else None


def parse_date(value):
    if value is None:
        return None
    if isinstance(value, float) and value != value:
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and 20000 < value < 80000:  # Excel seri tarih
        return date(1899, 12, 30) + timedelta(days=int(value))
    s = str(value).strip().split(" ")[0]
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y.%m.%d", "%d.%m.%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def fmt_date(d):
    return d.strftime("%d.%m.%Y") if d else ""


def norm_invoice_no(value):
    if value is None:
        return ""
    s = str(value).strip()
    if re.fullmatch(r"\d+\.0", s):  # Excel'in sayıya çevirdiği referans
        s = s[:-2]
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def trailing_number(value):
    match = re.search(r"(\d+)$", value or "")
    return int(match.group(1)) if match else None


def norm_currency(value):
    s = str(value or "").strip().upper()
    return "TRY" if s in ("TL", "YTL", "TRL", "₺", "TÜRK LİRASI") else s


def parse_rate(value):
    """Döviz kuru: tek ayraç her zaman ondalıktır (49.5647 / 49,5647)."""
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    s = str(value).strip().replace(" ", "")
    if not re.fullmatch(r"[\d.,]+", s or "x"):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    try:
        number = Decimal(s)
    except InvalidOperation:
        return None
    return number if number > 0 else None


def fmt_rate_isis(value):
    """ISIS kur alanı noktalı yazılıyor: 49.56470"""
    text = format(value.normalize(), "f")
    if "." not in text:
        text += ".0"
    whole, frac = text.split(".")
    return f"{whole}.{frac.ljust(4, '0')}"


# ============================================================
# ADRES DEFTERİ
# ============================================================

ADDRESS_FIELDS = ("street", "building", "postal_code", "district", "city", "tax_office")
BASE_DIR = Path(__file__).resolve().parent


def load_address_book():
    path = BASE_DIR / ADDRESS_BOOK_FILE
    seed = BASE_DIR / "adresler.ornek.json"
    if not path.exists() and seed.exists():
        path.write_text(seed.read_text(encoding="utf-8"), encoding="utf-8")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_addresses(entries):
    """entries: [{vkn, firm_name, street, ...}] — adres defterine ekler/günceller."""
    book = load_address_book()
    for e in entries:
        vkn = str(e.get("vkn", "")).strip()
        if not vkn or not all(str(e.get(f, "")).strip() for f in ("street", "district", "city", "tax_office")):
            continue
        book[vkn] = {"firm_name": e.get("firm_name", "")}
        book[vkn].update({f: str(e.get(f, "")).strip() for f in ADDRESS_FIELDS})
    (BASE_DIR / ADDRESS_BOOK_FILE).write_text(json.dumps(book, ensure_ascii=False, indent=2), encoding="utf-8")


# ============================================================
# PDF OKUMA
# ============================================================

def normalize_text(text):
    text = text.replace("\xa0", " ").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def read_pdf_text(pdf_path):
    parts = []
    reader = PdfReader(str(pdf_path))
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:
            parts.append("")
    return normalize_text("\n".join(parts))


def find_first(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            return match.group(1).strip()
    return ""


AMOUNT_RX = r"([\d][\d.,]*)"
CUR_CODES = "|".join(CURRENCY_LABELS)

COMPANY_HINT = re.compile(
    r"(A\.?\s?Ş|ANONİM|LTD|LİMİTED|ŞTİ|SAN\.|TİC\.|TİCARET|SANAYİ|HOLDİNG|KOOP)", re.IGNORECASE
)
SKIP_LINE = re.compile(
    r"(\b(e-?FATURA|e-?ARŞİV|SAYIN|ETTN|SENARYO|ÖZELLEŞTİRME|TEL|FAX|WEB|E-?POSTA|KEP|ADRES|MERS[İI]S)\b"
    r"|S[İI]C[İI]L|SERMAYE|VERG[İI]\s*DA[İI]RES|:)", re.IGNORECASE)
VKN_RX = re.compile(
    r"(?:VKN\s*/\s*TCKN|V\.?K\.?N\.?|Vergi\s*(?:Kimlik\s*)?(?:No|Numarası))\s*[:\-]?\s*(\d{10,11})", re.IGNORECASE
)
FILE_NAME_RX = re.compile(r"^(\d{10,11})_([A-Z0-9]{16})_(\d{10,11})")


def guess_firm_name(text, vkn):
    """Satıcı unvanını tahmin et: VKN'nin geçtiği yerden önceki satırlarda şirket ibaresi arar."""
    head = text[: text.index(vkn)]
    lines = [l.strip() for l in head.split("\n") if l.strip()]
    for line in reversed(lines[-12:]):
        if COMPANY_HINT.search(line) and not SKIP_LINE.search(line) and len(line) <= 120:
            return line
    return ""


def detect_currency(text):
    explicit = find_first(text, [
        rf"(?:Para\s*Birimi|Döviz\s*(?:Cinsi|Türü|Kodu)|Currency)\s*[:\-]?\s*({CUR_CODES}|TRY|TL)\b",
    ])
    if explicit:
        return norm_currency(explicit)
    counts = {c: len(re.findall(rf"[\d][\d.,]*\s*{c}\b", text)) for c in CURRENCY_LABELS}
    counts["TRY"] = len(re.findall(r"[\d][\d.,]*\s*(?:TL|TRY)\b", text))
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else "TRY"


PCT = r"%\s*(\d{1,2})(?:[.,]\d+)?"
MATRAH_LABEL = re.compile(r"KDV\s*\(\s*" + PCT + r"\s*\)\s*Matrah(?:ı)?", re.IGNORECASE)
VAT_LABEL = re.compile(r"(?:Hesaplanan\s*)?KDV\s*\(?\s*" + PCT + r"\s*\)?(?!\s*Matrah)", re.IGNORECASE)
AMOUNT_ONLY = re.compile(r"([\d][\d.,]*)\s*(?:USD|EUR|GBP|TL|TRY)?\b")


def labeled_amounts(text, label_rx, region=None):
    """Oran etiketli tutarları okur. İki düzeni de tanır:
    'KDV (%20) Matrah 500,00'  ve  etiketler alt alta + tutarlar sonra sırayla."""
    region = region or text
    labels = [m for m in label_rx.finditer(region)]
    if not labels:
        return {}
    inline = []
    for m in labels:
        after = region[m.end():]
        hit = re.match(r"[ \t]*[:\-]?[ \t]*([\d][\d.,]*)", after)
        inline.append(parse_amount(hit.group(1)) if hit else None)
    if all(v is not None for v in inline):
        return {int(m.group(1)): v for m, v in zip(labels, inline)}
    # blok düzeni: son etiketten sonraki tutarlar etiket sırasıyla
    tail = region[labels[-1].end():]
    values = [parse_amount(v) for v in AMOUNT_ONLY.findall(tail)][: len(labels)]
    if len(values) < len(labels) or any(v is None for v in values):
        return {}
    return {int(m.group(1)): v for m, v in zip(labels, values)}


def extract_lines(text):
    """KDV oranına göre matrahları çıkarır: {oran: matrah}"""
    totals_start = re.search(r"Mal\s*Hizmet\s*Toplam\s*Tutarı", text, re.IGNORECASE)
    region = text[totals_start.start():] if totals_start else text
    lines = {r: v for r, v in labeled_amounts(text, MATRAH_LABEL, region).items() if v is not None}
    if not lines:
        for rate, vat in re.findall(
                r"Hesaplanan\s*KDV\s*\(?\s*" + PCT + r"\s*\)?\s*[:\-]?\s*" + AMOUNT_RX, text, re.IGNORECASE):
            rate, vat = int(rate), parse_amount(vat)
            if rate > 0 and vat is not None and rate not in lines:
                lines[rate] = q2(vat * 100 / rate)
    return lines


def vat_amounts(text):
    totals_start = re.search(r"Mal\s*Hizmet\s*Toplam\s*Tutarı", text, re.IGNORECASE)
    region = text[totals_start.start():] if totals_start else text
    # "KDV (%20) Matrah" etiketlerini çıkarıp KDV tutar bloğunu oku
    cleaned = MATRAH_LABEL.sub(" ", region)
    after_matrah = cleaned
    found = labeled_amounts(cleaned, VAT_LABEL, after_matrah)
    return sum(found.values(), Decimal(0)) if found else None


# ============================================================
# TCMB KURU
# ============================================================

_TCMB_CACHE = {}


def tcmb_rate(currency, invoice_date):
    """TCMB gösterge kuru. (kur, kur dosyası tarihi) ya da (None, hata) döner."""
    start = invoice_date - timedelta(days=TCMB_DAY_OFFSET)
    for back in range(0, 10):
        d = start - timedelta(days=back)
        url = f"https://www.tcmb.gov.tr/kurlar/{d:%Y%m}/{d:%d%m%Y}.xml"
        if url not in _TCMB_CACHE:
            try:
                with urllib.request.urlopen(url, timeout=8) as response:
                    _TCMB_CACHE[url] = response.read()
            except urllib.error.HTTPError as error:
                if error.code == 404:      # hafta sonu / tatil
                    _TCMB_CACHE[url] = None
                    continue
                return None, f"TCMB'ye ulaşılamadı ({error.code})"
            except Exception as error:
                return None, f"TCMB'ye ulaşılamadı ({error.__class__.__name__})"
        data = _TCMB_CACHE[url]
        if data is None:
            continue
        root = ET.fromstring(data)
        node = root.find(f".//Currency[@CurrencyCode='{currency}']")
        if node is None:
            return None, f"TCMB listesinde {currency} yok"
        value = parse_rate((node.findtext(TCMB_RATE_FIELD) or "").strip())
        unit = Decimal((node.findtext("Unit") or "1").strip() or "1")
        if value:
            return value / unit, d
    return None, "TCMB kuru bulunamadı"


def extract_invoice(pdf_path, original_name=None):
    """Bir PDF'ten iade için gereken bilgileri okur."""
    pdf_path = Path(pdf_path)
    name = original_name or pdf_path.name
    result = {"pdf_name": name, "read_error": None, "notes": []}
    try:
        text = read_pdf_text(pdf_path)
    except Exception as error:
        text = ""
        result["read_error"] = f"PDF açılamadı: {error}"
    if not text and not result["read_error"]:
        result["read_error"] = "PDF'te okunabilir metin yok (taranmış belge olabilir)."

    file_match = FILE_NAME_RX.match(Path(name).stem.upper())

    invoice_no = find_first(text, [
        r"Fatura\s*No\s*[:\-]?\s*([A-Z0-9_\-]{8,})",
        r"Fatura\s*Numarası\s*[:\-]?\s*([A-Z0-9_\-]{8,})",
        r"Belge\s*No\s*[:\-]?\s*([A-Z0-9_\-]{8,})",
        r"Invoice\s*No\s*[:\-]?\s*([A-Z0-9_\-]{8,})",
    ])
    invoice_no_source = "PDF"
    if not invoice_no:
        invoice_no = file_match.group(2) if file_match else Path(name).stem.strip()
        invoice_no_source = "dosya adı"

    invoice_date = parse_date(find_first(text, [
        r"Fatura\s*Tarihi\s*[:\-]?\s*(\d{2}[./\-]\d{2}[./\-]\d{4})",
        r"Düzenleme\s*Tarihi\s*[:\-]?\s*(\d{2}[./\-]\d{2}[./\-]\d{4})",
        r"Invoice\s*Date\s*[:\-]?\s*(\d{2}[./\-]\d{2}[./\-]\d{4})",
        r"\b(\d{2}\.\d{2}\.\d{4})\b",
    ]).replace("/", ".").replace("-", "."))

    goods_total = parse_amount(find_first(text, [
        r"Mal\s*Hizmet\s*Toplam\s*Tutarı\s*[:\-]?\s*" + AMOUNT_RX,
        r"Toplam\s*Matrah\s*[:\-]?\s*" + AMOUNT_RX,
    ]))
    discount = parse_amount(find_first(text, [r"Toplam\s*İskonto\s*[:\-]?\s*" + AMOUNT_RX])) or Decimal(0)
    pdf_total = parse_amount(find_first(text, [
        r"Vergiler\s*Dahil\s*Toplam\s*Tutar\s*[:\-]?\s*" + AMOUNT_RX,
        r"KDV\s*Dahil\s*Toplam\s*Tutar\s*[:\-]?\s*" + AMOUNT_RX,
        r"Ödenecek\s*Tutar\s*[:\-]?\s*" + AMOUNT_RX,
        r"Genel\s*Toplam\s*[:\-]?\s*" + AMOUNT_RX,
    ]))
    pdf_vat_total = vat_amounts(text)

    # --- satırlar (KDV oranına göre) ---
    by_rate = extract_lines(text)
    base_total = goods_total - discount if goods_total is not None else None
    if by_rate and base_total is not None:
        remainder = base_total - sum(by_rate.values())
        # KDV'den geri hesaplanan matrahta kuruş yuvarlaması olabilir
        rounding = sum((Decimal("0.005") * 100 / r for r in by_rate if r > 0), Decimal(0)) + CENT
        if abs(remainder) <= rounding:
            top = max(by_rate)
            by_rate[top] = q2(by_rate[top] + remainder)
        elif remainder > 0 and 0 not in by_rate:
            by_rate[0] = q2(remainder)
    elif by_rate and pdf_total is not None and 0 not in by_rate:
        # Mal/hizmet toplamı okunamadı: genel toplam - (matrah + KDV) = KDV'siz kısım
        with_vat = sum((n + q2(n * r / 100) for r, n in by_rate.items()), Decimal(0))
        remainder = pdf_total - with_vat
        if remainder > AMOUNT_TOLERANCE:
            by_rate[0] = q2(remainder)
            result["notes"].append(f"KDV'siz satır ({fmt_tr(remainder)}) genel toplamdan hesaplandı, PDF'le kontrol et.")
    if not by_rate:
        single = parse_amount(find_first(text, [
            r"KDV\s*Matrahı\s*[:\-]?\s*" + AMOUNT_RX,
            r"Vergi\s*Matrahı\s*[:\-]?\s*" + AMOUNT_RX,
            r"\bMatrah[ \t]*[:\-]?[ \t]*" + AMOUNT_RX,
        ])) or base_total
        rate_text = find_first(text, [r"KDV\s*Oranı\s*[:\-]?\s*%?\s*(\d{1,2})", r"KDV\s*\(?\s*%\s*(\d{1,2})",
                                      r"Hesaplanan\s*KDV\s*\(?\s*%\s*(\d{1,2})"])
        if single is not None:
            by_rate[int(rate_text) if rate_text else DEFAULT_VAT_RATE] = single
            if not rate_text:
                result["notes"].append(f"KDV oranı PDF'te bulunamadı, %{DEFAULT_VAT_RATE} varsayıldı.")
    lines = [{"vat_rate": r, "net": by_rate[r]} for r in sorted(by_rate, reverse=True)]

    # --- döviz ---
    currency = detect_currency(text)
    exchange_rate = None
    if currency != "TRY":
        exchange_rate = parse_rate(find_first(text, [
            rf"(?:Döviz\s*Kuru|Kur|Exchange\s*Rate)\s*(?:\(\s*(?:{CUR_CODES})\s*\))?\s*[:\-=]?\s*(\d+[.,]\d+)",
            rf"(?:{CUR_CODES})\s*Kuru\s*[:\-=]?\s*(\d+[.,]\d+)",
            rf"1\s*(?:{CUR_CODES})\s*=\s*(\d+[.,]\d+)",
        ]))

    # --- VKN: dosya adındaki satıcı VKN'si > PDF'teki ilk yabancı VKN ---
    excluded = set(OWN_VKNS)
    if file_match:
        excluded.add(file_match.group(3))
    vkn, vkn_source = "", ""
    if file_match and file_match.group(1) not in excluded:
        vkn, vkn_source = file_match.group(1), "dosya adı"
    else:
        found = [v for v in VKN_RX.findall(text) if v not in excluded]
        if found:
            vkn, vkn_source = found[0], "PDF"

    result.update({
        "invoice_no": invoice_no,
        "invoice_no_source": invoice_no_source,
        "invoice_date": invoice_date,
        "lines": lines,
        "pdf_vat_amount": pdf_vat_total if pdf_vat_total else None,
        "pdf_total": pdf_total,
        "currency": currency,
        "exchange_rate": exchange_rate,
        "vkn": vkn,
        "vkn_source": vkn_source,
        "firm_name": guess_firm_name(text, vkn) if vkn and vkn in text else "",
    })
    return result


# ============================================================
# UBL-TR XML OKUMA (e-Fatura'nın asıl hali — PDF'ten kesindir)
# Alan eşlemesi GİB UBL-TR 1.2.1 örneklerine ve firatkill/efatura (MIT) projesine dayanır.
# ============================================================

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _kids(el, name):
    return [c for c in list(el) if _local(c.tag) == name] if el is not None else []


def _kid(el, *path):
    for name in path:
        found = _kids(el, name)
        if not found:
            return None
        el = found[0]
    return el


def _txt(el, *path):
    node = _kid(el, *path) if path else el
    return (node.text or "").strip() if node is not None and node.text else ""


def tr_upper(text):
    return (text or "").replace("i", "İ").replace("ı", "I").upper()


def _party(party_root):
    party = _kid(party_root, "Party")
    if party is None:
        return {}
    vkn = ""
    for ident in _kids(party, "PartyIdentification"):
        node = _kid(ident, "ID")
        if node is not None and node.get("schemeID", "").upper() in ("VKN", "TCKN"):
            vkn = (node.text or "").strip()
            break
    name = _txt(party, "PartyName", "Name")
    if not name:  # şahıs firması
        person = _kid(party, "Person")
        name = " ".join(x for x in (_txt(person, "FirstName"), _txt(person, "FamilyName")) if x)
    addr = _kid(party, "PostalAddress")
    building = " ".join(x for x in (_txt(addr, "BuildingName"), _txt(addr, "BuildingNumber")) if x)
    return {
        "vkn": vkn,
        "name": name,
        "street": _txt(addr, "StreetName"),
        "building": f"No:{building}" if building and not building.lower().startswith("no") else building,
        "postal_code": _txt(addr, "PostalZone"),
        "district": _txt(addr, "CitySubdivisionName"),
        "city": tr_upper(_txt(addr, "CityName")),
        "tax_office": _txt(party, "PartyTaxScheme", "TaxScheme", "Name"),
    }


def parse_ubl(xml_bytes, name):
    """UBL-TR fatura XML'ini extract_invoice ile aynı yapıya çevirir."""
    root = ET.fromstring(xml_bytes)
    if _local(root.tag) != "Invoice":
        raise ValueError("XML bir e-Fatura (Invoice) belgesi değil.")
    result = {"pdf_name": name, "read_error": None, "notes": [], "source": "XML"}
    supplier = _party(_kid(root, "AccountingSupplierParty"))
    customer = _party(_kid(root, "AccountingCustomerParty"))
    currency = norm_currency(_txt(root, "DocumentCurrencyCode")) or "TRY"

    # KDV (vergi kodu 0015) oran bazında matrah + istisna kodu
    by_rate, exemptions = {}, {}
    for total in _kids(root, "TaxTotal"):
        for sub in _kids(total, "TaxSubtotal"):
            category = _kid(sub, "TaxCategory")
            if _txt(category, "TaxScheme", "TaxTypeCode") not in ("", "0015"):
                continue
            percent = _txt(sub, "Percent") or _txt(category, "Percent") or "0"
            rate = int(Decimal(percent))
            base = parse_rate(_txt(sub, "TaxableAmount")) or Decimal(0)
            by_rate[rate] = q2(by_rate.get(rate, Decimal(0)) + base)
            code = _txt(category, "TaxExemptionReasonCode")
            if code:
                exemptions[rate] = code
    monetary = _kid(root, "LegalMonetaryTotal")
    tax_exclusive = parse_rate(_txt(monetary, "TaxExclusiveAmount"))
    known = sum(by_rate.values(), Decimal(0))
    if tax_exclusive and tax_exclusive - known > AMOUNT_TOLERANCE:
        # bazı belgelerde istisna satırının matrahı yazılmaz: vergi hariç toplamdan tamamla
        by_rate[0] = q2(by_rate.get(0, Decimal(0)) + tax_exclusive - known)
        result["notes"].append(f"%0 matrahı ({fmt_tr(tax_exclusive - known)}) XML'de yazmıyor, vergi hariç toplamdan hesaplandı.")
    for rate, code in exemptions.items():
        if rate == 0 and code != "351":
            result["notes"].append(f"Orijinal faturada %0 satırın istisna kodu {code}; ISIS'te 351 seçilecek, kontrol et.")

    # kur
    exchange_rate = None
    if currency != "TRY":
        for source in ("PricingExchangeRate", "TaxExchangeRate", "PaymentExchangeRate", "PaymentAlternativeExchangeRate"):
            node = _kid(root, source)
            if node is not None and _txt(node, "CalculationRate"):
                exchange_rate = parse_rate(_txt(node, "CalculationRate"))
                if source != "PricingExchangeRate":
                    result["notes"].append(f"Kur {source} alanından alındı.")
                break

    result.update({
        "invoice_no": _txt(root, "ID"),
        "invoice_no_source": "XML",
        "invoice_date": parse_date(_txt(root, "IssueDate")),
        "invoice_type": _txt(root, "InvoiceTypeCode"),
        "lines": [{"vat_rate": r, "net": by_rate[r]} for r in sorted(by_rate, reverse=True) if by_rate[r] > 0],
        "pdf_vat_amount": parse_rate(_txt(root, "TaxTotal", "TaxAmount")) or Decimal(0),
        "pdf_total": parse_rate(_txt(monetary, "TaxInclusiveAmount")) or parse_rate(_txt(monetary, "PayableAmount")),
        "currency": currency,
        "exchange_rate": exchange_rate,
        "vkn": supplier.get("vkn", ""),
        "vkn_source": "XML",
        "firm_name": supplier.get("name", ""),
        "address": {k: supplier.get(k, "") for k in ("street", "building", "postal_code", "district", "city", "tax_office")},
        "customer_vkn": customer.get("vkn", ""),
    })
    if result["vkn"] in OWN_VKNS:
        result["read_error"] = "XML'de satıcı sizin şirketiniz görünüyor; bu bir giden fatura olabilir."
    if result["invoice_type"] == "IADE":
        result["notes"].append("Bu belge zaten bir İADE faturası.")
    return result


def pdf_embedded_xml(pdf_path):
    """Bazı entegratörler UBL XML'ini PDF'in içine gömer."""
    try:
        attachments = PdfReader(str(pdf_path)).attachments
    except Exception:
        return None
    for name, contents in attachments.items():
        if name.lower().endswith(".xml") and contents:
            return contents[0]
    return None


# ============================================================
# SAP DÖKÜMÜ OKUMA
# ============================================================

SAP_FIELDS = {
    # alan: (arayüzde görünen ad, olası sütun başlıkları — öncelik sırasıyla)
    "reference": ("Referans (fatura no)", [
        "Referans", "Reference", "Ref.", "Referans belge no", "XBLNR",
        "Fatura no", "Fatura numarası", "Invoice number"]),
    "amount": ("Tutar", [
        "Belge pr.brm.cinsinden tutar", "BPB cinsinden tutar", "Amount in doc. curr.",
        "Amount in document currency", "WRBTR", "UPB cinsinden tutar", "Tutar (UPB)",
        "Amount in local currency", "Amount in LC", "DMBTR", "Tutar", "Amount"]),
    "currency": ("Para birimi", [
        "Belge para birimi", "Belge pr.brm.", "Document currency", "Para birimi",
        "Currency", "WAERS", "PB"]),
    "doc_date": ("Belge tarihi", [
        "Belge tarihi", "Document date", "BLDAT", "Fatura tarihi",
        "Kayıt tarihi", "Posting date", "BUDAT"]),
    "doc_no": ("SAP belge no", [
        "Belge numarası", "Belge no", "Document number", "DocumentNo", "BELNR"]),
    "vendor_name": ("Satıcı adı", [
        "Satıcı adı", "Vendor name", "Ad 1", "Name 1", "Hesap adı", "Account name",
        "Firma", "Unvan", "Name", "Ad"]),
    "vendor": ("Satıcı / hesap no", [
        "Satıcı", "Vendor", "Supplier", "Hesap", "Account", "LIFNR"]),
    "tax_code": ("Vergi kodu", ["Vergi kodu", "Tax code", "Vrg.kodu", "MWSKZ"]),
    "assignment": ("Tayin", ["Tayin", "Assignment", "ZUONR"]),
    "text": ("Metin", ["Metin", "Text", "SGTXT"]),
}

TR_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇ", "iissgguuoocc")


def norm_header(value):
    return re.sub(r"[^a-z0-9]", "", str(value).translate(TR_FOLD).lower())


def _read_raw_table(path):
    path = Path(path)
    errors = []
    readers = []
    if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        readers.append(lambda: pd.read_excel(path, header=None, dtype=object))
    readers.append(lambda: pd.read_html(str(path), header=None)[0])
    for encoding in ("utf-16", "utf-8-sig", "cp1254"):
        for sep in ("\t", "|", ";", ","):
            readers.append(lambda e=encoding, s=sep: pd.read_csv(
                path, header=None, dtype=object, sep=s, encoding=e, engine="python"))
    for reader in readers:
        try:
            df = reader()
            if df is not None and df.shape[1] >= 2 and df.shape[0] >= 2:
                return df
        except Exception as error:
            errors.append(str(error))
    raise ValueError("SAP dosyası okunamadı. Excel (.xlsx) olarak dışa aktarıp tekrar deneyin.")


def _alias_set():
    return {norm_header(a) for _, aliases in SAP_FIELDS.values() for a in aliases}


def read_sap_file(path):
    raw = _read_raw_table(path)
    aliases = _alias_set()
    best_row, best_score = 0, -1
    for i in range(min(30, len(raw))):
        score = sum(1 for cell in raw.iloc[i].tolist() if norm_header(cell) in aliases)
        if score > best_score:
            best_row, best_score = i, score
    if best_score < 2:
        raise ValueError("SAP dosyasında başlık satırı bulunamadı (Referans, Tutar gibi sütunlar).")

    headers, seen = [], {}
    for cell in raw.iloc[best_row].tolist():
        name = str(cell).strip() if cell is not None and str(cell) != "nan" else ""
        name = name or "Sütun"
        seen[name] = seen.get(name, 0) + 1
        headers.append(name if seen[name] == 1 else f"{name} ({seen[name]})")

    df = raw.iloc[best_row + 1:].copy()
    df.columns = headers
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df = df[[c for c in df.columns if not c.startswith("Sütun")]]
    df = df.reset_index(drop=True)
    return df


def detect_mapping(columns):
    normalized = {c: norm_header(re.sub(r"\s\(\d+\)$", "", c)) for c in columns}
    mapping, used = {}, set()
    for field, (_, aliases) in SAP_FIELDS.items():
        found = None
        for alias in aliases:  # tam eşleşme
            for col, n in normalized.items():
                if col not in used and n == norm_header(alias):
                    found = col
                    break
            if found:
                break
        if not found:  # içeren eşleşme (kısa adlarla yanlış eşleşmesin)
            for alias in aliases:
                a = norm_header(alias)
                if len(a) < 5:
                    continue
                for col, n in normalized.items():
                    if col not in used and a in n:
                        found = col
                        break
                if found:
                    break
        mapping[field] = found
        if found:
            used.add(found)
    return mapping


def sap_records(df, mapping):
    def cell(row, field):
        col = mapping.get(field)
        if not col or col not in row:
            return None
        value = row[col]
        if value is None or (isinstance(value, float) and value != value):
            return None
        return value

    records = []
    for index, row in df.iterrows():
        reference = cell(row, "reference")
        amount = parse_amount(cell(row, "amount"))
        if reference is None and amount is None:
            continue
        records.append({
            "row": int(index) + 1,
            "reference": "" if reference is None else str(reference).strip().removesuffix(".0"),
            "ref_norm": norm_invoice_no(reference),
            "assign_norm": norm_invoice_no(cell(row, "assignment")),
            "text_upper": str(cell(row, "text") or "").upper(),
            "amount": amount,
            "currency": norm_currency(cell(row, "currency")),
            "date": parse_date(cell(row, "doc_date")),
            "doc_no": str(cell(row, "doc_no") or "").removesuffix(".0"),
            "vendor": str(cell(row, "vendor") or "").removesuffix(".0"),
            "vendor_name": str(cell(row, "vendor_name") or "").strip(),
            "tax_code": str(cell(row, "tax_code") or ""),
        })
    return records


# ============================================================
# KARŞILAŞTIRMA
# ============================================================

def _find_sap_rows(invoice_no, records):
    target = norm_invoice_no(invoice_no)
    if not target:
        return [], None
    exact = [r for r in records if r["ref_norm"] == target]
    if exact:
        return exact, "Referans alanı birebir aynı"
    other = [r for r in records if r["assign_norm"] == target
             or (len(target) >= 8 and target in re.sub(r"[^A-Z0-9]", "", r["text_upper"]))]
    if other:
        return other, "Tayin/metin alanında bulundu"
    suffix = [r for r in records if len(r["ref_norm"]) >= 6
              and (target.endswith(r["ref_norm"]) or r["ref_norm"].endswith(target))]
    if suffix:
        return suffix, "Referans fatura no'nun sonuyla eşleşiyor"
    tail = trailing_number(target)
    if tail:
        numeric = [r for r in records if r["ref_norm"].isdigit() and int(r["ref_norm"]) == tail]
        if numeric:
            return numeric, "Sadece sıra numarası eşleşiyor (olası)"
    return [], None


def line_totals(lines):
    net = sum((l["net"] for l in lines), Decimal(0))
    vat = sum((q2(l["net"] * l["vat_rate"] / 100) for l in lines), Decimal(0))
    return q2(net), q2(vat), q2(net + vat)


def build_invoice(pdf_id, pdf_data, records, address_book):
    issues = []

    def add(level, text, code=None):
        issues.append({"level": level, "text": text, "code": code})

    if pdf_data.get("read_error"):
        add("error", pdf_data["read_error"])
    for note in pdf_data.get("notes", []):
        add("warn", note)
    if pdf_data.get("invoice_no_source") == "dosya adı":
        add("info", "Fatura no PDF metninde bulunamadı, dosya adından alındı.")

    vkn = pdf_data.get("vkn") or ""
    if not vkn:
        add("error", "Satıcı VKN'si bulunamadı. VKN'yi gir.", "vkn")

    lines = pdf_data.get("lines") or []
    if not lines:
        add("error", "Matrah PDF'te bulunamadı. Satır tutarını gir.", "netmissing")
    net, vat, total = line_totals(lines) if lines else (None, None, None)

    if pdf_data.get("pdf_total") is not None and total is not None:
        if abs(pdf_data["pdf_total"] - total) > AMOUNT_TOLERANCE:
            add("warn", f"PDF'teki genel toplam ({fmt_tr(pdf_data['pdf_total'])}) satırların toplamıyla "
                        f"({fmt_tr(total)}) tutmuyor. Satırları PDF'le karşılaştır.", "pdftotal")

    currency = pdf_data.get("currency") or "TRY"
    rate = pdf_data.get("exchange_rate")
    if currency != "TRY" and rate:
        add("info", f"Kur PDF'ten okundu: {rate}.")
    elif currency != "TRY":
        inv_date = pdf_data.get("invoice_date")
        if inv_date:
            rate, source = tcmb_rate(currency, inv_date)
            if rate:
                field = "döviz alış" if TCMB_RATE_FIELD == "ForexBuying" else "döviz satış"
                add("info", f"Kur TCMB'den alındı: {format(rate.normalize(), 'f')} "
                            f"({fmt_date(source)} tarihli liste, {field}). Kontrol et.")
            else:
                add("warn", f"Kur PDF'te yok, {source}. Kuru elle gir.", "rate")
        else:
            add("warn", "Kur PDF'te yok ve fatura tarihi okunamadı. Kuru elle gir.", "rate")

    # --- adres ---
    book = address_book.get(vkn) if vkn else None
    xml_address = pdf_data.get("address") or {}
    if book:
        address = {f: book.get(f, "") for f in ADDRESS_FIELDS}
    elif any(xml_address.values()):
        address = {f: xml_address.get(f, "") for f in ADDRESS_FIELDS}
        add("info", "Adres e-Fatura XML'inden alındı.")
    else:
        address = {f: "" for f in ADDRESS_FIELDS}
        if vkn:
            add("warn", "Bu VKN için kayıtlı adres yok. Adresi bir kez gir, sonra hatırlanır.", "address")

    # --- SAP ---
    sap = None
    rows, how = _find_sap_rows(pdf_data.get("invoice_no"), records)
    if rows:
        line_sum = sum((abs(r["amount"]) for r in rows if r["amount"] is not None), Decimal(0))
        sap_values = [line_sum] + [abs(r["amount"]) for r in rows if r["amount"] is not None]
        own_values = [("matrah", net), ("KDV dahil", total)]
        for l in lines:
            own_values.append((f"%{l['vat_rate']} satır matrahı", l["net"]))
        best = None
        for value in sap_values:
            for basis, own in own_values:
                if own is not None:
                    diff = abs(value - own)
                    if best is None or diff < best[0]:
                        best = (diff, basis, value)
        first = rows[0]
        sap = {
            "how": how, "lines": len(rows), "rows": [r["row"] for r in rows],
            "reference": first["reference"], "doc_no": first["doc_no"],
            "vendor": first["vendor"], "vendor_name": first["vendor_name"],
            "currency": first["currency"], "date": fmt_date(first["date"]), "tax_code": first["tax_code"],
            "amount": dec_str(best[2]) if best else dec_str(line_sum),
            "basis": best[1] if best else None,
            "diff": dec_str(best[0]) if best else None,
        }
        if "olası" in (how or ""):
            add("warn", f"SAP eşleşmesi zayıf: {how}.")
        if best is not None and best[0] > AMOUNT_TOLERANCE:
            add("warn", f"Tutar farkı var: SAP {fmt_tr(best[2])}, PDF matrah {fmt_tr(net)} / "
                        f"KDV dahil {fmt_tr(total)}.", "amount")
        if first["currency"] and first["currency"] != currency:
            add("info", f"Para birimi farklı: SAP {first['currency']}, PDF {currency}.")
        inv_date = pdf_data.get("invoice_date")
        if first["date"] and inv_date and first["date"] != inv_date:
            add("info", f"Tarih farklı: SAP {fmt_date(first['date'])}, PDF {fmt_date(inv_date)}.")
    else:
        add("missing", "SAP dökümünde bu fatura numarası bulunamadı.")

    if pdf_data.get("source") == "XML":
        firm_name = pdf_data.get("firm_name") or (book or {}).get("firm_name") or ""
    else:
        firm_name = (book or {}).get("firm_name") or (sap or {}).get("vendor_name") or pdf_data.get("firm_name") or ""
    invoice_date = fmt_date(pdf_data.get("invoice_date"))
    inv = {
        "id": pdf_id,
        "pdf_name": pdf_data["pdf_name"],
        "invoice_no": pdf_data.get("invoice_no") or "",
        "invoice_date": invoice_date,
        "firm_name": firm_name,
        "vkn": vkn,
        "vkn_source": pdf_data.get("vkn_source", ""),
        **address,
        "address_saved": bool(book),
        "source": pdf_data.get("source", "PDF"),
        "currency": currency,
        "exchange_rate": str(rate) if rate else "",
        "rate_date": invoice_date,
        "lines": [{"net": dec_str(l["net"]), "vat_rate": l["vat_rate"]} for l in lines],
        "net": dec_str(net), "vat_amount": dec_str(vat), "total": dec_str(total),
        "pdf_vat_amount": dec_str(pdf_data.get("pdf_vat_amount")),
        "pdf_total": dec_str(pdf_data.get("pdf_total")),
        "sap": sap,
        "issues": issues,
    }
    finalize(inv)
    inv["selected"] = inv["status"] == "ok" and not inv["block_reason"]
    return inv


def blocking_reason(inv):
    if inv.get("already_returned"):
        return f"Bu faturaya {inv['already_returned']} tarihinde zaten iade kesildi."
    if not inv.get("lines"):
        return "Satır yok."
    if any(parse_amount(l.get("net")) in (None, Decimal(0)) for l in inv["lines"]):
        return "Bir satırın tutarı eksik."
    cur = inv.get("currency")
    if cur != "TRY" and cur not in CURRENCY_LABELS:
        return f"{cur} para birimi tanımlı değil."
    if cur != "TRY" and not parse_rate(inv.get("exchange_rate")):
        return "Döviz kuru eksik."
    if not re.fullmatch(r"\d{10,11}", str(inv.get("vkn", ""))):
        return "VKN eksik."
    if str(inv.get("vkn")) in OWN_VKNS:
        return "VKN kendi şirketinize ait."
    missing = [label for f, label in (("street", "cadde"), ("district", "ilçe"), ("city", "şehir"),
                                      ("tax_office", "vergi dairesi")) if not str(inv.get(f, "")).strip()]
    if missing:
        return "Adres eksik: " + ", ".join(missing) + "."
    return None


def finalize(inv):
    levels = {i["level"] for i in inv["issues"]}
    inv["status"] = next((l for l in ("error", "missing", "warn") if l in levels), "ok")
    inv["block_reason"] = blocking_reason(inv)


def mark_duplicates(invoices):
    seen = {}
    for inv in invoices:
        seen.setdefault(norm_invoice_no(inv["invoice_no"]), []).append(inv)
    for key, group in seen.items():
        if key and len(group) > 1:
            names = ", ".join(i["pdf_name"] for i in group)
            for inv in group:
                inv["issues"].append({"level": "warn", "text": f"Aynı fatura no birden fazla PDF'te var: {names}"})
                if inv["status"] == "ok":
                    inv["status"] = "warn"
                inv["selected"] = False
    return invoices


# ============================================================
# ISIS'E GİDECEK VERİ
# ============================================================

def to_bot_payload(inv):
    """Arayüzden gelen (düzenlenmiş olabilir) satırı doğrulayıp bot verisine çevirir."""
    name = inv.get("pdf_name", "")
    reason = blocking_reason(inv)
    if reason:
        raise ValueError(f"{name}: {reason}")
    lines = []
    for l in inv["lines"]:
        net = q2(parse_amount(l["net"]))
        rate = int(str(l["vat_rate"]).replace("%", ""))
        if net <= 0 or rate not in ALLOWED_VAT:
            raise ValueError(f"{name}: satır tutarı veya KDV oranı geçersiz.")
        lines.append({"net": net, "vat_rate": rate})
    d = parse_date(inv.get("invoice_date"))
    if not d:
        raise ValueError(f"{name}: orijinal fatura tarihi geçersiz.")
    if not str(inv.get("invoice_no", "")).strip():
        raise ValueError(f"{name}: orijinal fatura no boş.")
    currency = norm_currency(inv.get("currency") or "TRY")
    if currency != "TRY" and currency not in CURRENCY_LABELS:
        raise ValueError(f"{name}: desteklenmeyen para birimi ({currency}).")
    rate_value, rate_date = None, None
    if currency != "TRY":
        rate_value = parse_rate(inv.get("exchange_rate"))
        rate_date = parse_date(inv.get("rate_date")) or d
    net, vat, total = line_totals(lines)
    return {
        "id": inv["id"],
        "pdf_name": name,
        "firm_name": inv.get("firm_name", ""),
        "original_invoice_no": str(inv["invoice_no"]).strip(),
        "original_invoice_date": fmt_date(d),
        "vkn": str(inv["vkn"]).strip(),
        **{f: str(inv.get(f, "")).strip() for f in ADDRESS_FIELDS},
        "currency": currency,
        "exchange_rate": fmt_rate_isis(rate_value) if rate_value else "",
        "rate_date": fmt_date(rate_date) if rate_date else "",
        "lines": [{"amount": fmt_isis(l["net"]), "vat_rate": str(l["vat_rate"]),
                   "net": dec_str(l["net"]), "vat": dec_str(q2(l["net"] * l["vat_rate"] / 100))}
                  for l in lines],
        "net": dec_str(net), "vat_amount": dec_str(vat), "total": dec_str(total),
    }
