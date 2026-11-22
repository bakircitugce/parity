"""
Rapor etiketleri — Türkçe (ana) ve İngilizce. Sonuçların nedeni raporun dilinde gelir (aciklama.py, T-19); T-18'de İngilizce
raporda Türkçe yazılıyordu. Uyarıların ayrıntısı da raporun dilinde (aciklama_uyari.py, T-96): cümle parçası taşıyan uyarı kalıp +
değer olarak kaydedilir, İngilizce rapor cümleyi değerlerden kurar; dilden bağımsız ayrıntı (dosya adı, IBAN) olduğu gibi yazılır.
T-57: uyarı türü, dosya türü ve tarih bazı raporda da ekrandaki adlarıyla (gun.tr/en.ts `uyari`, `dosyaTuru`; yonetim.tr/en.ts
tarih bazı) — önceden ham kod ("secimle_disarida", "tbase_raporu", "islem") İngilizce raporda da görünüyordu. Ekranla aynı kaldıkları
testler/test_sozluk_esligi.py'de ölçülür (SONUC, EKIP, TEYIT_KAYNAGI, UYARI, DOSYA_TURU, PAYROLL).
"""

from __future__ import annotations

from ..aciklama import dil_sec  # noqa: F401  (dil seçimi tek yerde: aciklama.py)

SONUC = {
    "tr": {"ok": "OK", "fark": "FARK", "okunamadi": "OKUNAMADI", "dogrulanamadi": "DOĞRULANAMADI", "ekstre_yok": "EKSTRE YOK",
           "raporda_yok": "RAPORDA YOK", "bakiye_bos": "BAKİYE BOŞ", "yanlis_gun": "YANLIŞ GÜN", "mukerrer_belge": "MÜKERRER BELGE",
           "para_birimi_farkli": "PARA BİRİMİ FARKLI"},
    "en": {"ok": "OK", "fark": "DIFFERENCE", "okunamadi": "UNREADABLE", "dogrulanamadi": "NOT VERIFIED", "ekstre_yok": "NO STATEMENT",
           "raporda_yok": "NOT IN REPORT", "bakiye_bos": "EMPTY BALANCE", "yanlis_gun": "WRONG DATE", "mukerrer_belge": "DUPLICATE DOCUMENT",
           "para_birimi_farkli": "CURRENCY MISMATCH"},
}
# T-147: payroll hesabının (ekstre_yok + listede ay sonu istisnası) rozeti. Sonuç kodu DEĞİL — motorun kodu ekstre_yok kalır; SONUC
# ekranın sonuç adlarıyla birebir ölçülür (sonucKodu), payroll oraya girerse eşlik bozulur (🔴 T-147b'de girmişti, tam koşu yakaladı).
# Ekrandaki karşılığı gun.tr/en.ts → gun.toplama.beklenmezRozet (test_sozluk_esligi ölçer).
PAYROLL = {"tr": "PAYROLL", "en": "PAYROLL"}
TUTMAYAN = {
    "tr": {"": "", "banka": "Banka", "tbase": "T-Base", "sap": "SAP", "hepsi": "Üçü de farklı"},
    "en": {"": "", "banka": "Bank", "tbase": "T-Base", "sap": "SAP", "hepsi": "All three differ"},
}
KADEME = {
    "tr": {"hazirlayan": "Hazırlayan", "kontrol": "Kontrol eden", "onaylayan": "Onaylayan"},
    "en": {"hazirlayan": "Prepared by", "kontrol": "Reviewed by", "onaylayan": "Approved by"},
}
EKIP = {"tr": {"hazine": "Hazine", "muhasebe": "Muhasebe"}, "en": {"hazine": "Treasury", "muhasebe": "Accounting"}}
# T-120: hazine ve muhasebe teyidinin nereden alındığı (mutabakat/teyit.py KAYNAKLAR); ekranın teyitKaynagi sözlüğüyle aynı (test_sozluk_esligi)
TEYIT_KAYNAGI = {"tr": {"teams": "Teams", "eposta": "E-posta"}, "en": {"teams": "Teams", "eposta": "Email"}}
TARIH_BAZI = {"tr": {"islem": "İşlem tarihi", "valor": "Valör tarihi"}, "en": {"islem": "Transaction date", "valor": "Value date"}}
UYARI = {  # bilinmeyen tür raporda kodunun kendisiyle görünür (kanıt belgesinde sessizce "Uyarı"ya dönmesin)
    # T-42: birden_cok_islem_listesi — güne birden çok vadeli listesi (mutabakat/islem_adimi.py); ekranın adıyla aynı
    "tr": {"listede_olmayan_hesap": "Listede olmayan hesap", "okunamayan_dosya": "Okunamayan dosya",
           "rapor_satiri_okunamadi": "Raporun okunamayan satırı", "rapor_baska_gun": "Başka güne ait rapor",
           "secimle_disarida": "Seçimle dışarıda kalan belge", "en_son_ekstre_disarida": "En son gönderilen esas alındı; dışarıda kalan belge", "talimat_okunamadi": "Okunamayan talimat", "talimat_satirsiz": "T-Base'de karşılığı olmayan talimat", "talimat_tutmuyor": "Talimatla tutmayan mevduat", "talimat_birden_cok": "Birden çok talimatı olan mevduat", "talimat_unvan": "Talimatta şirketin unvanı geçmiyor", "talimat_paylasilan": "Aynı talimat birden çok satıra bağlandı", "baska_sirketin_hesabi": "Başka şirketin hesabı (dışarıda)",
           "hesap_eslesmedi": "Hesaba bağlanamayan ekstre", "birden_cok_islem_listesi": "Birden çok vadeli listesi (karşılaştırılmadı)",
           "hesap_okunamadi": "Belgede okunamayan hesap (öteki hesaplar okundu)"},  # T-122
    "en": {"listede_olmayan_hesap": "Account not in the list", "okunamayan_dosya": "Unreadable file",
           "rapor_satiri_okunamadi": "Unreadable report row", "rapor_baska_gun": "Report for another day",
           "secimle_disarida": "Statement left out by choice", "en_son_ekstre_disarida": "Latest statement used; statement left out", "talimat_okunamadi": "Instruction could not be read", "talimat_satirsiz": "Instruction with no T-Base row", "talimat_tutmuyor": "Deposit differing from its instruction", "talimat_birden_cok": "Deposit with more than one instruction", "talimat_unvan": "Instruction does not carry the company name", "talimat_paylasilan": "Same instruction linked to several rows", "baska_sirketin_hesabi": "Another company's account (left out)",
           "hesap_eslesmedi": "Statement not matched to an account",
           "birden_cok_islem_listesi": "More than one investment list (not compared)",
           "hesap_okunamadi": "Unreadable account in file (other accounts read)"},
}
DOSYA_TURU = {  # T-98: Investment dökümü güne yüklenir; T-42: adı ne olduğunu söyler (T-Base'in vadeli listesi; tür kodu "investment" kalır)
    "tr": {"tbase_raporu": "T-Base raporu", "ekstre": "Ekstre", "eposta": "E-posta", "investment": "T-Base vadeli listesi",
           "doviz_listesi": "T-Base döviz listesi", "talimat": "Hazine talimatı", "bilinmiyor": "Tanınmadı"},  # T-42c, T-197
    "en": {"tbase_raporu": "T-Base report", "ekstre": "Statement", "eposta": "E-mail", "investment": "T-Base investment list",
           "doviz_listesi": "T-Base FX list", "talimat": "Treasury instruction", "bilinmiyor": "Not recognised"},
}
# T-187: Dosyalar sayfasının "Standart Excel'de" sütunu — dosya standart Excel'e nasıl girdi (rapor/veri._gomme_secimi'nin kodu). Kararın
# kendisi sessiz kalmasın diye: "eposta_yerine" = e-postada bu çalıştırmada kullanılmayan ek vardı, e-posta değil yalnız bu ek gömüldü.
GOMME = {
    "tr": {"kendisi": "Gömüldü", "epostasiyla": "E-postasıyla gömüldü",
           "eposta_yerine": "E-posta yerine bu ek gömüldü: e-postanın öteki ekleri bu çalıştırmada kullanılmadı", "gomulmedi": "Gömülmedi",
           "talimat_resmi": "Investment sayfasında sayfa resmi olarak (vadeliye bağlanan talimat)",  # T-217
           "talimat_resmi_doviz": "FX sayfasında sayfa resmi olarak (döviz işlemine bağlanan talimat)"},
    "en": {"kendisi": "Embedded", "epostasiyla": "Embedded with its e-mail",
           "eposta_yerine": "Attachment embedded instead of its e-mail: the e-mail's other attachments were not used in this run",
           "gomulmedi": "Not embedded", "talimat_resmi": "As a page image on the Investment sheet (instruction matched to a time deposit)",
           "talimat_resmi_doviz": "As a page image on the FX sheet (instruction matched to an FX transaction)"},
}

METIN = {
    "tr": {
        "baslik": "Günlük Banka Mutabakatı", "ozet": "Özet", "sonuclar": "Sonuçlar", "dosyalar": "Dosyalar", "tarih": "Tarih",
        "sirket": "Şirket", "durum": "Durum", "kapandi": "Kapandı (son onay verildi)", "bekliyor": "Onay bekliyor — sıradaki: {kademe}",
        "teyit_bekleniyor": "Hazine ve muhasebe teyidi bekleniyor",
        "calisma": "Çalıştırma", "rapor": "T-Base raporu", "tolerans": "Tolerans", "tarih_bazi": "Tarih bazı", "kesim": "Kesim saati",
        "sayilar": "Sonuç sayıları", "sonuc": "Sonuç", "adet": "Hesap sayısı", "toplam": "Toplam", "onaylar": "Onaylar",
        "kademe": "Kademe", "kisi": "Kişi", "zaman": "Zaman", "aciklama": "Açıklama",
        # T-120: eski "OK'ler" bölümü (Ekip · Kaydeden · Zaman · Bildiren) → teyit · kim · zaman · nereden (kişi B, saat C: Onaylar'la aynı)
        "teyit_bolumu": "Hazine ve muhasebe teyidi", "teyit": "Teyit", "nereden": "Nereden", "iki_ekip": "Hazine ve muhasebe",
        "kaydeden": "Kaydeden", "uyarilar": "Uyarılar", "tur": "Tür", "ayrinti": "Ayrıntı",
        "not": "Parity ile üretildi. Kaynak dosyaların özetleri Dosyalar sayfasında; bütün kanıtlar kanıt paketinde.",
        "hesap": "Hesap", "iban": "IBAN", "para_birimi": "Para birimi", "sap": "SAP kapanış", "tbase": "T-Base kapanış",
        "banka": "Banka kapanış", "f_bs": "Banka − SAP", "f_bt": "Banka − T-Base", "f_ts": "T-Base − SAP", "tutmayan": "Tutmayan",
        "neden": "Neden", "rapor_satiri": "Rapor satırı", "ekstre": "Ekstre dosyası", "hucre": "Kapanış hücresi",
        "ad": "Dosya", "bicim": "Biçim", "boyut": "Boyut (bayt)", "ozet_sha": "SHA-256 özeti", "eklendi": "Güne eklendi",
        "yukleyen": "Yükleyen", "gorunen_ad": "Görünen ad", "standart_excel": "Standart Excel'de", "yok": "—",
        "istekle": "Mail ile talep ediliyor", "toplam_pb": "Toplam {pb}",
        "bilgiler": "Gün bilgileri", "calisma_zamani": "Çalıştırma zamanı",
        # yazdırma üst/alt bilgisi (&P sayfa no, &N sayfa sayısı: Excel'in kendi kodları)
        "sayfa_no": "Sayfa &P / &N", "alt_bilgi": "Parity · Yalnız iç kullanım",
        # Daily Transactions: kaynak sütununun başlığı (Tuğçe'nin şablonundaki Türkçe ad) ve toplamların altındaki not (T-57 denetimi:
        # banka toplamı yalnız ekstresi okunan hesapları topluyor; yanında bütün hesapların TBASE toplamı "fark var" diye okunuyordu)
        "kaynak_basligi": "Banka (kaynak)",
        "banka_notu": "Not: Bank Amount toplamı yalnız banka kapanışı okunan hesapları içerir; TBASE ve SAP toplamı bütün hesapları.",
        "kapsam_notu": "Banka kapanışı okunan hesap: {kapsam}.", "kapsam": "{pb} {okunan} / {toplam}",
    },
    "en": {
        "baslik": "Daily Bank Reconciliation", "ozet": "Summary", "sonuclar": "Results", "dosyalar": "Files", "tarih": "Date",
        "sirket": "Company", "durum": "Status", "kapandi": "Closed (final approval given)", "bekliyor": "Awaiting approval — next: {kademe}",
        "teyit_bekleniyor": "Awaiting treasury and accounting confirmation",
        "calisma": "Run", "rapor": "T-Base report", "tolerans": "Tolerance", "tarih_bazi": "Date basis", "kesim": "Cut-off time",
        "sayilar": "Result counts", "sonuc": "Result", "adet": "Accounts", "toplam": "Total", "onaylar": "Approvals",
        "kademe": "Level", "kisi": "Person", "zaman": "Time", "aciklama": "Note",
        "teyit_bolumu": "Treasury and accounting confirmation", "teyit": "Confirmation", "nereden": "Received via",
        "iki_ekip": "Treasury and accounting",
        "kaydeden": "Recorded by", "uyarilar": "Warnings", "tur": "Type", "ayrinti": "Detail",
        "not": "Generated by Parity. Source file hashes are on the Files sheet; all evidence is in the evidence pack.",
        "hesap": "Account", "iban": "IBAN", "para_birimi": "Currency", "sap": "SAP closing", "tbase": "T-Base closing",
        "banka": "Bank closing", "f_bs": "Bank − SAP", "f_bt": "Bank − T-Base", "f_ts": "T-Base − SAP", "tutmayan": "Differing side",
        "neden": "Reason", "rapor_satiri": "Report row", "ekstre": "Statement file", "hucre": "Closing cell",
        "ad": "File", "bicim": "Format", "boyut": "Size (bytes)", "ozet_sha": "SHA-256 hash", "eklendi": "Added to day",
        "yukleyen": "Uploaded by", "gorunen_ad": "Display name", "standart_excel": "In standard Excel", "yok": "—",
        "istekle": "Requested by e-mail", "toplam_pb": "Total {pb}",
        "bilgiler": "Day details", "calisma_zamani": "Run time",
        "sayfa_no": "Page &P of &N", "alt_bilgi": "Parity · Internal use only",
        "kaynak_basligi": "Bank (source)",
        "banka_notu": "Note: Bank Amount totals include only accounts whose bank closing was read; TBASE and SAP totals include all accounts.",
        "kapsam_notu": "Accounts with bank closing read: {kapsam}.", "kapsam": "{pb} {okunan} / {toplam}",
    },
}

# Pano dönem raporu (T-69) — rapor/pano_excel.py. Kova adları ekrandaki sözlükle aynı (pano.tr.ts / pano.en.ts).
# Ekranla tek ad (T-91; Perşembe provası 04.10'da raporda kalmıştı): OK olmayan hesap "açık hesap" ("kalem" bu üründe satır
# demektir: vadeli satırı, eşleşmeyen hareket), açık kalmanın birimi "karşılaştırma günü" (iş günü değil; T-105).
PANO: dict[str, dict[str, object]] = {
    "tr": {
        "baslik": "Dönem Mutabakat Raporu", "ozet": "Özet", "gunler": "Günler", "bankalar": "Bankalar", "hesaplar": "Hesaplar",
        "dagilimlar": "Dağılımlar", "sirket": "Şirket", "donem": "Dönem", "hazirlandi": "Hazırlanma tarihi",
        "donem_ozeti": "Dönem özeti", "gun_sayisi": "Karşılaştırılan gün", "kapanan_gun": "Kapanan gün (son onay)",
        "hesap_gun": "Hesap-gün", "ok_hesap_gun": "OK hesap-gün", "oran": "Mutabakat oranı", "son_gun": "Son karşılaştırma günü",
        "son_gun_incelenecek": "Son günde incelenecek", "acik_kalem": "Açık hesap (son gün)", "en_uzun_acik": "En uzun açık (karşılaştırma günü)",
        "sonuc_sayilari": "Sonuç sayıları (hesap-gün)", "sonuc": "Sonuç", "adet": "Adet", "toplam": "Toplam",
        "para_birimleri": "Para birimlerine göre", "para_birimi": "Para birimi", "hesap": "Hesap", "hesap_sayisi": "Hesap sayısı",
        "ok": "OK", "incelenecek": "İncelenecek", "mutabik_bakiye": "Mutabık bakiye (son gün)", "acik_fark": "Açık fark (son gün)",
        "fark_sayisi": "Fark sayısı", "tarih": "Tarih", "durum": "Durum", "kapandi": "Kapandı", "acik": "Açık",
        "hazirlayan": "Hazırlayan", "kontrol": "Kontrol eden", "onaylayan": "Onaylayan", "banka": "Banka", "en_sik_sorun": "En sık sorun",
        "iban": "IBAN", "gun": "Gün", "ok_gun": "OK gün", "son_sonuc": "Son sonuç", "acik_yas": "Kaç gündür açık", "neden": "Neden",
        "fark_dagilimi": "Fark dağılımı (FARK ya da T-Base ≠ SAP hesap-günleri, tutara göre)", "aralik": "Tutar aralığı",
        "yas_dagilimi": "Açık hesap yaşı (son gün)", "yas": "Yaş", "sayi": "Sayı", "grafik": "Günlere göre mutabakat oranı",
        "not": "Parity ile üretildi. Ekrandaki dönem analiziyle aynı sayılar; günün ayrıntısı o günün mutabakat raporunda.", "yok": "—",
        "fark_kova": {"0-100": "0 – 100", "100-1000": "100 – 1.000", "1000-10000": "1.000 – 10.000", "10000-100000": "10.000 – 100.000",
                      "100000+": "100.000 ve üzeri"},
        "yas_kova": {"1": "1 gün", "2-3": "2 – 3 gün", "4-7": "4 – 7 gün", "8+": "8 gün ve üzeri"},
    },
    "en": {
        "baslik": "Period Reconciliation Report", "ozet": "Summary", "gunler": "Days", "bankalar": "Banks", "hesaplar": "Accounts",
        "dagilimlar": "Distributions", "sirket": "Company", "donem": "Period", "hazirlandi": "Prepared on",
        "donem_ozeti": "Period summary", "gun_sayisi": "Days compared", "kapanan_gun": "Closed days (final approval)",
        "hesap_gun": "Account-days", "ok_hesap_gun": "OK account-days", "oran": "Reconciliation rate", "son_gun": "Last comparison day",
        "son_gun_incelenecek": "To review on last day", "acik_kalem": "Open accounts (last day)", "en_uzun_acik": "Longest open (comparison days)",
        "sonuc_sayilari": "Result counts (account-days)", "sonuc": "Result", "adet": "Count", "toplam": "Total",
        "para_birimleri": "By currency", "para_birimi": "Currency", "hesap": "Account", "hesap_sayisi": "Accounts",
        "ok": "OK", "incelenecek": "To review", "mutabik_bakiye": "Reconciled balance (last day)", "acik_fark": "Open difference (last day)",
        "fark_sayisi": "Differences", "tarih": "Date", "durum": "Status", "kapandi": "Closed", "acik": "Open",
        "hazirlayan": "Prepared by", "kontrol": "Reviewed by", "onaylayan": "Approved by", "banka": "Bank", "en_sik_sorun": "Most frequent issue",
        "iban": "IBAN", "gun": "Days", "ok_gun": "OK days", "son_sonuc": "Last result", "acik_yas": "Days open", "neden": "Reason",
        "fark_dagilimi": "Difference distribution (DIFFERENCE or T-Base ≠ SAP account-days by amount)", "aralik": "Amount range",
        "yas_dagilimi": "Open account age (last day)", "yas": "Age", "sayi": "Count", "grafik": "Reconciliation rate by day",
        "not": "Generated by Parity. Same figures as the period analysis on screen; each day's detail is in that day's reconciliation report.",
        "yok": "—",
        "fark_kova": {"0-100": "0 – 100", "100-1000": "100 – 1,000", "1000-10000": "1,000 – 10,000", "10000-100000": "10,000 – 100,000",
                      "100000+": "100,000 and above"},
        "yas_kova": {"1": "1 day", "2-3": "2 – 3 days", "4-7": "4 – 7 days", "8+": "8 days and more"},
    },
}
