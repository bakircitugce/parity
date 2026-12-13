# ============================================================
# AYARLAR — ihtiyaç olursa sadece bu dosyayı değiştir
# ============================================================
from decimal import Decimal

ISIS_URL = "https://portal-isis.fitbulut.com/Login.aspx"

# Arayüzün açılacağı yerel adres (sadece bu bilgisayardan erişilir)
HOST = "127.0.0.1"
PORT = 8766

# Kendi şirketinizin VKN'leri. PDF'te alıcı olarak geçen bu numaralar
# iade faturasının muhatabı olarak ASLA seçilmez.
OWN_VKNS = {"7290021766"}

# ISIS'te giriş sonrası seçilen şirket (sayfa yenilenince otomatik seçilir)
ISIS_COMPANY = "PHILIP MORRIS TÜTÜN MAMULLER"

# Firma adresleri adresler.json dosyasında VKN'ye göre tutulur.
# ISIS'e gönderdiğin her faturanın adresi oraya otomatik kaydedilir.
ADDRESS_BOOK_FILE = "adresler.json"

DEFAULT_VAT_RATE = 20

# ISIS "Döviz" listesindeki adlar (ilk eşleşen seçilir).
# USD kayıttan doğrulandı; EUR/GBP adlarını ilk kullanımda kontrol et.
CURRENCY_LABELS = {
    "USD": ["Dolar"],
    "EUR": ["Euro", "Avro"],
    "GBP": ["İngiliz Sterlini", "Sterlin"],
}
# Döviz faturasında karşılık para birimi
CURRENCY_TARGET_LABEL = "Türk Lirası (TRY)"

# PDF'te kur yoksa TCMB'den alınır.
# TCMB_DAY_OFFSET = 1: fatura tarihinden bir önceki iş gününün listesi (VUK uygulaması)
# TCMB_DAY_OFFSET = 0: fatura tarihinin listesi
TCMB_DAY_OFFSET = 1
TCMB_RATE_FIELD = "ForexBuying"   # "ForexBuying" = döviz alış, "ForexSelling" = döviz satış

# KDV %0 satırlarda seçilecek istisna (kodu 351)
EXEMPTION_TEXT = "KDV - İstisna Olmayan Diğer"

# Öğrenme: bir firmadan kaç onaydan sonra benzer faturalar "Güvenli" sayılır
LEARN_MIN_APPROVALS = 3
# Aynı düzeltmeyi kaç kez yaparsan otomatik uygulanır
LEARN_MIN_REPEATS = 2

# SAP tutarı ile PDF tutarı arasında kabul edilen en büyük fark
AMOUNT_TOLERANCE = Decimal("0.05")

# ISIS
LOGIN_TIMEOUT_MINUTES = 10
BROWSER_CHANNEL = "msedge"   # Edge yoksa "chrome" ya da None (Playwright Chromium)
SLOW_MO_MS = 200
