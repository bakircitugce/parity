// Parity → portal sayfası yardımcı betiği (T-222), "iadeye konu olan fatura" satırı (yardimci.js ve izgara.js'in devamı; aynı kapalı işlevde).
//
// İade faturası, iade edilen ASIL faturanın tarihini ve numarasını taşımak zorundadır. Portalın bu bilgiyi nasıl aldığını Parity'yi
// yazan GÖREMEDİ. İlk varsayım (alanlar formun içinde, yanında "Ekle" düğmesi) Tuğçe'nin ilk gerçek denemesinde (07.12.2026) tutmadı:
// bölüm bir tabloymuş ("Satır Ekle" / "Satır Sil"; sütunlar: oluşturma tarihi · fatura no · kâğıt faturaya iade) ve tablo boş kaldı.
// Bu yüzden üç düzen de tanınır; hangisinin çıktığı adımın cevabında `yol` olarak döner (tanılama dosyasına da girer):
//   alan     tarih ve numara alanları formun içinde (kapalı bir bölümdeyse açılır): yazılır, yanındaki "Ekle"ye basılır
//   satir    tablonun "Satır Ekle"si tabloya boş bir satır ekler: hücreler yerinde yazılır (alanlar tablonun düzenleyicileridir)
//   pencere  "Satır Ekle" küçük bir pencere açar, alanlar oradadır: yazılır, pencerenin onay düğmesine basılır
// Hangi düzen olursa olsun sonuç AYNI yoldan doğrulanır (tarif.py `iadeListesi`): asıl fatura numarası sayfadaki bir tablonun
// kayıtlarına TAM BİR kez girmiş olmalı. Tahmin yok: düzen tanınamazsa adım `iade_acilmadi` ile durur, insan elle ekler.
// 🔴 Küçük pencerenin onay düğmesi "Kaydet" adını taşıyabilir. Faturayı kaydeden "Kaydet" ile karışmaması için o ad YALNIZ fatura
//    formunu (a.form — VKN alanı) İÇERMEYEN bir pencerenin içinde aranır; form sayfasındaki hiçbir "Kaydet"e bu dosya dokunmaz.

function gorunenAlan(kimlik) {
  var f = E.getCmp(kimlik);
  return f && f.rendered && gorunur(dom(f)) ? f : null;
}
// Alan, henüz gösterilmemiş bir pencerenin içinde mi: öyleyse pencereyi Parity KENDİSİ göstermez — portalın "Satır Ekle"si açar
// (düğme pencereyi açarken alanları sıfırlıyor ya da "yeni satır" kipine alıyor olabilir).
function kapaliPencerede(f) {
  for (var p = f.ownerCt; p; p = p.ownerCt) { if (turMu(p, 'pencere') && (p.hidden || !p.rendered)) return true; }
  return false;
}
function yeniKayitlar(depo, once) { return depo.data.items.filter(function (r) { return once.indexOf(r.id) < 0; }); }
function dugmeYok(b) { return hata(b.denenen.some(function (d) { return d.sayi > 1; }) ? 'dugme_belirsiz' : 'dugme_bulunamadi', { denenen: b.denenen }); }

// Bölümü hazırlar: alanlar zaten görünürse (ya da bölümü açınca görünüyorsa) `alan`; değilse tablonun "Satır Ekle"sine basar ve
// ne olduğuna bakar — tabloya yeni satır geldiyse `satir` (kaydının kimliğiyle), alanlar göründüyse `pencere`.
KOMUT.iade_ac = async function (a) {
  var f = E.getCmp(a.alan), tarih = a.tarih ? E.getCmp(a.tarih) : null;
  var alanlarGorunur = function () {
    return gorunenAlan(a.alan) || (tarih && gorunenAlan(a.tarih));
  };
  if (f && !kapaliPencerede(f)) { ac(f); if (alanlarGorunur()) return { tamam: true, yol: 'alan' }; }
  if (tarih && !kapaliPencerede(tarih)) { ac(tarih); if (alanlarGorunur()) return { tamam: true, yol: 'alan' }; }
  var g = izgaraBul(a.izgara, true); if (!g.c) return izgaraYok(g);
  var grid = g.c, u = uyari(grid); if (u) return hata('pencere', u);
  ac(grid);
  var dogrudan = E.getCmp('btnAddIadeFatura');
  var b = dogrudan && !dogrudan.disabled && dogrudan.rendered && gorunur(dom(dogrudan))
    ? { c: dogrudan, secenek: -1, zayif: false, denenen: [] }
    : coz(a.dugme, grid);
  if (!b.c) return dugmeYok(b);
  if (b.c.disabled) return hata('dugme_kapali', { etiket: kisa(etiketi(b.c)) });
  var depo = grid.getStore(), once = depo.data.items.map(function (r) { return r.id; }), bilgi = { dugme: kisa(etiketi(b.c)), zayif: !!b.zayif };
  try { if (grid.stopEditing) grid.stopEditing(); } catch (e) { /* açık düzenleme yoktu */ }
  tikla(b.c);
  var bitis = Date.now() + (a.sure || 8000);
  while (Date.now() < bitis) {
    await bekle(100);
    var yeni = yeniKayitlar(depo, once);
    if (yeni.length > 1) return hata('satir_fazla', { sayi: yeni.length, dugme: bilgi.dugme });
    if (yeni.length === 1) {
      await bekle(250);  // portal yeni satırda kendiliğinden bir hücre açıyorsa o iş bitsin
      await sakin(a.sure);
      return Object.assign({ tamam: true, yol: 'satir', kayit: yeni[0].id }, bilgi);
    }
    if (alanlarGorunur()) return Object.assign({ tamam: true, yol: 'pencere' }, bilgi);
  }
  return hata('iade_acilmadi', { dugme: bilgi.dugme });
};

// Tarihi ya da numarayı yazar: satır düzeninde (kayit verilmiş) tablonun hücresine, öteki iki düzende kimlikli alana.
KOMUT.iade_yaz = function (a) {
  var alanKimligi = null;
  if (a.bul) {
    for (var i = 0; i < a.bul.length; i++) {
      if (a.bul[i].id) { alanKimligi = a.bul[i].id; break; }
    }
  }
  var alan = alanKimligi ? E.getCmp(alanKimligi) : null;
  if (alan && gorunenAlan(alanKimligi) && !alan.readOnly && !alan.disabled) return KOMUT.yaz(a);
  return a.kayit != null ? KOMUT.hucre(a) : KOMUT.yaz(a);
};

// Satırı tabloya ekletir. Satır düzeninde satır zaten tablodadır (açık düzenleme tamamlanır); öteki ikisinde onay düğmesine basılır
// ve tabloya yeni kaydın girmesi beklenir (tablo bulunamazsa kısa bir bekleme — sonucu `iadeListesi` adımı doğrular).
KOMUT.iade_ekle = async function (a) {
  var g = izgaraBul(a.izgara, true), depo = g.c ? g.c.getStore() : null;
  if (a.kayit != null) {
    try { if (g.c && g.c.stopEditing) g.c.stopEditing(); } catch (e) { /* açık düzenleme yoktu */ }
    await sakin(a.sure);
    return { tamam: true, yol: 'satir' };
  }
  var f = gorunenAlan(a.alan); if (!f) return hata('alan_gorunmuyor', { etiket: kisa(a.alan) });
  var w = f.ownerCt; while (w && !turMu(w, 'pencere')) w = w.ownerCt;
  var form = E.getCmp(a.form), kucuk = !!w && !(form && dom(w) && dom(form) && dom(w).contains(dom(form)));
  var b = kucuk
    ? coz([{ tur: 'dugme', etiket: '^ekle$', icinde: true }, { tur: 'dugme', etiket: '^(ekle|tamam|kaydet|onayla|satir ekle)$', icinde: true }], w)
    : coz([{ tur: 'dugme', etiket: '^ekle$', yakin: a.alan }]);
  if (!b.c) return dugmeYok(b);
  if (b.c.disabled) return hata('dugme_kapali', { etiket: kisa(etiketi(b.c)) });
  var once = depo ? depo.data.items.map(function (r) { return r.id; }) : [];
  tikla(b.c);
  var bitis = Date.now() + (a.sure || 8000), eklendi = 0;
  while (depo && Date.now() < bitis && !eklendi) { await bekle(100); eklendi = yeniKayitlar(depo, once).length; }
  if (!depo) await bekle(400);
  await sakin(a.sure);
  return { tamam: true, yol: kucuk ? 'pencere' : 'alan', etiket: kisa(etiketi(b.c)), eklendi: eklendi };
};
