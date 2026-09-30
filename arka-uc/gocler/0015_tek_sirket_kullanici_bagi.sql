-- 0015 · Var olan kullanıcıların şirket bağı (T-36 tamamlayıcısı): göç 0014 gün kayıtlarını tek şirkete yazdı ama kullanıcıları
-- bağlamadı; şirketsiz hazırlayan/kontrol eden/onaylayan hiçbir günde çalışamaz (403 sirket_atanmamis). Tek şirketli kurulumda
-- yönetici dışındaki şirketsiz kullanıcılar o şirkete bağlanır. Birden çok şirket varsa TAHMİN EDİLMEZ: yönetici
-- PUT /api/kullanicilar/{ad}/sirketler ile atar (kullanıcı o zamana kadar açık hata görür, sessiz değil).
-- Yeni kurulumda göç anında kullanıcı yoktur; bu göç hiçbir şey yapmaz.
-- Kural: uygulanmış göç dosyası DEĞİŞTİRİLMEZ; değişiklik yeni numaralı göçle yapılır.

INSERT INTO kullanici_sirket (kullanici_id, sirket_id)
SELECT k.id, s.id
FROM kullanici k
CROSS JOIN sirket s
WHERE k.rol <> 'yonetici'
  AND (SELECT count(*) FROM sirket) = 1
  AND NOT EXISTS (SELECT 1 FROM kullanici_sirket ks WHERE ks.kullanici_id = k.id);
