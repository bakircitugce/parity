"""
Eksik ekstre e-postası taslaklarının metinleri (T-134) — iki dilde (tr / en); varsayılan Türkçe.

Kalıp Tuğçe'nin her gün yazdığı e-postalardan alındı (yapısı; değerleri değil — 03.10.2026 incelemesi, 12 iş günü):
- Bankaya giden: konu "<Banka> | <gün> Tarihli Hesap Ekstre Talebi Hakkında (<şirket>)"; gövde selam, tek cümlelik rica, hesap tablosu
  (Bank · Branch · Currency · Account No), kapanış.
- Kurum içi: konu "<gün> <şirket kodu> Banka Mutabakatı | Eksik Ekstreler Hakkında"; gövde selam, durum ve rica cümleleri, bütün
  bankaların eksikleri tek tabloda (# · Bank · Branch · Currency · Account No · SAP Account No), kapanış.
Tablo başlıkları T-Base dökümünün sütun adlarıdır (Tuğçe tabloyu T-Base'den kopyalıyor); iki dilde de aynı kalır (rapor/gunluk_islemler.py
GUNLUK_BASLIKLAR gibi).
Bilerek yazılmayan: Tuğçe'nin banka e-postasındaki "ekstreler günlük olarak ortak posta kutumuza da gönderilsin" cümlesi — o posta
kutusunun adresi Parity'de yok, uydurulmaz. Kurum içi cümlede posta kutusunun adı yerine "ortak e-posta adresimiz" yazılır.
aciklama.py'nin deseni: cümle burada, istenen dilde kurulur; tarih yazımı oradan (25.09.2026 / 2026-09-25 — tek kaynak). Bilinmeyen kod
ya da eksik değer açık hatadır (KeyError): yarım cümle kurulmaz.
"""

from __future__ import annotations

from .aciklama import _tarih, dil_sec

TALEP_BASLIKLARI = ("Bank", "Branch", "Currency", "Account No")
OZET_BASLIKLARI = ("#", "Bank", "Branch", "Currency", "Account No", "SAP Account No")

SABLONLAR: dict[str, dict[str, str]] = {
    "tr": {
        "talep_konu": "{banka} | {tarih} Tarihli Hesap Ekstre Talebi Hakkında ({sirket})",
        "selam": "Merhabalar,",
        "talep_tek": "Aşağıdaki hesaba ilişkin {sirket} adına {tarih} tarihli banka ekstresinin temini konusunda desteğinizi rica ederim.",
        "talep_cok": "Aşağıdaki hesaplara ilişkin {sirket} adına {tarih} tarihli banka ekstrelerinin temini konusunda desteğinizi rica ederim.",
        "ozet_konu": "{tarih} {sirket_kodu} Banka Mutabakatı | Eksik Ekstreler Hakkında",
        "ozet_durum": "Aşağıdaki bankalara ait {tarih} tarihli ekstreler ortak e-posta adresimize ulaşmamıştır.",
        "ozet_rica": ("Güncel politika gereği direct debit (OGS hesabı) ve payroll hesapları hariç tüm hesapların günlük mutabakatının "
                      "yapılması gerektiği için ekstrelerin temini konusunda yardımlarınızı rica ederim."),
        "kapanis": "Teşekkürler,",
        # indirilen dosyanın adı (".eml" eklenir)
        "dosya_talep": "{tarih} {banka} ekstre talebi",
        "dosya_ozet": "{tarih} {sirket_kodu} eksik ekstreler",
    },
    "en": {
        "talep_konu": "{banka} | Account Statement Request for {tarih} ({sirket})",
        "selam": "Hello,",
        "talep_tek": "Could you please provide the bank statement dated {tarih} for the account below, held by {sirket}?",
        "talep_cok": "Could you please provide the bank statements dated {tarih} for the accounts below, held by {sirket}?",
        "ozet_konu": "{tarih} {sirket_kodu} Bank Reconciliation | Missing Statements",
        "ozet_durum": "The statements dated {tarih} for the banks below have not reached our shared e-mail address.",
        "ozet_rica": ("Under the current policy, all accounts except direct debit (OGS account) and payroll accounts must be reconciled "
                      "daily; I would appreciate your help in obtaining these statements."),
        "kapanis": "Thank you,",
        "dosya_talep": "{tarih} {banka} statement request",
        "dosya_ozet": "{tarih} {sirket_kodu} missing statements",
    },
}


def yaz(kod: str, dil: str = "tr", **degerler: object) -> str:
    """Kodun metni istenen dilde (desteklenmeyen dil Türkçe); `tarih` (date ya da ISO metin) dile göre yazılır."""
    dil = dil_sec(dil)
    return SABLONLAR[dil][kod].format(**{ad: _tarih(deger, dil) if ad == "tarih" else deger for ad, deger in degerler.items()})
