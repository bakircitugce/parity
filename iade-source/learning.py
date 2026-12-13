"""Onaylarından ve düzeltmelerinden öğrenen hafıza.

ogrenme/kararlar.jsonl : her ISIS kararı (okunan değer → senin son hali → sonuç). İleride model eğitimi için veri.
ogrenme/firmalar.json  : VKN başına firma profili ve öğrenilmiş düzeltmeler.

Her öğrenilen şey açıklanabilir ve arayüzdeki "Öğrendiklerim" ekranından silinebilir.
"""
import json
import threading
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from config import LEARN_MIN_APPROVALS, LEARN_MIN_REPEATS

BASE = Path(__file__).resolve().parent / "ogrenme"
DECISIONS = BASE / "kararlar.jsonl"
PROFILES = BASE / "firmalar.json"
RATES = BASE / "kurlar.json"
LEARNED_FIELDS = ("firm_name", "currency")
_lock = threading.Lock()


def _load():
    try:
        return json.loads(PROFILES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(data):
    BASE.mkdir(exist_ok=True)
    tmp = PROFILES.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(PROFILES)


def _load_rates():
    try:
        return json.loads(RATES.read_text(encoding="utf-8"))
    except Exception:
        return {}


def remember_rate(currency, rate_date, rate):
    """Aynı gün ve para birimi için girdiğin kur, o tarihli diğer faturalarda kullanılır."""
    if not currency or currency == "TRY" or not rate_date or not rate:
        return
    with _lock:
        rates = _load_rates()
        rates.setdefault(currency, {})[rate_date] = str(rate)
        BASE.mkdir(exist_ok=True)
        RATES.write_text(json.dumps(rates, ensure_ascii=False, indent=2), encoding="utf-8")


def pattern_of(lines):
    rates = sorted({int(l["vat_rate"]) for l in lines}, reverse=True)
    return " + ".join(f"%{r}" for r in rates) if rates else "—"


def _net(lines):
    return sum((Decimal(str(l["net"])) for l in lines if l.get("net") not in (None, "")), Decimal(0))


def _snapshot(inv):
    return {
        "firm_name": inv.get("firm_name", ""),
        "currency": inv.get("currency", ""),
        "exchange_rate": inv.get("exchange_rate", ""),
        "lines": [{"net": str(l.get("net")), "vat_rate": int(l.get("vat_rate", 0))} for l in inv.get("lines", [])],
        "street": inv.get("street", ""),
        "city": inv.get("city", ""),
    }


# ============================================================
# ÖĞRENME: karar kaydı
# ============================================================

def record(raw_inv, final, status, message=""):
    """raw_inv: analizde okunan hali, final: ISIS'e giden hali, status: saved/skipped/error/not_run."""
    vkn = final.get("vkn") or (raw_inv or {}).get("vkn")
    if not vkn:
        return
    parsed = _snapshot(raw_inv or {})
    ended = _snapshot(final)
    edited = [k for k in parsed if k != "lines" and str(parsed[k]) != str(ended[k])]
    if parsed["lines"] != ended["lines"]:
        edited.append("lines")
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "vkn": vkn,
        "invoice_no": final.get("original_invoice_no") or final.get("invoice_no"),
        "pdf_name": final.get("pdf_name"),
        "status": status,
        "message": message,
        "parsed": parsed,
        "final": ended,
        "edited": edited,
        "sap": (raw_inv or {}).get("sap"),
    }
    if status == "saved":
        remember_rate(final.get("currency"), final.get("rate_date"), final.get("exchange_rate"))
    with _lock:
        BASE.mkdir(exist_ok=True)
        with DECISIONS.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        if status not in ("saved", "skipped"):
            return
        data = _load()
        p = data.setdefault(vkn, {
            "firm_name": "", "approved": 0, "skipped": 0, "currencies": {}, "patterns": {},
            "net_min": None, "net_max": None, "corrections": {}, "last": None,
        })
        if status == "skipped":
            p["skipped"] += 1
        else:
            p["approved"] += 1
            p["firm_name"] = ended["firm_name"] or p["firm_name"]
            p["currencies"][ended["currency"]] = p["currencies"].get(ended["currency"], 0) + 1
            pat = pattern_of(ended["lines"])
            p["patterns"][pat] = p["patterns"].get(pat, 0) + 1
            net = _net(ended["lines"])
            p["net_min"] = str(min(net, Decimal(p["net_min"]))) if p["net_min"] else str(net)
            p["net_max"] = str(max(net, Decimal(p["net_max"]))) if p["net_max"] else str(net)
            for field in LEARNED_FIELDS:
                before, after = str(parsed[field]), str(ended[field])
                if before and after and before != after:
                    slot = p["corrections"].setdefault(field, {}).setdefault(before, {})
                    slot[after] = slot.get(after, 0) + 1
        p["last"] = datetime.now().strftime("%d.%m.%Y")
        _save(data)


# ============================================================
# UYGULAMA: yeni faturaya öğrenileni uygula
# ============================================================

def enrich(inv):
    """Öğrenilmiş düzeltmeleri uygular, alışılmadık durumları işaretler, güven kararı verir."""
    inv["trusted"] = False
    inv["learned"] = []

    # kur: bu tarih için daha önce girdiğin kur
    if inv.get("currency", "TRY") != "TRY" and not inv.get("exchange_rate"):
        known = _load_rates().get(inv["currency"], {}).get(inv.get("rate_date"))
        if known:
            inv["exchange_rate"] = known
            inv["learned"].append("exchange_rate")
            inv["issues"] = [i for i in inv["issues"] if i.get("code") != "rate"]
            inv["issues"].append({"level": "info", "code": "learn",
                                  "text": f"Kur öğrenildi: {known} ({inv['rate_date']} için daha önce girdiğin kur)."})

    vkn = inv.get("vkn")
    if not vkn:
        return inv
    p = _load().get(vkn)

    def note(level, text, code="learn"):
        inv["issues"].append({"level": level, "text": text, "code": code})

    if not p or p.get("approved", 0) == 0:
        note("info", "Bu firmadan ilk fatura. Onayladıkça firma tanınacak.")
        return inv

    # 1) öğrenilmiş düzeltmeler
    for field, table in p.get("corrections", {}).items():
        current = str(inv.get(field, ""))
        options = table.get(current)
        if options:
            target, count = max(options.items(), key=lambda kv: kv[1])
            if count >= LEARN_MIN_REPEATS and target != current:
                inv[field] = target
                inv["learned"].append(field)
                label = {"firm_name": "Unvan", "currency": "Para birimi"}.get(field, field)
                note("info", f"{label} öğrenildi: “{current}” → “{target}” ({count} onaydan).")
    if not inv.get("firm_name") and p.get("firm_name"):
        inv["firm_name"] = p["firm_name"]
        inv["learned"].append("firm_name")

    approved = p["approved"]
    if approved < LEARN_MIN_APPROVALS:
        note("info", f"Bu firmadan {approved} onaylı fatura var; {LEARN_MIN_APPROVALS} onaydan sonra "
                     f"benzerleri “Güvenli” sayılacak.")
        return inv

    # 2) alışılmadık durumlar
    pat = pattern_of(inv.get("lines", []))
    if inv.get("lines") and pat not in p["patterns"]:
        usual = max(p["patterns"], key=p["patterns"].get)
        note("warn", f"Satır yapısı alışılmadık: bu firmanın {approved} onaylı faturasında “{usual}” vardı, "
                     f"bunda “{pat}”.")
    if inv.get("currency") not in p["currencies"]:
        note("warn", f"Para birimi alışılmadık: bu firma daha önce {', '.join(p['currencies'])} ile kesildi.")
    try:
        net = _net(inv.get("lines", []))
        lo, hi = Decimal(p["net_min"]), Decimal(p["net_max"])
        if net > hi * 3 or (lo > 0 and net < lo / 3):
            note("warn", f"Tutar bu firma için alışılmadık: önceki matrahlar {lo:.2f}–{hi:.2f} arasındaydı.")
    except Exception:
        pass

    # 3) güven
    total = approved + p.get("skipped", 0)
    skip_rate = p.get("skipped", 0) / total if total else 0
    # kur uyarısı güveni bozmaz: kur girilmeden fatura zaten gönderilemez
    blocking = {i["level"] for i in inv["issues"] if i.get("code") != "rate"} & {"error", "missing", "warn"}
    if not blocking and skip_rate < 0.2:
        inv["trusted"] = True
        note("info", f"Güvenli: bu firmadan {approved} onaylı fatura var ve bu fatura onlara benziyor.")
    elif skip_rate >= 0.2:
        note("info", f"Bu firmanın faturalarının %{int(skip_rate * 100)}'ini atlamışsın; otomatik güvenilmiyor.")
    return inv


def returned_invoices():
    """Daha önce ISIS'te kaydedilmiş iadeler: {normalize fatura no: tarih}"""
    found = {}
    if not DECISIONS.exists():
        return found
    with DECISIONS.open(encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except Exception:
                continue
            if entry.get("status") == "saved" and entry.get("invoice_no"):
                key = "".join(ch for ch in str(entry["invoice_no"]).upper() if ch.isalnum())
                found[key] = ".".join(reversed(entry["time"][:10].split("-")))
    return found


# ============================================================
# "ÖĞRENDİKLERİM" ekranı
# ============================================================

def summary():
    data = _load()
    decisions = 0
    if DECISIONS.exists():
        with DECISIONS.open(encoding="utf-8") as f:
            decisions = sum(1 for _ in f)
    firms = []
    for vkn, p in sorted(data.items(), key=lambda kv: -kv[1].get("approved", 0)):
        corrections = []
        for field, table in p.get("corrections", {}).items():
            for before, options in table.items():
                for after, count in options.items():
                    corrections.append({"field": field, "from": before, "to": after, "count": count,
                                        "active": count >= LEARN_MIN_REPEATS})
        firms.append({
            "vkn": vkn, "firm_name": p.get("firm_name", ""), "approved": p.get("approved", 0),
            "skipped": p.get("skipped", 0), "currencies": p.get("currencies", {}),
            "patterns": p.get("patterns", {}), "net_min": p.get("net_min"), "net_max": p.get("net_max"),
            "last": p.get("last"), "corrections": corrections,
            "trusted": p.get("approved", 0) >= LEARN_MIN_APPROVALS,
        })
    return {"decisions": decisions, "firms": firms,
            "min_approvals": LEARN_MIN_APPROVALS, "min_repeats": LEARN_MIN_REPEATS}


def forget(vkn, field=None, before=None, after=None):
    with _lock:
        data = _load()
        if vkn not in data:
            return
        if field is None:
            del data[vkn]
        else:
            table = data[vkn].get("corrections", {}).get(field, {})
            if before in table:
                table[before].pop(after, None)
                if not table[before]:
                    del table[before]
        _save(data)
