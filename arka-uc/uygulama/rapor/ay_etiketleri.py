"""
Ay raporunun etiketleri (T-90) — Türkçe (ana) ve İngilizce: sayfa ve sütun adları, günün ve ay sonunun durum adları, açıklamalar,
ay adları. Raporun bilgisi rapor/ay_veri.py'de, sayfaları rapor/ay_excel.py (Ay sonu, Günler, Açık hesaplar) ve rapor/ay_ozet.py'de.

- Ekranla aynı adlar burada ikinci kez yazılıyor (Excel sunucuda üretilir): günün durumu (arayuz/src/i18n/gun.*.ts `gun.durum`), onay
  kademesi (tr.ts / en.ts `kabuk.rol`), ay sonunun durumu (ay.*.ts `ay.aySonu.durum`), işlem listeleri (islem.*.ts `islem.bolum`) ve
  işlem satırının cümleleri (ay.*.ts `ay.aySonu.islem`, `ay.onay.islemAcik` / `islemKontrolEdilmedi`). Eşliklerini
  testler/test_ay_raporu_sozluk.py ölçer: biri değişip öteki eski kalırsa ekran ile Excel aynı durumu iki adla yazardı.
- İngilizce raporda Türkçe metin yok (T-88 deseni): veriden gelen yazı (şirket, banka, hesap adı, tatil adı, neden cümlesi — neden de
  raporun dilinde gelir) dışındaki her yazı (sayfa adı, başlık, durum, açıklama, ay adı, üst / alt bilgi, belge özelliği) raporun dilinde.
- Açıklamalar ay sonu gününün durumunu söyler; ekrandaki "yükleyin, yeniden çalıştırın" yönlendirmesi raporda yok (rapor sonradan
  okunur, kâğıtta düğme yok).
- Sayılı metinler "{sayi}" taşır: Türkçede sayıdan sonra çoğul eki gelmez; İngilizcede "(open: {sayi})" biçimi, yanlış çoğul çıkmaz.
- "Açık hesap" T-91'in tek adıdır (EN open account); açık kalmanın birimi "karşılaştırma günü" (T-105: hafta sonuna düşen ay sonu da sayılır).
"""

from __future__ import annotations

AY_ADLARI = {
    "tr": ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"),
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"),
}

# Günün durumu: kod mutabakat/ay_api.gun_durumu_kodu (ekranın gun/durum.ts durumBul'u ile aynı kural); ad ekranın gun.durum'u
GUN_DURUMU = {
    "tr": {"baslamadi": "Başlamadı", "tbase_bekleniyor": "T-Base raporu bekleniyor", "hazir": "Karşılaştırmaya hazır",
           "teyit_bekleniyor": "Teyit bekleniyor",
           "onay_bekliyor": "Onay bekliyor · {kademe}", "kapandi": "Kapandı"},
    "en": {"baslamadi": "Not started", "tbase_bekleniyor": "Waiting for the T-Base report", "hazir": "Ready to compare",
           "teyit_bekleniyor": "Awaiting confirmation",
           "onay_bekliyor": "Awaiting approval · {kademe}", "kapandi": "Closed"},
}
# "Onay bekliyor · Kontrol eden": sıradaki kademe ekranın kabuk.rol adıyla (yönetici onay kademesi değildir, burada yok)
ROL = {
    "tr": {"hazirlayan": "Hazırlayan", "kontrol": "Kontrol eden", "onaylayan": "Onaylayan"},
    "en": {"hazirlayan": "Preparer", "kontrol": "Reviewer", "onaylayan": "Approver"},
}
# Ay sonu kartının durumu: kod mutabakat/ay_sonu.ay_sonu_durumu; ad ekranın ay.aySonu.durum'u ({sayi}: açık hesap sayısı)
AY_SONU_DURUMU = {
    "tr": {"karsilastirilmadi": "Karşılaştırılmadı", "acik": "Açık hesap: {sayi}", "denk_kapanmadi": "Açık hesap yok, kapanmadı",
           "tamam": "Tamam"},
    "en": {"karsilastirilmadi": "Not compared", "acik": "Open accounts: {sayi}", "denk_kapanmadi": "No open accounts, not closed",
           "tamam": "Done"},
}
# İşlem mutabakatının listeleri (T-107; ekranın islem.bolum'u) ve kartın işlem satırı (ay.aySonu.islem + ay.onay.islem*)
ISLEM_LISTESI = {
    "tr": {"vadeli": "Vadeli mevduat", "kredi": "Kredi", "doviz": "Döviz"},
    "en": {"vadeli": "Time deposits", "kredi": "Loans", "doviz": "FX"},
}
ISLEM_SATIRI = {
    "tr": {"denk": "Denk: vadeli mevduat OK, kredi ve döviz kontrol edildi.",
           "acik": "Denk değil: {ayrinti}. Ay sonu günü işlem mutabakatı denk olmadan kapanmaz.",
           "kapaliAcik": "Ay sonu günü kapanmış, ama işlem mutabakatı denk değil: {ayrinti}.",
           "islemAcik": "vadeli mevduatta {sayi} açık kalem", "islemKontrolEdilmedi": "kontrol edilmedi: {liste}"},
    "en": {"denk": "Balanced: time deposits OK, loans and FX checked.",
           "acik": "Not balanced: {ayrinti}. The month-end day does not close until the transaction reconciliation is balanced.",
           "kapaliAcik": "The month-end day is closed, but the transaction reconciliation is not balanced: {ayrinti}.",
           "islemAcik": "time deposits: {sayi} open item(s)", "islemKontrolEdilmedi": "not checked: {liste}"},
}

AY_RAPORU: dict[str, dict[str, str]] = {
    "tr": {
        "baslik": "Aylık Mutabakat Raporu", "ozet": "Özet", "ay_sonu_sayfasi": "Ay sonu", "gunler": "Günler", "acik_hesaplar": "Açık hesaplar",
        # Özet: bölümler ve etiketler (her etiket A sütununda bir kez)
        "bilgiler": "Ay bilgileri", "sirket": "Şirket", "ay": "Ay",
        "gunler_bolumu": "Ayın günleri", "mutabakat_gunu": "Mutabakat günü", "kapanan": "Kapandı", "suren": "Sürüyor", "baslamadi": "Başlamadı",
        "ay_sonu_bolumu": "Ay sonu", "ay_sonu_gunu": "Ay sonu günü", "durum": "Durum", "aciklama": "Açıklama",
        "hesap_sayisi": "Hesap sayısı", "denk": "OK hesap", "istisna": "Ay sonu istisnası", "acik": "Açık hesap",
        "kapatan": "Kapatan", "kapanis": "Kapanış zamanı", "islem": "İşlem mutabakatı", "yok": "—",
        "aciklama_karsilastirilmadi": "Ay sonu gününün geçerli bir karşılaştırması yok (henüz yapılmadı, geri gönderildi ya da dosyaları "
                                      "değişti): hesapların denk olup olmadığı bilinmiyor.",
        "aciklama_acik": "Açık hesap varken ay sonu günü kapanmaz; açık hesaplar 'Açık hesaplar' sayfasında.",
        "aciklama_denk_kapanmadi": "Açık hesap yok (hesaplar OK ya da ay sonu istisnası); gün kapanmak için onay bekliyor.",
        "aciklama_tamam": "Ay sonu günü kapandı; açık hesap yok.",
        "aciklama_kapali_acik": "Ay sonu günü kapanmış, ama {sayi} hesap açık.",
        "not": "Parity ile üretildi. Sayılar ekrandaki aylık mutabakatla aynı kaynaktan; günün ayrıntısı o günün mutabakat raporunda.",
        # Ay sonu sayfası
        "hesap": "Hesap", "iban": "IBAN", "banka": "Banka", "para_birimi": "Para birimi", "sap": "SAP kapanış", "tbase": "T-Base kapanış",
        "banka_kapanis": "Banka kapanış", "sonuc": "Sonuç", "ay_sonu_sutunu": "Ay sonu", "neden": "Neden",
        "hesap_ok": "OK", "hesap_acik": "Açık", "hesap_istisna": "Ay sonu istisnası",
        "karsilastirilmadi_satiri": "Ay sonu gününün geçerli bir karşılaştırması yok; hesapların kapanışları bilinmiyor.",
        # Günler sayfası
        "tarih": "Tarih", "ok": "OK", "incelenecek": "İncelenecek", "not_sutunu": "Not",
        "takvim_ay_sonu": "Ay sonu", "hafta_sonu": "Hafta sonu", "tatil": "Resmî tatil", "tatil_adli": "Resmî tatil: {ad}",
        # Açık hesaplar sayfası
        "sure": "Açık süresi (karşılaştırma günü)", "son_ok": "Son OK günü", "son_ok_yok": "Kayıtlarda OK günü yok",
        "acik_yok": "Ay sonu gününde açık hesap yok.",
        "acik_bilinmiyor": "Ay sonu günü karşılaştırılmadı; açık hesaplar bilinmiyor.",
    },
    "en": {
        "baslik": "Monthly Reconciliation Report", "ozet": "Summary", "ay_sonu_sayfasi": "Month end", "gunler": "Days",
        "acik_hesaplar": "Open accounts",
        "bilgiler": "Month details", "sirket": "Company", "ay": "Month",
        "gunler_bolumu": "Days of the month", "mutabakat_gunu": "Reconciliation days", "kapanan": "Closed", "suren": "In progress",
        "baslamadi": "Not started",
        "ay_sonu_bolumu": "Month-end", "ay_sonu_gunu": "Month-end day", "durum": "Status", "aciklama": "Explanation",
        "hesap_sayisi": "Accounts", "denk": "OK accounts", "istisna": "Month-end exceptions", "acik": "Open accounts",
        "kapatan": "Closed by", "kapanis": "Closed at", "islem": "Transaction reconciliation", "yok": "—",
        "aciklama_karsilastirilmadi": "The month-end day has no valid comparison (not run yet, sent back, or its files changed): whether "
                                      "the accounts reconcile is unknown.",
        "aciklama_acik": "The month-end day does not close while an account is open; the open accounts are on the 'Open accounts' sheet.",
        "aciklama_denk_kapanmadi": "No open accounts (every account is OK or a month-end exception); the day is waiting for approval to close.",
        "aciklama_tamam": "The month-end day is closed; no open accounts.",
        "aciklama_kapali_acik": "The month-end day is closed, yet some accounts are open (open: {sayi}).",
        "not": "Generated by Parity. Same source as the monthly reconciliation on screen; each day's detail is in that day's "
               "reconciliation report.",
        "hesap": "Account", "iban": "IBAN", "banka": "Bank", "para_birimi": "Currency", "sap": "SAP closing", "tbase": "T-Base closing",
        "banka_kapanis": "Bank closing", "sonuc": "Result", "ay_sonu_sutunu": "Month-end", "neden": "Reason",
        "hesap_ok": "OK", "hesap_acik": "Open", "hesap_istisna": "Month-end exception",
        "karsilastirilmadi_satiri": "The month-end day has no valid comparison; the accounts' closings are unknown.",
        "tarih": "Date", "ok": "OK", "incelenecek": "To review", "not_sutunu": "Note",
        "takvim_ay_sonu": "Month-end", "hafta_sonu": "Weekend", "tatil": "Public holiday", "tatil_adli": "Public holiday: {ad}",
        "sure": "Open for (comparison days)", "son_ok": "Last OK day", "son_ok_yok": "No OK day on record",
        "acik_yok": "No open accounts on the month-end day.",
        "acik_bilinmiyor": "The month-end day was not compared; the open accounts are unknown.",
    },
}
