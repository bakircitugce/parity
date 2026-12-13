# ISIS İade Faturası

## Çalıştırma
`baslat.bat` dosyasına çift tıkla. Paketler kurulur, tarayıcıda http://127.0.0.1:8766 açılır.
(Elle: `py -3 -m pip install -r requirements.txt` ve `py -3 app.py`)

## Akış
1. Fatura PDF'lerini ve SAP 21000400 dökümünü (Excel) bırak, "SAP ile kontrol et".
2. Her satırda ne kesileceği yazar: firma, matrah, KDV, toplam, para birimi. Satıra tıklayıp düzeltebilirsin.
3. Kesilecekleri işaretle → "Özeti gör ve ISIS'e geç" → mod seç → "ISIS'i aç ve başlat".
4. Açılan Edge'de giriş yap (CAPTCHA). Varsayılan "Hepsini otomatik kaydet" modu faturaları ardışık doldurur ve kaydeder; "Her faturada beni bekle" seçilirse her form için arayüzden Kaydet/Atla dersin.

## Dosyalar
- `config.py`  : varsayılan adres, kendi VKN'lerin (OWN_VKNS), tolerans, tarayıcı
- `core.py`    : PDF okuma, SAP okuma, eşleştirme
- `isis_bot.py`: ISIS'i dolduran Playwright kodu (seçiciler eski betikten)
- `app.py`     : yerel sunucu
- `frontend/app.jsx` : arayüz kaynağı; değiştirirsen `build.sh` ile `static/app.js` yeniden üretilir.
