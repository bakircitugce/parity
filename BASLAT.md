# Parity — başlatma

Sürüm: bkz. `surum.txt` (bu sürüm: `0.1.0-20261102.*` — yeni görünüm: tam boy menü, Bugün özet kutuları, Gün ekranında başlangıç kartı ve kesim saatine geri sayım, Pano grafikleri).

## İlk kez (bir kere)
1. PyCharm → alttaki **Terminal** → şu iki satır (her birinden sonra Enter):
   ```
   mkdir C:\Parity
   git clone https://github.com/parity-finance-platform/parity-calistir.git C:\Parity\uygulama
   ```
2. Başlat: `C:\Parity\uygulama\Parity.cmd`
3. Parity penceresi: adınız, kullanıcı adı `tugce` (hazır), şifre iki kez (en az 12 karakter) → **Kur ve başlat**.
4. Tarayıcıda `yonetici` + aynı şifre → **Hesaplar → Listeyi yükle** → hesap listesi dosyası → **Ayarlar → Kesim saati 17:00** → çıkış.
5. `tugce` + aynı şifre → **Bugün** → gün → klasörü sürükle → Oku → Karşılaştır → Sonuç → Onay (Teams'ten ya da e-postayla bilgi aldım → Onayla ve günü kapat).

## Her gün
- Aç: `C:\Parity\uygulama\Parity.cmd` · Kapat: Parity penceresinde **Kapat** (günün yedeği kendiliğinden alınır).

## Yeni sürüm
1. Parity penceresinde **Kapat**.
2. Terminal: `cd C:\Parity\uygulama` → `git pull`
3. Yeniden aç. Verileriniz (`C:\Parity\veri`) korunur; yeni sürümün veritabanı adımları açılışta kendiliğinden uygulanır.

## Temiz kurulum (program klasörü bozulduysa)
Program klasörünü elle değiştirmek `git pull`'u bozar. O zaman: Parity'yi kapatın → Terminal: `cd C:\Parity` → `ren uygulama uygulama_eski`
→ yukarıdaki `git clone` satırı → `C:\Parity\uygulama\Parity.cmd`. Verileriniz (`C:\Parity\veri`) yerinde kalır, şifreniz değişmez.

## Bu sürümde yeni (Kasım 2026)
- Yükle adımında **Talimatları klasörden al**: Treasury `Archive_New` klasöründeki `_IN_` / `_FX_` talimatlarından günün listesindeki
  tarihlere (+2 gün) uyan ve PMPS unvanı geçenler güne eklenir; klasör yalnız okunur.
- Sonuç adımında vadeli (ve döviz listesi yüklüyse döviz) satırları talimatla karşılaştırılır (**Talimat** sütunu).
- Aynı gün iki ekstrede en son gönderilen önerilir; ekstre adları gün klasöründe görünen adla (`EKSTRELER\ADLI`).
- Günün özetinden **yöneticiye özet e-postası** taslağı (.eml; Outlook'ta açıp siz gönderirsiniz).
- **Kesim saati** (Ayarlar, 17:00) geçince bir önceki iş günü kapanmamışsa üstte sarı hatırlatma şeridi.
- Yapı Kredi'nin aynı sabahki 08:00 cetveli günün kapanışı sayılmaz ("yanlış gün"); öğleden sonraki cetvelde OK notlu ("bakiye saat … itibarıyla").

Veriler yalnız bu bilgisayarda kalır; internete ve dış servislere gönderilmez.
