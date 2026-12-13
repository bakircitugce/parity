"""ISIS İade Faturası — yerel sunucu.

Çalıştır:  python app.py   (ya da baslat.bat)
Tarayıcıda http://127.0.0.1:8765 açılır.
"""
import copy
import csv
import io
import zipfile
import re
import shutil
import tempfile
import threading
import uuid
import webbrowser
from pathlib import Path
from typing import List

import uvicorn
from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

import core
import learning
from config import HOST, PORT
from isis_bot import IsisRunner

BASE = Path(__file__).resolve().parent
WORK = Path(tempfile.mkdtemp(prefix="isis_iade_"))

app = FastAPI(title="ISIS İade")
runner = IsisRunner()
STATE = {"pdfs": {}, "pdf_data": {}, "raw": {}, "sap_df": None, "sap_name": None, "mapping": {}}


def on_result(data, status, message):
    try:
        learning.record(STATE["raw"].get(data["id"]), data, status, message)
    except Exception as error:
        print("Öğrenme kaydı yazılamadı:", error)


runner.on_result = on_result


def safe_name(name):
    return re.sub(r"[^\w.\-ğüşıöçĞÜŞİÖÇ ]", "_", Path(name or "dosya").name)


def analysis_response():
    df = STATE["sap_df"]
    records = core.sap_records(df, STATE["mapping"])
    book = core.load_address_book()
    returned = learning.returned_invoices()
    invoices = []
    for pid in STATE["pdfs"]:
        inv = core.build_invoice(pid, STATE["pdf_data"][pid], records, book)
        done = returned.get(core.norm_invoice_no(inv["invoice_no"]))
        if done:
            inv["already_returned"] = done
            inv["issues"].append({"level": "error", "code": "dup",
                                  "text": f"Bu faturaya {done} tarihinde zaten iade kesildi."})
        STATE["raw"][pid] = copy.deepcopy(inv)
        learning.enrich(inv)
        core.finalize(inv)
        if inv["trusted"] and inv["status"] == "ok":
            inv["status"] = "safe"
        inv["selected"] = inv["status"] in ("ok", "safe") and not inv["block_reason"]
        invoices.append(inv)
    core.mark_duplicates(invoices)
    return {
        "invoices": invoices,
        "sap": {
            "file": STATE["sap_name"],
            "rows": len(records),
            "columns": list(df.columns),
            "mapping": STATE["mapping"],
            "fields": {k: v[0] for k, v in core.SAP_FIELDS.items()},
        },
    }


def _collect(uploads_bytes):
    """(ad, içerik) listesinden PDF/XML çiftlerini çıkarır; ZIP'leri açar."""
    files = []
    for name, data in uploads_bytes:
        low = name.lower()
        if low.endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for info in z.infolist():
                        inner = Path(info.filename).name
                        if info.is_dir() or inner.startswith(".") or "__MACOSX" in info.filename:
                            continue
                        if inner.lower().endswith((".pdf", ".xml")):
                            files.append((inner, z.read(info)))
            except zipfile.BadZipFile:
                continue
        elif low.endswith((".pdf", ".xml")):
            files.append((name, data))
    return files


def _ingest(files):
    """XML varsa XML'den (kesin), yoksa PDF'ten okur. Aynı faturanın PDF'i görüntü için eşlenir."""
    entries = {}   # fatura no -> {data, view, pdf}
    pdf_only = []
    for name, data in sorted(files, key=lambda f: not f[0].lower().endswith(".xml")):
        pid = uuid.uuid4().hex[:10]
        path = WORK / "pdf" / f"{pid}_{safe_name(name)}"
        path.write_bytes(data)
        parsed = None
        if name.lower().endswith(".xml"):
            try:
                parsed = core.parse_ubl(data, name)
            except Exception as error:
                parsed = {"pdf_name": name, "read_error": f"XML okunamadı: {error}", "notes": [], "lines": []}
        else:
            embedded = core.pdf_embedded_xml(path)
            if embedded:
                try:
                    parsed = core.parse_ubl(embedded, name)
                    parsed["notes"].append("Veriler PDF'in içine gömülü e-Fatura XML'inden okundu.")
                except Exception:
                    parsed = None
            if parsed is None:
                # aynı faturanın XML'i zaten geldiyse PDF'i sadece görüntü olarak bağla
                stem = Path(name).stem.upper()
                match = next((k for k in entries if k and k in stem), None)
                if match:
                    entries[match]["view"] = path
                    continue
                parsed = core.extract_invoice(path, name)
        key = core.norm_invoice_no(parsed.get("invoice_no")) or pid
        if key in entries and parsed.get("source") != "XML":
            entries[key]["view"] = entries[key]["view"] if str(entries[key]["view"]).endswith(".pdf") else path
            continue
        entries[key] = {"pid": pid, "data": parsed, "view": path}
    return entries, pdf_only


@app.post("/api/analyze")
async def analyze(pdfs: List[UploadFile] = File(...), sap: UploadFile = File(...)):
    if runner.running:
        raise HTTPException(409, "ISIS işlemi sürerken yeni kontrol başlatılamaz.")
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "pdf").mkdir(parents=True, exist_ok=True)

    sap_path = WORK / safe_name(sap.filename)
    sap_path.write_bytes(await sap.read())
    try:
        df = core.read_sap_file(sap_path)
    except Exception as error:
        raise HTTPException(400, str(error))

    STATE.update({"pdfs": {}, "pdf_data": {}, "raw": {}, "sap_df": df, "sap_name": sap.filename,
                  "mapping": core.detect_mapping(list(df.columns))})
    uploads = [(u.filename, await u.read()) for u in pdfs]
    entries, _ = _ingest(_collect(uploads))
    for entry in entries.values():
        STATE["pdfs"][entry["pid"]] = entry["view"]
        STATE["pdf_data"][entry["pid"]] = entry["data"]

    if not STATE["pdfs"]:
        raise HTTPException(400, "Yüklenenler arasında PDF, XML ya da bunları içeren ZIP yok.")
    if not STATE["mapping"].get("reference") or not STATE["mapping"].get("amount"):
        missing = [core.SAP_FIELDS[f][0] for f in ("reference", "amount") if not STATE["mapping"].get(f)]
        result = analysis_response()
        result["warning"] = "SAP'te şu sütunlar bulunamadı: " + ", ".join(missing) + ". Sütun eşleştirmesinden seç."
        return result
    return analysis_response()


@app.post("/api/rematch")
def rematch(mapping: dict = Body(..., embed=True)):
    if STATE["sap_df"] is None:
        raise HTTPException(400, "Önce dosyaları yükle.")
    columns = set(STATE["sap_df"].columns)
    STATE["mapping"] = {k: (v if v in columns else None) for k, v in mapping.items() if k in core.SAP_FIELDS}
    return analysis_response()


@app.get("/api/pdf/{pid}")
def get_pdf(pid: str):
    path = STATE["pdfs"].get(pid)
    if not path or not path.exists():
        raise HTTPException(404, "PDF bulunamadı.")
    media = "application/pdf" if path.suffix.lower() == ".pdf" else "text/xml"
    return FileResponse(path, media_type=media, headers={"Content-Disposition": "inline"})


@app.post("/api/run")
def run(invoices: list = Body(...), mode: str = Body("auto")):
    if mode not in ("confirm", "auto"):
        raise HTTPException(400, "Geçersiz mod.")
    if not invoices:
        raise HTTPException(400, "Seçili fatura yok.")
    try:
        payload = [core.to_bot_payload(inv) for inv in invoices]
        core.save_addresses(payload)
        runner.start(payload, mode)
    except (ValueError, RuntimeError) as error:
        raise HTTPException(400, str(error))
    return {"ok": True, "count": len(payload)}


@app.post("/api/rate")
def save_rate(entry: dict = Body(...)):
    """Arayüzde girilen kuru o tarih ve para birimi için hatırlar."""
    rate = core.parse_rate(entry.get("exchange_rate"))
    if rate:
        learning.remember_rate(entry.get("currency"), entry.get("rate_date"), core.fmt_rate_isis(rate))
    return {"ok": True}


@app.post("/api/address")
def save_address(entry: dict = Body(...)):
    """Arayüzde girilen adresi hemen adres defterine kaydeder."""
    core.save_addresses([entry])
    return {"ok": True}


@app.get("/api/learning")
def learning_summary():
    return learning.summary()


@app.post("/api/learning/forget")
def learning_forget(item: dict = Body(...)):
    learning.forget(item.get("vkn"), item.get("field"), item.get("from"), item.get("to"))
    return learning.summary()


@app.get("/api/results.csv")
def results_csv():
    snap = runner.snapshot()
    payloads = {p["id"]: p for p in runner.payloads}
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["Sonuç", "Açıklama", "Orijinal fatura no", "Orijinal tarih", "Firma", "VKN",
                     "Para birimi", "Kur", "Matrah", "KDV", "Toplam", "Satırlar", "Dosya"])
    names = {"saved": "Kaydedildi", "skipped": "Atlandı", "error": "Hata", "not_run": "İşlenmedi"}
    tr = lambda v: (v or "").replace(".", ",")
    for r in snap.get("results", []):
        p = payloads.get(r["id"], {})
        lines = " + ".join(f"{l['amount']} (%{l['vat_rate']})" for l in p.get("lines", []))
        writer.writerow([names.get(r["status"], r["status"]), r.get("message", ""), p.get("original_invoice_no", ""),
                         p.get("original_invoice_date", ""), p.get("firm_name", ""), p.get("vkn", ""),
                         p.get("currency", ""), tr(p.get("exchange_rate")), tr(p.get("net")),
                         tr(p.get("vat_amount")), tr(p.get("total")), lines, p.get("pdf_name", "")])
    stamp = __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M")
    return Response(out.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="iade_sonuclari_{stamp}.csv"'})


@app.get("/api/status")
def status():
    return runner.snapshot()


@app.post("/api/decision")
def decision(action: str = Body(..., embed=True)):
    if action not in ("save", "skip", "stop", "close"):
        raise HTTPException(400, "Geçersiz karar.")
    runner.decide(action)
    return {"ok": True}


@app.middleware("http")
async def no_cache(request, call_next):
    """Güncellemeden sonra tarayıcı eski arayüzü göstermesin."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")


if __name__ == "__main__":
    url = f"http://{HOST}:{PORT}"
    print("=" * 60)
    print(" ISIS İade Faturası arayüzü:", url)
    print(" Kapatmak için bu pencerede Ctrl+C")
    print("=" * 60)
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
