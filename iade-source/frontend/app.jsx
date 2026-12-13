/* ISIS İade Faturası — arayüz. Derleme: build.sh (esbuild) -> static/app.js */
const { useState, useEffect, useMemo, useRef } = React;

/* ---------------- yardımcılar ---------------- */
const nf = new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (v) => (v === null || v === undefined || v === "" || isNaN(+v) ? "—" : nf.format(+v));
const r2 = (n) => Math.round((n + Number.EPSILON) * 100) / 100;

function parseTr(value) {
  let s = String(value ?? "").trim().replace(/\s|TL|TRY|₺/gi, "");
  if (!s || !/^-?[\d.,]+$/.test(s)) return null;
  if (s.includes(",") && s.includes(".")) {
    s = s.lastIndexOf(",") > s.lastIndexOf(".") ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  } else if (s.includes(",")) {
    s = s.split(",").length === 2 ? s.replace(",", ".") : s.replace(/,/g, "");
  } else if (s.includes(".")) {
    const parts = s.split(".");
    if (!(parts.length === 2 && parts[1].length <= 2)) s = s.replace(/\./g, "");
  }
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

async function api(path, options = {}) {
  const res = await fetch(path, options);
  let body = null;
  try { body = await res.json(); } catch { /* boş */ }
  if (!res.ok) throw new Error((body && body.detail) || `Sunucu hatası (${res.status})`);
  return body;
}
const postJson = (path, data) =>
  api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

const STATUS = {
  safe: { label: "Güvenli", tone: "safe" },
  ok: { label: "Eşleşti", tone: "ok" },
  warn: { label: "Kontrol et", tone: "warn" },
  missing: { label: "SAP'te yok", tone: "bad" },
  error: { label: "Eksik bilgi", tone: "bad" },
};
const LEVEL_ORDER = ["error", "missing", "warn"];

const OWN_VKNS = ["7290021766"];
const CURRENCIES = ["TRY", "USD", "EUR", "GBP"];

function parseRate(value) {
  let s = String(value ?? "").trim().replace(/\s/g, "");
  if (!s || !/^[\d.,]+$/.test(s)) return null;
  if (s.includes(",") && s.includes(".")) s = s.lastIndexOf(",") > s.lastIndexOf(".") ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  else s = s.replace(",", ".");
  const n = Number(s);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function sums(lines) {
  let net = 0, vat = 0;
  lines.forEach((l) => {
    const n = parseTr(l.net);
    if (n !== null) { net += n; vat += r2((n * (Number(l.vat_rate) || 0)) / 100); }
  });
  return { net: r2(net), vat: r2(vat), total: r2(net + vat) };
}

function blockingReason(inv) {
  if (inv.already_returned) return `Bu faturaya ${inv.already_returned} tarihinde zaten iade kesildi.`;
  if (!inv.lines.length) return "Satır yok.";
  if (inv.lines.some((l) => !parseTr(l.net))) return "Bir satırın tutarı eksik.";
  if (inv.currency !== "TRY" && !parseRate(inv.exchange_rate)) return "Döviz kuru eksik.";
  if (!/^\d{10,11}$/.test(String(inv.vkn || ""))) return "VKN eksik.";
  if (OWN_VKNS.includes(String(inv.vkn))) return "VKN kendi şirketinize ait.";
  const missing = [["street", "cadde"], ["district", "ilçe"], ["city", "şehir"], ["tax_office", "vergi dairesi"]]
    .filter(([k]) => !String(inv[k] || "").trim()).map(([, l]) => l);
  if (missing.length) return `Adres eksik: ${missing.join(", ")}.`;
  return null;
}

function recompute(inv) {
  const out = { ...inv };
  const t = sums(inv.lines);
  const hasLines = inv.lines.length > 0 && inv.lines.every((l) => parseTr(l.net) !== null);
  out.net = hasLines ? t.net.toFixed(2) : null;
  out.vat_amount = hasLines ? t.vat.toFixed(2) : null;
  out.total = hasLines ? t.total.toFixed(2) : null;
  const issues = inv.issues.filter((i) => !["amount", "netmissing", "pdftotal", "rate", "vkn", "address"].includes(i.code));
  if (!hasLines) issues.push({ level: "error", code: "netmissing", text: "Satır tutarı eksik." });
  if (hasLines && inv.pdf_total != null && Math.abs(+inv.pdf_total - t.total) > 0.05)
    issues.push({ level: "warn", code: "pdftotal", text: `PDF'teki genel toplam (${money(inv.pdf_total)}) satırların toplamıyla (${money(t.total)}) tutmuyor.` });
  if (out.sap && out.sap.amount != null && hasLines) {
    const s = +out.sap.amount;
    const cands = [["matrah", t.net], ["KDV dahil", t.total], ...inv.lines.map((l) => [`%${l.vat_rate} satır matrahı`, parseTr(l.net)])];
    let best = null;
    cands.forEach(([basis, v]) => { const d = Math.abs(s - v); if (!best || d < best[0]) best = [d, basis]; });
    out.sap = { ...out.sap, basis: best[1], diff: best[0].toFixed(2) };
    if (best[0] > 0.05)
      issues.push({ level: "warn", code: "amount", text: `Tutar farkı var: SAP ${money(s)}, matrah ${money(t.net)} / KDV dahil ${money(t.total)}.` });
  }
  out.issues = issues;
  const levels = new Set(issues.map((i) => i.level));
  out.status = LEVEL_ORDER.find((l) => levels.has(l)) || (out.trusted ? "safe" : "ok");
  out.block_reason = blockingReason(out);
  if (out.block_reason) out.selected = false;
  return out;
}

function totalsByCurrency(list, key = "total") {
  const map = {};
  list.forEach((i) => {
    const v = +i[key];
    if (!isNaN(v)) map[i.currency] = (map[i.currency] || 0) + v;
  });
  return Object.entries(map);
}

/* ---------------- ortak parçalar ---------------- */
function Steps({ step }) {
  const items = [["upload", "Dosyaları yükle"], ["review", "SAP ile kontrol"], ["run", "ISIS'te oluştur"]];
  const idx = items.findIndex(([k]) => k === step);
  return (
    <ol className="steps" aria-label="Adımlar">
      {items.map(([key, label], i) => (
        <li key={key} className={i < idx ? "done" : i === idx ? "now" : ""} aria-current={i === idx ? "step" : undefined}>
          <span className="step-n">{i + 1}</span>{label}
        </li>
      ))}
    </ol>
  );
}

function Pill({ status }) {
  const s = STATUS[status] || STATUS.warn;
  return <span className={`pill ${s.tone}`}>{s.label}</span>;
}

/* "… firmasına … kesilecek" cümlesi */
function Slip({ firm, vkn, lines, currency, rate, rateDate, refNo, refDate, compact }) {
  const t = sums(lines || []);
  const anyVat = (lines || []).some((l) => Number(l.vat_rate) > 0);
  const allVat = (lines || []).every((l) => Number(l.vat_rate) > 0);
  const kind = allVat ? "KDV'li" : anyVat ? "KDV'li ve KDV'siz satırlı" : "KDV'siz";
  const fx = currency !== "TRY" ? parseRate(rate) : null;
  return (
    <div className={`slip${compact ? " compact" : ""}`}>
      <p className="slip-text">
        <strong>{firm || "Unvanı okunamayan firma"}</strong>
        {vkn ? <span className="muted"> (VKN {vkn})</span> : null} firmasına{" "}
        {(lines || []).map((l, i) => {
          const n = parseTr(l.net), r = Number(l.vat_rate);
          return (
            <React.Fragment key={i}>
              {i > 0 ? " + " : ""}
              <b className="num">{money(n)} {currency}</b>
              {r > 0 ? <> (%{r} KDV {money(r2((n * r) / 100))})</> : <> (KDV'siz, istisna 351)</>}
            </React.Fragment>
          );
        })}
        {" = "}<b className="num big">{money(t.total)} {currency}</b> tutarında <b>{kind}</b> iade faturası kesilecek.
      </p>
      <p className="slip-ref">
        İade edilen fatura: {refNo || "—"} · {refDate || "tarih yok"}
        {currency !== "TRY" && (fx
          ? <> · Kur {String(rate).replace(".", ",")} ({rateDate || refDate}) ≈ <span className="num">{money(r2(t.total * fx))} TRY</span></>
          : <> · <span className="warn-text">kur girilmedi</span></>)}
      </p>
    </div>
  );
}

/* ---------------- 1. adım: yükleme ---------------- */
function DropZone({ title, hint, accept, multiple, files, onFiles, icon }) {
  const [over, setOver] = useState(false);
  const input = useRef(null);
  const exts = accept.split(",").map((e) => e.trim().toLowerCase());
  const take = (list) => {
    const ok = Array.from(list).filter((f) => exts.some((e) => f.name.toLowerCase().endsWith(e)));
    if (ok.length) onFiles(multiple ? ok : [ok[0]]);
  };
  return (
    <div
      className={`drop${over ? " over" : ""}${files.length ? " filled" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files); }}
    >
      <div className="drop-icon" aria-hidden="true">{icon}</div>
      <h3>{title}</h3>
      <p className="muted">{hint}</p>
      <button className="btn ghost" onClick={() => input.current.click()}>
        {files.length ? "Değiştir" : "Dosya seç"}
      </button>
      <input ref={input} type="file" hidden accept={accept} multiple={multiple}
        onChange={(e) => { take(e.target.files); e.target.value = ""; }} />
      {files.length > 0 && (
        <ul className="file-list">
          {files.slice(0, 6).map((f) => <li key={f.name}>{f.name}</li>)}
          {files.length > 6 && <li className="muted">+{files.length - 6} dosya daha</li>}
        </ul>
      )}
    </div>
  );
}

function UploadStep({ onDone }) {
  const [pdfs, setPdfs] = useState([]);
  const [sap, setSap] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const addPdfs = (list) => {
    const byName = new Map(pdfs.map((f) => [f.name, f]));
    list.forEach((f) => byName.set(f.name, f));
    setPdfs([...byName.values()]);
  };

  async function run() {
    setBusy(true); setError("");
    const form = new FormData();
    pdfs.forEach((f) => form.append("pdfs", f));
    form.append("sap", sap[0]);
    try {
      onDone(await api("/api/analyze", { method: "POST", body: form }));
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel upload">
      <h2>İade edilecek faturaları ve SAP dökümünü ekle</h2>
      <p className="lead">Faturalardaki numaralar 21000400 dökümündeki referanslarla eşleştirilir.
        ISIS'e hiçbir şey gönderilmeden önce sonucu kontrol edersin.</p>
      <div className="drops">
        <DropZone title="Faturalar" hint="PDF, e-Fatura XML ya da bunları içeren ZIP. XML varsa veriler ondan kesin okunur."
          accept=".pdf,.xml,.zip" multiple files={pdfs} onFiles={addPdfs} icon="PDF · XML" />
        <DropZone title="SAP 21000400 dökümü" hint="Excel (.xlsx / .xls) ya da SAP metin çıktısı"
          accept=".xlsx,.xls,.xlsm,.txt,.csv" files={sap} onFiles={setSap} icon="SAP" />
      </div>
      {error && <p className="alert bad" role="alert">{error}</p>}
      <div className="actions">
        {pdfs.length > 0 && <button className="btn ghost" onClick={() => setPdfs([])}>PDF listesini temizle</button>}
        <button className="btn primary" disabled={!pdfs.length || !sap.length || busy} onClick={run}>
          {busy ? "Kontrol ediliyor…" : `${pdfs.length || ""} dosyayı SAP ile kontrol et`}
        </button>
      </div>
    </section>
  );
}

/* ---------------- 2. adım: kontrol ---------------- */
function MappingPanel({ sap, onApply, busy }) {
  const [map, setMap] = useState(sap.mapping);
  useEffect(() => setMap(sap.mapping), [sap.mapping]);
  return (
    <div className="mapping">
      <p className="muted">Sütunlar otomatik bulundu. Yanlışsa düzelt ve yeniden karşılaştır (yaptığın düzenlemeler sıfırlanır).</p>
      <div className="map-grid">
        {Object.entries(sap.fields).map(([key, label]) => (
          <label key={key} className="field">
            <span>{label}{(key === "reference" || key === "amount") && " *"}</span>
            <select value={map[key] || ""} onChange={(e) => setMap({ ...map, [key]: e.target.value || null })}>
              <option value="">— kullanma —</option>
              {sap.columns.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </label>
        ))}
      </div>
      <button className="btn" disabled={busy} onClick={() => onApply(map)}>{busy ? "Karşılaştırılıyor…" : "Yeniden karşılaştır"}</button>
    </div>
  );
}

function TextField({ label, value, onChange, wide, num, placeholder }) {
  return (
    <label className={`field${wide ? " wide" : ""}`}>
      <span>{label}</span>
      <input className={num ? "num" : ""} value={value ?? ""} placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

function MoneyInput({ value, onCommit, label }) {
  const [draft, setDraft] = useState(null);
  return (
    <input inputMode="decimal" className="num" aria-label={label}
      value={draft ?? (value != null && value !== "" ? money(value) : "")}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => { if (draft !== null) { const n = parseTr(draft); onCommit(n === null ? "" : n.toFixed(2)); setDraft(null); } }} />
  );
}

function LinesEditor({ inv, onChange }) {
  const set = (i, patch) => onChange({ lines: inv.lines.map((l, k) => (k === i ? { ...l, ...patch } : l)) });
  return (
    <div className="lines">
      <div className="lines-head"><span>Satır</span><span>Matrah ({inv.currency})</span><span>KDV oranı</span><span className="r">KDV</span><span></span></div>
      {inv.lines.map((l, i) => {
        const n = parseTr(l.net), r = Number(l.vat_rate);
        return (
          <div className="lines-row" key={i}>
            <span className="muted">{i + 1}. IADE FATURASI</span>
            <MoneyInput label={`Satır ${i + 1} matrah`} value={l.net} onCommit={(v) => set(i, { net: v })} />
            <select aria-label={`Satır ${i + 1} KDV`} value={r} onChange={(e) => set(i, { vat_rate: Number(e.target.value) })}>
              {[20, 18, 10, 8, 1, 0].map((x) => <option key={x} value={x}>{x === 0 ? "%0 (istisna 351)" : `%${x}`}</option>)}
            </select>
            <span className="r num">{n !== null ? money(r2((n * r) / 100)) : "—"}</span>
            <button className="btn ghost small" disabled={inv.lines.length < 2}
              onClick={() => onChange({ lines: inv.lines.filter((_, k) => k !== i) })}>Sil</button>
          </div>
        );
      })}
      <button className="btn ghost small" onClick={() => onChange({ lines: [...inv.lines, { net: "", vat_rate: 0 }] })}>Satır ekle</button>
    </div>
  );
}

function InvoiceDetail({ inv, onChange }) {
  const [saved, setSaved] = useState("");
  const f = (key) => (v) => onChange({ [key]: v });
  async function saveAddress() {
    try { await postJson("/api/address", inv); setSaved("Adres bu VKN için kaydedildi."); onChange({ address_saved: true }); }
    catch (e) { setSaved(e.message); }
  }
  return (
    <div className="detail">
      <div className="detail-main">
        <Slip firm={inv.firm_name} vkn={inv.vkn} lines={inv.lines} currency={inv.currency} rate={inv.exchange_rate}
          rateDate={inv.rate_date} refNo={inv.invoice_no} refDate={inv.invoice_date} />
        {inv.block_reason && <p className="alert bad">Otomatik oluşturulamaz: {inv.block_reason}</p>}
        {inv.issues.length > 0 && (
          <ul className="issues">{inv.issues.map((i, k) => <li key={k} className={i.level}>{i.text}</li>)}</ul>
        )}

        <h4 className="group">Fatura</h4>
        <div className="edit-grid">
          <TextField label="Firma unvanı" value={inv.firm_name} onChange={f("firm_name")} wide />
          <TextField label="VKN / TCKN" value={inv.vkn} onChange={f("vkn")} />
          <TextField label="Orijinal fatura no" value={inv.invoice_no} onChange={f("invoice_no")} />
          <TextField label="Orijinal fatura tarihi" value={inv.invoice_date} onChange={f("invoice_date")} />
          <label className="field"><span>Para birimi</span>
            <select value={inv.currency} onChange={(e) => onChange({ currency: e.target.value })}>
              {CURRENCIES.map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          {inv.currency !== "TRY" && <>
            <TextField label="Döviz kuru" value={inv.exchange_rate} onChange={f("exchange_rate")} num placeholder="49,5647" />
            <TextField label="Kur tarihi" value={inv.rate_date} onChange={f("rate_date")} placeholder={inv.invoice_date} />
          </>}
        </div>

        <h4 className="group">Satırlar</h4>
        <LinesEditor inv={inv} onChange={onChange} />

        <h4 className="group">Adres {inv.address_saved && <span className="tag inline">kayıtlı</span>}</h4>
        <div className="edit-grid">
          <TextField label="Cadde / sokak" value={inv.street} onChange={f("street")} wide />
          <TextField label="Bina no" value={inv.building} onChange={f("building")} />
          <TextField label="Posta kodu" value={inv.postal_code} onChange={f("postal_code")} />
          <TextField label="İlçe" value={inv.district} onChange={f("district")} />
          <TextField label="Şehir" value={inv.city} onChange={f("city")} placeholder="İZMİR" />
          <TextField label="Vergi dairesi" value={inv.tax_office} onChange={f("tax_office")} wide />
        </div>
        <div className="actions left">
          <button className="btn small" onClick={saveAddress}>Bu adresi VKN {inv.vkn || "—"} için kaydet</button>
          {saved && <span className="muted small-text">{saved}</span>}
        </div>
      </div>
      <aside className="detail-side">
        <h4>SAP kaydı</h4>
        {inv.sap ? (
          <dl>
            <dt>Eşleşme</dt><dd>{inv.sap.how}</dd>
            <dt>Referans</dt><dd>{inv.sap.reference || "—"}</dd>
            <dt>Belge no</dt><dd>{inv.sap.doc_no || "—"}</dd>
            <dt>Satıcı</dt><dd>{[inv.sap.vendor, inv.sap.vendor_name].filter(Boolean).join(" ") || "—"}</dd>
            <dt>Tutar</dt><dd className="num">{money(inv.sap.amount)} {inv.sap.currency}{inv.sap.lines > 1 ? ` (${inv.sap.lines} satır)` : ""}</dd>
            <dt>Karşılaştırma</dt><dd>{inv.sap.basis} ile, fark {money(inv.sap.diff)}</dd>
            <dt>Tarih</dt><dd>{inv.sap.date || "—"}</dd>
          </dl>
        ) : <p className="muted">Dökümde bu fatura numarası yok.</p>}
        <h4>{inv.source === "XML" ? "XML'den okunan" : "PDF'ten okunan"}</h4>
        <dl>
          <dt>KDV toplamı</dt><dd className="num">{money(inv.pdf_vat_amount)}</dd>
          <dt>Genel toplam</dt><dd className="num">{money(inv.pdf_total)}</dd>
          <dt>VKN kaynağı</dt><dd>{inv.vkn_source || "—"}</dd>
        </dl>
        <a className="btn ghost small" href={`/api/pdf/${inv.id}`} target="_blank" rel="noreferrer">Belgeyi aç</a>
      </aside>
    </div>
  );
}

function ReviewStep({ data, setData, onBack, onRun }) {
  const { invoices, sap } = data;
  const [filter, setFilter] = useState("all");
  const [open, setOpen] = useState(null);
  const [showMap, setShowMap] = useState(!!data.warning);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [showLearn, setShowLearn] = useState(false);

  const counts = useMemo(() => {
    const c = { all: invoices.length, safe: 0, ok: 0, warn: 0, missing: 0, error: 0 };
    invoices.forEach((i) => { c[i.status]++; });
    return c;
  }, [invoices]);
  const shown = invoices.filter((i) => filter === "all" || i.status === filter);
  const selected = invoices.filter((i) => i.selected);
  const selectable = shown.filter((i) => !i.block_reason);
  const allShownSelected = selectable.length > 0 && selectable.every((i) => i.selected);

  const update = (id, patch) => {
    const me = invoices.find((i) => i.id === id);
    let list = invoices.map((i) => (i.id === id ? recompute({ ...i, ...patch, edited: true }) : i));
    // aynı tarih + para birimindeki kuru boş faturalara da aynı kuru yaz
    if (patch.exchange_rate !== undefined && parseRate(patch.exchange_rate)) {
      list = list.map((i) => (i.id !== id && i.currency === me.currency && i.rate_date === me.rate_date && !parseRate(i.exchange_rate)
        ? recompute({ ...i, exchange_rate: patch.exchange_rate, issues: [...i.issues.filter((x) => x.code !== "kurcopy"),
            { level: "info", code: "kurcopy", text: `Kur, aynı tarihli ${me.invoice_no} faturasından kopyalandı.` }] })
        : i));
    }
    setData({ ...data, invoices: list });
  };
  const rateTimers = useRef({});
  useEffect(() => {  // girilen kurları hatırla (yazmayı bitirince)
    invoices.filter((i) => i.currency !== "TRY" && parseRate(i.exchange_rate)).forEach((i) => {
      const key = `${i.currency}|${i.rate_date}`;
      clearTimeout(rateTimers.current[key]);
      rateTimers.current[key] = setTimeout(() => postJson("/api/rate", i).catch(() => {}), 1200);
    });
  }, [invoices.map((i) => `${i.currency}|${i.rate_date}|${i.exchange_rate}`).join(",")]);
  const select = (ids, value) =>
    setData({ ...data, invoices: invoices.map((i) => (ids.includes(i.id) && !i.block_reason ? { ...i, selected: value } : i)) });

  async function rematch(mapping) {
    setBusy(true); setError("");
    try { setData(await postJson("/api/rematch", { mapping })); setShowMap(false); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }

  const filters = [["all", "Tümü"], ["safe", "Güvenli"], ["ok", "Eşleşti"], ["warn", "Kontrol et"], ["missing", "SAP'te yok"], ["error", "Eksik bilgi"]];

  return (
    <section className="review">
      <div className="review-head">
        <div>
          <h2>{invoices.length} fatura SAP ile karşılaştırıldı</h2>
          <p className="muted">{sap.file} · {sap.rows} satır okundu</p>
        </div>
        <div className="actions">
          <button className="btn ghost" onClick={() => setShowLearn(true)}>Öğrendiklerim</button>
          <button className="btn ghost" onClick={() => setShowMap(!showMap)} aria-expanded={showMap}>Sütun eşleştirmesi</button>
          <button className="btn ghost" onClick={onBack}>Dosyaları değiştir</button>
        </div>
      </div>

      {data.warning && <p className="alert warn">{data.warning}</p>}
      {error && <p className="alert bad">{error}</p>}
      {showMap && <MappingPanel sap={sap} onApply={rematch} busy={busy} />}

      <div className="filters" role="tablist">
        {filters.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={filter === key}
            className={`filter ${key}${filter === key ? " active" : ""}`} onClick={() => setFilter(key)}>
            {label}<span className="count">{counts[key]}</span>
          </button>
        ))}
      </div>

      <div className="table-wrap">
        <table className="grid">
          <thead>
            <tr>
              <th className="c-check">
                <input type="checkbox" aria-label="Görünenlerin hepsini seç" checked={allShownSelected}
                  onChange={(e) => select(selectable.map((i) => i.id), e.target.checked)} />
              </th>
              <th>Durum</th>
              <th>Firma</th>
              <th>İade edilen fatura</th>
              <th className="r">Matrah</th>
              <th className="r">KDV</th>
              <th className="r">Toplam</th>
              <th className="r">SAP tutarı</th>
              <th aria-label="Ayrıntı"></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((inv) => (
              <React.Fragment key={inv.id}>
                <tr className={`row ${open === inv.id ? "open" : ""} ${inv.selected ? "sel" : ""} ${inv.block_reason ? "blocked" : ""}`}
                  onClick={() => setOpen(open === inv.id ? null : inv.id)}>
                  <td className="c-check" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" disabled={!!inv.block_reason} checked={!!inv.selected}
                      title={inv.block_reason || "ISIS'te oluşturulacaklara ekle"}
                      aria-label={`${inv.invoice_no} seç`}
                      onChange={(e) => select([inv.id], e.target.checked)} />
                  </td>
                  <td><Pill status={inv.status} />{inv.edited && <span className="tag">düzenlendi</span>}</td>
                  <td>
                    <div className="firm">{inv.firm_name || <span className="muted">Unvan okunamadı</span>}</div>
                    <div className="sub">{inv.source === "XML" && <span className="src">XML</span>}VKN {inv.vkn || "yok"} · {inv.pdf_name}</div>
                  </td>
                  <td>
                    <div className="mono-ish">{inv.invoice_no}</div>
                    <div className="sub">{inv.invoice_date || "tarih yok"}</div>
                  </td>
                  <td className="r num">{money(inv.net)}</td>
                  <td className="r num">{inv.lines.map((l) => `%${l.vat_rate}`).join(" + ") || "—"}<div className="sub">{money(inv.vat_amount)}</div></td>
                  <td className="r num strong">{money(inv.total)} <span className="cur">{inv.currency}</span>
                    {inv.currency !== "TRY" && <div className="sub">kur {inv.exchange_rate ? String(inv.exchange_rate).replace(".", ",") : "yok"}</div>}</td>
                  <td className="r num">
                    {inv.sap ? <>
                      {money(inv.sap.amount)}
                      <div className={`sub ${+inv.sap.diff > 0.05 ? "diff" : ""}`}>
                        {+inv.sap.diff > 0.05 ? `fark ${money(inv.sap.diff)}` : `${inv.sap.basis} tutuyor`}
                      </div>
                    </> : <span className="muted">—</span>}
                  </td>
                  <td className="c-caret" aria-hidden="true">{open === inv.id ? "−" : "+"}</td>
                </tr>
                {open === inv.id && (
                  <tr className="detail-row"><td colSpan={9}><InvoiceDetail inv={inv} onChange={(p) => update(inv.id, p)} /></td></tr>
                )}
              </React.Fragment>
            ))}
            {!shown.length && <tr><td colSpan={9} className="empty">Bu filtrede fatura yok.</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="dock">
        <div>
          <strong>{selected.length} fatura seçili</strong>
          <span className="muted">
            {totalsByCurrency(selected).map(([c, v]) => ` · ${money(v)} ${c} (KDV dahil)`).join("") || " · Kesilecek faturaları soldaki kutulardan seç"}
          </span>
        </div>
        <div className="actions dock-actions">
          {counts.safe > 0 && (
            <button className="btn" onClick={() => select(invoices.filter((i) => i.status === "safe").map((i) => i.id), true)}>
              Güvenlileri seç ({counts.safe})
            </button>
          )}
          <button className="btn primary" disabled={!selected.length} onClick={() => setConfirm(true)}>
            Özeti gör ve ISIS'e geç
          </button>
        </div>
      </div>
      {showLearn && <LearningDialog onClose={() => setShowLearn(false)} />}

      {confirm && <ConfirmDialog invoices={selected} onClose={() => setConfirm(false)} onRun={onRun} />}
    </section>
  );
}

function LearningDialog({ onClose }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/api/learning").then(setData).catch((e) => setError(e.message)); }, []);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const forget = async (item, ask) => {
    if (ask && !window.confirm(ask)) return;
    try { setData(await postJson("/api/learning/forget", item)); } catch (e) { setError(e.message); }
  };
  const fieldName = { firm_name: "Unvan", currency: "Para birimi" };
  return (
    <div className="scrim" onClick={onClose}>
      <div className="dialog wide" role="dialog" aria-modal="true" aria-labelledby="learn-title" onClick={(e) => e.stopPropagation()}>
        <h2 id="learn-title">Öğrendiklerim</h2>
        {error && <p className="alert bad">{error}</p>}
        {!data ? <p className="muted">Yükleniyor…</p> : (
          <>
            <p className="muted">
              {data.decisions} karar kaydedildi. Bir firmadan {data.min_approvals} onaydan sonra benzer faturalar “Güvenli” sayılır;
              aynı düzeltmeyi {data.min_repeats} kez yapınca otomatik uygulanır.
            </p>
            {!data.firms.length && <p className="empty-note">Henüz öğrenilen bir şey yok. ISIS'e gönderdiğin her fatura buraya katkı yapar.</p>}
            <div className="firm-list">
              {data.firms.map((f) => (
                <section key={f.vkn} className="firm-card">
                  <header>
                    <div>
                      <h3>{f.firm_name || "Unvan yok"}</h3>
                      <p className="sub">VKN {f.vkn} · son karar {f.last || "—"}</p>
                    </div>
                    <span className={`pill ${f.trusted ? "safe" : "warn"}`}>{f.trusted ? "Tanınıyor" : `${f.approved}/${data.min_approvals} onay`}</span>
                  </header>
                  <dl>
                    <dt>Onay / atlama</dt><dd>{f.approved} / {f.skipped}</dd>
                    <dt>Satır yapısı</dt><dd>{Object.entries(f.patterns).map(([k, v]) => `${k} (${v})`).join(", ") || "—"}</dd>
                    <dt>Para birimi</dt><dd>{Object.entries(f.currencies).map(([k, v]) => `${k} (${v})`).join(", ") || "—"}</dd>
                    <dt>Matrah aralığı</dt><dd className="num">{f.net_min ? `${money(f.net_min)} – ${money(f.net_max)}` : "—"}</dd>
                  </dl>
                  {f.corrections.length > 0 && (
                    <ul className="rules">
                      {f.corrections.map((c, i) => (
                        <li key={i} className={c.active ? "on" : ""}>
                          <span>{fieldName[c.field] || c.field}: “{c.from}” → “{c.to}” <span className="sub">({c.count} kez{c.active ? ", uygulanıyor" : ""})</span></span>
                          <button className="btn ghost small" onClick={() => forget({ vkn: f.vkn, field: c.field, from: c.from, to: c.to })}>Unut</button>
                        </li>
                      ))}
                    </ul>
                  )}
                  <button className="btn ghost small danger"
                    onClick={() => forget({ vkn: f.vkn }, `${f.firm_name || f.vkn} için öğrenilen her şey silinsin mi?`)}>
                    Bu firmayı unut
                  </button>
                </section>
              ))}
            </div>
          </>
        )}
        <div className="actions"><button className="btn" onClick={onClose}>Kapat</button></div>
      </div>
    </div>
  );
}

function ConfirmDialog({ invoices, onClose, onRun }) {
  const [mode, setMode] = useState("auto");
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const risky = invoices.filter((i) => i.status !== "ok" && i.status !== "safe").length;
  const allSafe = invoices.every((i) => i.status === "safe");
  const dialog = useRef(null);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    dialog.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [busy]);

  async function start() {
    setBusy(true); setError("");
    try { await postJson("/api/run", { invoices, mode }); onRun(); }
    catch (e) { setError(e.message); setBusy(false); }
  }

  return (
    <div className="scrim" onClick={() => !busy && onClose()}>
      <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="dlg-title" tabIndex={-1}
        ref={dialog} onClick={(e) => e.stopPropagation()}>
        <h2 id="dlg-title">{invoices.length} iade faturası kesilecek</h2>
        <div className="slip-list">
          {invoices.map((i) => (
            <Slip key={i.id} compact firm={i.firm_name} vkn={i.vkn} lines={i.lines} currency={i.currency}
              rate={i.exchange_rate} rateDate={i.rate_date} refNo={i.invoice_no} refDate={i.invoice_date} />
          ))}
        </div>
        <p className="totals">
          Toplam: {totalsByCurrency(invoices, "net").map(([c, v]) => `${money(v)} ${c} matrah`).join(", ")}
          {" · "}{totalsByCurrency(invoices).map(([c, v]) => `${money(v)} ${c} KDV dahil`).join(", ")}
        </p>
        <p className="muted small-text">Adresler ISIS'e gönderilirken her VKN için kaydedilir.</p>
        {risky > 0 && <p className="alert warn">Seçimde {risky} fatura uyarılı ya da SAP'te bulunamamış. Devam etmeden önce emin ol.</p>}

        {allSafe && <p className="alert safe">Seçilenlerin hepsi “Güvenli”: daha önce onayladığın faturalara benziyorlar. Varsayılan olarak otomatik kaydet moduyla ardışık işlenirler.</p>}
        <fieldset className="modes">
          <legend>ISIS'te nasıl ilerlensin?</legend>
          <label className={mode === "confirm" ? "on" : ""}>
            <input type="radio" name="mode" checked={mode === "confirm"} onChange={() => setMode("confirm")} />
            <span><b>Her faturada beni bekle</b><br />
              <span className="muted">Form dolunca durur. Tarayıcıda bakıp buradan Kaydet ya da Atla dersin. İlk denemeler için bunu kullan.</span></span>
          </label>
          <label className={mode === "auto" ? "on" : ""}>
            <input type="radio" name="mode" checked={mode === "auto"} onChange={() => setMode("auto")} />
            <span><b>Hepsini otomatik kaydet</b><br />
              <span className="muted">Doldurur ve kaydeder, araya girmez. Hata çıkan fatura atlanır.</span></span>
          </label>
        </fieldset>

        <label className="check">
          <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
          Firma, tutar, para birimi ve KDV bilgilerini kontrol ettim.
        </label>
        {error && <p className="alert bad" role="alert">{error}</p>}
        <div className="actions">
          <button className="btn ghost" disabled={busy} onClick={onClose}>Geri dön</button>
          <button className="btn primary" disabled={!checked || busy} onClick={start}>
            {busy ? "Başlatılıyor…" : "ISIS'i aç ve başlat"}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ---------------- 3. adım: ISIS ---------------- */
const RESULT = {
  saved: ["Kaydedildi", "ok"], skipped: ["Atlandı", "warn"], error: ["Hata", "bad"], not_run: ["İşlenmedi", "warn"],
};

function RunStep({ onNew }) {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState(false);
  const logRef = useRef(null);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try { const s = await api("/api/status"); if (alive) setSt(s); } catch { /* sunucu kapanmış olabilir */ }
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight; }, [st?.log?.length]);

  async function decide(action) {
    setBusy(true);
    try { await postJson("/api/decision", { action }); } finally { setTimeout(() => setBusy(false), 600); }
  }

  if (!st) return <section className="panel"><p>Bağlanıyor…</p></section>;
  const results = Object.fromEntries((st.results || []).map((r) => [r.id, r]));
  const c = st.current;
  const finished = st.phase === "done";
  const savedCount = (st.results || []).filter((r) => r.status === "saved").length;

  return (
    <section className="run">
      <div className="run-main panel">
        <p className={`phase ${st.phase}`}>
          {finished ? `Bitti: ${savedCount} / ${st.total} fatura kaydedildi.` : st.message || "Hazırlanıyor…"}
        </p>
        {st.phase === "login" && (
          <ol className="howto">
            <li>Açılan Edge penceresine geç.</li>
            <li>Kullanıcı adı, şifre ve CAPTCHA ile giriş yap.</li>
            <li>Ana ekran gelince işlem kendiliğinden başlar.</li>
          </ol>
        )}
        {c && !finished && (
          <>
            <p className="muted">Fatura {st.index} / {st.total}</p>
            <Slip firm={c.firm_name} vkn={c.vkn} lines={c.lines} currency={c.currency} rate={c.exchange_rate}
              rateDate={c.rate_date} refNo={c.original_invoice_no} refDate={c.original_invoice_date} />
          </>
        )}
        {st.phase === "awaiting" && (
          <div className="actions left">
            <button className="btn primary" disabled={busy} onClick={() => decide("save")}>Kaydet</button>
            <button className="btn" disabled={busy} onClick={() => decide("skip")}>Bu faturayı atla</button>
          </div>
        )}
        <div className="actions left">
          {!finished && <button className="btn danger ghost" disabled={busy} onClick={() => decide("stop")}>Durdur</button>}
          {(st.results || []).length > 0 && <a className="btn ghost" href="/api/results.csv">Sonuç raporunu indir (Excel)</a>}
          {finished && st.browser_open && <button className="btn" onClick={() => decide("close")}>Tarayıcıyı kapat</button>}
          {finished && !st.browser_open && <button className="btn primary" onClick={onNew}>Yeni iade listesi</button>}
        </div>
        <details className="log" open>
          <summary>İşlem kaydı</summary>
          <div ref={logRef} className="log-box">
            {(st.log || []).map((l, i) => (
              <div key={i} className={`log-line ${l.level}`}><span className="t">{l.t}</span>{l.text}</div>
            ))}
          </div>
        </details>
      </div>

      <aside className="queue panel">
        <h3>Sıra</h3>
        <ol>
          {(st.queue || []).map((q, i) => {
            const r = results[q.id];
            const active = c && c.id === q.id && !finished;
            return (
              <li key={q.id} className={active ? "active" : ""}>
                <div>
                  <div className="mono-ish">{q.invoice_no}</div>
                  <div className="sub">{q.pdf_name}</div>
                  {r && r.status === "error" && <div className="sub diff">{r.message}</div>}
                </div>
                {r ? <span className={`pill ${RESULT[r.status][1]}`}>{RESULT[r.status][0]}</span>
                  : active ? <span className="pill live">Şimdi</span> : <span className="sub">Bekliyor</span>}
              </li>
            );
          })}
        </ol>
      </aside>
    </section>
  );
}

/* ---------------- uygulama ---------------- */
function App() {
  const [step, setStep] = useState("upload");
  const [data, setData] = useState(null);

  useEffect(() => {  // sayfa yenilenirse süren işleme geri dön
    api("/api/status").then((s) => { if (s.phase !== "idle" && s.phase !== "done") setStep("run"); }).catch(() => {});
  }, []);

  return (
    <div className="shell">
      <header className="top">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"></span>
          <div>
            <h1>İade faturası</h1>
            <p>PDF → SAP 21000400 → ISIS</p>
          </div>
        </div>
        <Steps step={step} />
      </header>
      <main>
        {step === "upload" && <UploadStep onDone={(d) => { setData(d); setStep("review"); }} />}
        {step === "review" && data && (
          <ReviewStep data={data} setData={setData} onBack={() => setStep("upload")} onRun={() => setStep("run")} />
        )}
        {step === "run" && <RunStep onNew={() => { setData(null); setStep("upload"); }} />}
      </main>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
