# Parity — başlatma

Sürüm: `0.1.0-20261004.1117`

## İlk kez (bir kere)
1. PyCharm → alttaki **Terminal** → şu iki satır (her birinden sonra Enter):
   ```
   mkdir C:\Parity
   git clone https://github.com/parity-finance-platform/parity-calistir.git C:\Parity\uygulama
   ```
2. Başlat: `C:\Parity\uygulama\Parity.cmd`
3. Parity penceresi: adınız, kullanıcı adı `tugce` (hazır), şifre iki kez (en az 12 karakter) → **Kur ve başlat**.
4. Tarayıcıda `yonetici` + aynı şifre → **Hesaplar → Listeyi yükle** → hesap listesi dosyası → çıkış.
5. `tugce` + aynı şifre → **Bugün** → gün → klasörü sürükle → Oku → Karşılaştır → Sonuç → Onay (Teams'ten ya da e-postayla bilgi aldım → Onayla ve günü kapat).

## Her gün
- Aç: `C:\Parity\uygulama\Parity.cmd` · Kapat: Parity penceresinde **Kapat** (günün yedeği kendiliğinden alınır).

## Yeni sürüm
1. Parity penceresinde **Kapat**.
2. Terminal: `cd C:\Parity\uygulama` → `git pull`
3. Yeniden aç. Verileriniz (`C:\Parity\veri`) korunur; yeni sürümün veritabanı adımları açılışta kendiliğinden uygulanır.
   Bu sürüm bir kez TEMİZ başlar: eski veriler silinmeden `C:\Parity\veri_eski_<tarih>` klasörüne kaldırılır; Parity ilk günkü gibi açılır (yukarıdaki 3 ve 4. adımlar: şifre, sonra hesap listesi).

Veriler yalnız bu bilgisayarda kalır; internete ve dış servislere gönderilmez.
