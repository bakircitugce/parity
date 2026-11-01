"""
İşlem mutabakatı sayfalarının etiketleri (T-42) — Excel raporunun "Investment (Vadeli)", "Loan (Kredi)", "FX (Döviz)" sayfaları
(islem_sayfalari.py, vadeli_sayfasi.py), Türkçe (ana) ve İngilizce.

- Sayfa adları ve T-Base'in sütun başlıkları her dilde AYNI: Tuğçe'nin şablonundaki adlar, T-Base'in kendi dili (Daily Transactions
  gibi). Vadeli listesinin 16 başlığı okuyucunun kolon tablosundan gelir (okuyucular/tbase_yatirim.KOLONLAR: dosyadaki yazı ve sıra,
  tek kaynak). Kredi ve döviz başlıkları Tuğçe'nin şablonundan; T-Base'in bu iki listesinin dışa aktarımı hiç görülmedi (T-42 analizi:
  beş günde de liste boştu), gerçek dosya gelince birebir doğrulanır.
- Kontrol sütunlarının başlığı da şablonun dilinde (İngilizce); yalnız "Banka (kaynak)" raporun dilinde (Daily Transactions'taki gibi,
  etiketler.METIN "kaynak_basligi").
- Başlık yapılan hesabı olduğu gibi söyler. Dönüş hesabında Other Tax ve Fund da düşülür (T-Base'in tanımı; karşılaştırma motoru da
  böyle denetler, mutabakat/yatirim.py kural 3). Tuğçe'nin W sütunu "Amount + Interest − Withholding Tax" diyor; başlık onu yazsaydı
  Other Tax ya da Fund dolu geldiği gün hücredeki sayı başlığın söylediği hesap olmazdı. Net Gain ve fark T-Base'in Return Amount'undan
  (motorun cümlesindeki "Return − Amount" gibi); sayfada hesaplanmış "Return" sütunu da olduğu için başlıkta "Return Amount" yazılır.
- Sonuç adları ekrandaki vadeli sonuç rozetleriyle aynı olmalı (arayüz sözlüğü; iki taraf aynı adı yazsın).
- Durum cümleleri raporun gününü anlatır ("bu gün"): rapor sonradan açılır, "bugün" yanlış güne düşer. Kredi ve döviz için bu sürümde
  liste yüklenemez (okuyucu yok); kontrol edilmedi cümlesi eksik olanı olduğu gibi söyler: liste de beyan da yok.
- Liste boş (vadeli_bos) ile satırları başka şirketlerin hesabında olan liste (vadeli_baska_sirketin) ayrı cümledir: ikincisinde
  liste doluydu ama bu şirket için hiçbir şey karşılaştırılmadı — "vadesi dolan mevduat yok" demek kontrol edilmemiş günü kontrol
  edilmiş gösterirdi (T-42 denetimi, 30.09). Ekranın aynı durumdaki başlığı ve notuyla aynı şeyi söyler (arayuz i18n/islem.*.ts
  islem.vadeli.baskaSirketin, baskaSirketinHatali, baskaSirketinNot); ekrandaki "yukarıdaki uyarılar" Excel'de Özet sayfasının
  uyarılarıdır. Not ayrı satırda: tek cümle yazdırmada ilk kâğıdın kenarında kesiliyordu.
"""

from __future__ import annotations

from ..okuyucular.tbase_yatirim import KOLONLAR

VADELI_SAYFASI, KREDI_SAYFASI, DOVIZ_SAYFASI = "Investment (Vadeli)", "Loan (Kredi)", "FX (Döviz)"
ISLEM_SAYFALARI = (VADELI_SAYFASI, KREDI_SAYFASI, DOVIZ_SAYFASI)  # Tuğçe'nin şablonundaki sıra (Daily Transactions'tan sonra)

VADELI_KOLONLARI = tuple(KOLONLAR.values())  # Active · Bank · Account No · … · Net Gain · Return Amount (16)
VADELI_KONTROL = ("Return (Amount + Interest − Withholding Tax − Other Tax − Fund)", "Check", "Net Gain (Return Amount − Amount)", "Check")
VADELI_BANKA = ("Bank Amount", "Difference (Bank − Return Amount)", "Result")  # ardından "Banka (kaynak)" (raporun dilinde) ve "Comment"
YORUM = "Comment"
KREDI_KOLONLARI = ("Bank", "Account No", "Currency", "Off Shore?", "Type", "Detail Type", "Transaction Date", "Value Date", "Amount",
                   "Maturity Date", "Interest Date", "Interest Rate", "Interest", "BSMV Rate", "BSMV", "KKDF Rate", "KKDF",
                   "Explanation", "Payment Total", "Balance", "WA Payment Day")
DOVIZ_KOLONLARI = ("Transaction No", "Transaction Date", "Value Date", "Type", "Description", "Bank", "Currency", "Amount", "Rate",
                   "Corr. Bank", "Corr. Currency", "Corr. Amount", "Best Rate", "Avg Rate", "TCMB Rate", "Tax Amount", "Tax Rate",
                   "Com. Amount", "Com. Rate", "Cross Rate", "USD Amount")

VADELI_SONUC = {  # mutabakat/yatirim.SONUCLAR'ın adları; bilinmeyen kod raporda kodunun kendisiyle yazılır (sessizce gizlenmez)
    "tr": {"ok": "OK", "fark": "FARK", "tbase_tutmuyor": "T-BASE TUTMUYOR", "hareket_yok": "HAREKET YOK",
           "birden_cok_hareket": "BİRDEN ÇOK HAREKET", "ekstre_yok": "EKSTRE YOK", "ekstre_guvenilmez": "EKSTRE KULLANILAMADI",
           "listede_olmayan_hesap": "LİSTEDE OLMAYAN HESAP", "incelenmeli": "İNCELENMELİ"},
    "en": {"ok": "OK", "fark": "DIFFERENCE", "tbase_tutmuyor": "T-BASE MISMATCH", "hareket_yok": "NO TRANSACTION",
           "birden_cok_hareket": "MULTIPLE TRANSACTIONS", "ekstre_yok": "NO STATEMENT", "ekstre_guvenilmez": "STATEMENT NOT USABLE",
           "listede_olmayan_hesap": "ACCOUNT NOT IN LIST", "incelenmeli": "REVIEW NEEDED"},
}
DENETIM = {"tr": {True: "Tutuyor", False: "Tutmuyor"}, "en": {True: "True", False: "False"}}  # Check sütunu (Tuğçe'nin X ve Z'si)

ISLEM = {
    "tr": {
        "baslik_vadeli": "Vadeli Mevduat Mutabakatı", "baslik_kredi": "Kredi İşlemleri", "baslik_doviz": "Döviz İşlemleri",
        "liste_kredi": "kredi", "liste_doviz": "döviz",
        "vadeli_yuklenmedi": "Kontrol edilmedi: bu güne T-Base vadeli listesi (INVESTMENT) yüklenmedi.",
        "vadeli_bos": "Bu gün vadesi dolan mevduat yok: T-Base vadeli listesi boş ({dosya}).",
        "vadeli_satirsiz": "Karşılaştırılacak satır yok: T-Base vadeli listesinin satırları okunamadı ({dosya}); nedenleri aşağıda.",
        "vadeli_baska_sirketin": "Kontrol edilmedi: T-Base vadeli listesindeki mevduatların hiçbiri bu şirketin hesabında değil ({dosya}).",
        "vadeli_baska_sirketin_hatali": "Kontrol edilmedi: T-Base vadeli listesinde okunabilen mevduatların hiçbiri bu şirketin hesabında "
                                        "değil; {sayi} satır okunamadı ({dosya}).",
        "vadeli_baska_sirketin_notu": "Not: satırlar başka şirketlerin hesaplarında; hangisi olduğu Özet'teki uyarılarda yazılı.",
        "vadeli_birden_cok_liste": "Karşılaştırma yapılmadı: bu güne birden çok T-Base vadeli listesi yüklendi; fazla olan günden "
                                   "çıkarılmalı.",
        "vadeli_okunamadi": "Kontrol edilmedi: T-Base vadeli listesi okunamadı ({dosya}).",
        "liste_yuklenmedi": "Kontrol edilmedi: {liste} listesi yüklenmedi, 'işlem yok' beyanı da verilmedi.",
        "islem_yok_beyani": "Bu gün için {liste} işlemi yok — beyan eden: {kisi}, {zaman}.",
        "bilinmeyen_durum": "Durum: {kod}",
        # T-42c döviz listesi (DOVIZ_LISTESI açıkken): liste durumu ve talimat sütunu
        "liste_satirlar": "T-Base {liste} listesi: {dosya} — {sayi} işlem{hatali}.",
        "liste_hatali_eki": ", {sayi} satır okunamadı",
        "liste_bos": "Bu gün {liste} işlemi yok: T-Base listesi boş ({dosya}){hatali}.",
        "liste_okunamadi": "Kontrol edilmedi: T-Base {liste} listesi okunamadı ({dosya}).",
        "liste_birden_cok": "Karşılaştırma yapılmadı: bu güne birden çok T-Base {liste} listesi yüklendi; fazla olan günden çıkarılmalı.",
        "talimat_sutunu": "Talimat", "talimat_eslesti": "Talimatla eşleşti", "talimat_tutmuyor": "Talimatla tutmuyor: {alanlar}",
        "talimat_yok": "Talimat yok", "talimat_birden_cok": "Birden çok talimat", "talimat_paylasilan": "Aynı talimat birden çok satırda", "talimat_alan_kur": "kur",
        "talimat_alan_karsi_tutar": "TL karşılığı", "talimat_alan_valor_tarihi": "valör",
        "sira_notu": "#: T-Base vadeli listesindeki satır numarası.",
        "banka_notu": "Not: Bank Amount toplamı yalnız bankada girişi bulunan satırları içerir; T-Base tutarlarının toplamı bütün satırları.",
        "kapsam_notu": "Bankada girişi bulunan satır: {kapsam}.", "kapsam": "{pb} {bulunan} / {toplam}",
        "okunamayan_baslik": "Okunamayan satırlar (mutabakata girmedi):", "okunamayan_satir": "Satır {no}: {neden}",
        "okuma_notu": "Not: bankanın tutarı görüntü okumada bakiyeden düzeltildi.",
    },
    "en": {
        "baslik_vadeli": "Time Deposit Reconciliation", "baslik_kredi": "Loan Transactions", "baslik_doviz": "FX Transactions",
        "liste_kredi": "loan", "liste_doviz": "FX",
        "vadeli_yuklenmedi": "Not checked: no T-Base investment list (INVESTMENT) was uploaded for this day.",
        "vadeli_bos": "No deposits mature on this day: the T-Base investment list is empty ({dosya}).",
        "vadeli_satirsiz": "No rows to compare: the rows of the T-Base investment list could not be read ({dosya}); reasons below.",
        "vadeli_baska_sirketin": "Not checked: none of the deposits in the T-Base investment list is on this company's accounts ({dosya}).",
        "vadeli_baska_sirketin_hatali": "Not checked: none of the readable deposits in the T-Base investment list is on this company's "
                                        "accounts; {sayi} row(s) could not be read ({dosya}).",
        "vadeli_baska_sirketin_notu": "Note: the rows are on other companies' accounts; which one is written in the warnings on the Summary "
                                      "sheet.",
        "vadeli_birden_cok_liste": "Not compared: more than one T-Base investment list was uploaded for this day; remove the extra one "
                                   "from the day.",
        "vadeli_okunamadi": "Not checked: the T-Base investment list could not be read ({dosya}).",
        "liste_yuklenmedi": "Not checked: no {liste} list was uploaded and no 'no transactions' declaration was given.",
        "islem_yok_beyani": "No {liste} transactions for this day — declared by {kisi}, {zaman}.",
        "bilinmeyen_durum": "Status: {kod}",
        "liste_satirlar": "T-Base {liste} list: {dosya} — {sayi} transaction(s){hatali}.",
        "liste_hatali_eki": ", {sayi} row(s) could not be read",
        "liste_bos": "No {liste} transactions for this day: the T-Base list is empty ({dosya}){hatali}.",
        "liste_okunamadi": "Not checked: the T-Base {liste} list could not be read ({dosya}).",
        "liste_birden_cok": "Not compared: more than one T-Base {liste} list was uploaded for this day; remove the extra one.",
        "talimat_sutunu": "Instruction", "talimat_eslesti": "Matches instruction", "talimat_tutmuyor": "Differs from instruction: {alanlar}",
        "talimat_yok": "No instruction", "talimat_birden_cok": "More than one instruction", "talimat_paylasilan": "Same instruction on several rows", "talimat_alan_kur": "rate",
        "talimat_alan_karsi_tutar": "TL amount", "talimat_alan_valor_tarihi": "value date",
        "sira_notu": "#: row number in the T-Base investment list.",
        "banka_notu": "Note: Bank Amount totals include only rows with a bank credit found; T-Base amount totals include all rows.",
        "kapsam_notu": "Rows with a bank credit found: {kapsam}.", "kapsam": "{pb} {bulunan} / {toplam}",
        "okunamayan_baslik": "Rows that could not be read (not reconciled):", "okunamayan_satir": "Row {no}: {neden}",
        "okuma_notu": "Note: the bank amount was corrected from the balance during image reading.",
    },
}
