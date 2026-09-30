# Marka ayarı (beyaz etiket)

Uygulama açılırken `marka.json` okunur; kod değişmeden ürün adı, kurum logosu ve renkler değişir.

- `urunAdi` — ekranda görünen ürün adı.
- `tanim` — adın altındaki kısa tanım, her dil için ayrı (`tr`, `en`); yoksa tanım satırı çıkmaz. Ad değişince bu da değişmeli.
- `altBilgi` — giriş ekranının en altındaki kurum satırı, her dil için ayrı (ör. "PMI Türkiye · Finans — yalnız iç kullanım"); yoksa satır çıkmaz. Her kurulum kendi satırını yazar (ör. Amerika kurulumu).
- `slogan` — açılış perdesinde logoların altındaki motto, her dil için ayrı (ör. "It all adds up."); yoksa sözlükteki motto kullanılır.
- `kurumAdi` — logonun yazı karşılığı ve sekme başlığı.
- `logo` — bu klasördeki dosyanın yolu (`/marka/...svg|png|jpg|webp`). Dış internet adresi kabul edilmez.
- `acilisVideo` — kurumun açılış filmi, bu klasördeki dosya (`/marka/...mp4|webm`); sessiz, 16:9, birkaç MB. Varsa sistem
  ilk açılışta bunu oynatır (bitince ya da tıklayınca kalkar, en çok 15 sn); yoksa ya da açılamazsa hareketli perde
  (logolar + motto). Dış internet adresi kabul edilmez.
- `renkler` — `ana` (lacivert), `anaKoyu` (üzerine gelince), `vurgu` (tek vurgu rengi); `#RRGGBB`.

`logo.png` — PMI arması, saydam zemin (26.09.2026: ürün sahibinin verdiği görselden ayıklandı; beyaz daire ve siyah köşeler çıkarıldı).
`logo-beyaz.png` — aynı arma beyaz, koyu zemin için (şimdilik kullanılmıyor).
`acilis.mp4` — açılış filmi (27.09.2026: ürün sahibinin Gemini ile ürettirdiği 10 sn'lik video; "It all adds up." mottosuyla;
sesi kaldırılmış, 1280×720, H.264, web için hazırlanmış — aslı `marka-taslak/gelen/`, git dışı).
Kurumsal kılavuzdaki vektör (SVG) logo gelince bunların yerine konmalı; daha keskin olur.
Bozuk ya da eksik alan varsayılan değere düşer; ekran kırılmaz, tarayıcı konsoluna uyarı yazılır.
