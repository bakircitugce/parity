// Parity → portal sayfası yardımcı betiği (T-223): "Kaydet" (taslak), portalın mesaj kutusu ve kaydedilen formun sekmesi
// (yardimci.js, izgara.js ve iade_satiri.js'in devamı; aynı kapalı işlevde).
//
// Mehmet 07.12.2026 17:41 "evet": TOPLU KESİMDE "Kaydet"e Parity basar — yalnız taslak; gönderme insanda. Bu dosyanın komutlarını yalnız
// toplu kesim çağırır (kaydedici.py); tek fatura doldurmada "Kaydet"e yine insan basar.
// 🔴 Basılan düğmenin yazısı TAM "Kaydet"tir: "Kaydet ve Gönder" (ya da "Kaydet" ile başlayan başka her yazı) burada hiçbir ölçüte uymaz.
//    Yabancı bir pencerenin "Kaydet"i (iade satırının küçük penceresi) sayılmaz: fatura formunu (VKN alanı) içermeyen pencerenin
//    içindeki düğme elenir. Aynı yazılı birden çok düğme varsa (formun üstünde ve altında) belgedeki İLKİNE basılır — Tuğçe'nin kendi
//    aracı da öyle yapıyordu (kaydı: "Kaydet" adlı düğmelerin ilki) ve çalışıyordu; kaç tane olduğu cevapta döner (tanılama).
// Mesaj: portal "Kaydet"ten sonra bir mesaj kutusu açar (Tuğçe'nin kaydından: kutu, yazısı ve "Tamam" düğmesi). Kutunun ne dediğine
//    burada KARAR VERİLMEZ: başlığı, yazısı, simgesi ve GÖRÜNEN düğmeleri döner; "kaydedildi mi" kararını Parity verir (kaydedici.py).
//    Kutuyu kapatmak için yalnız TEK düğmeli kutunun o düğmesine basılır ve yalnız yazısı beklenenle aynıysa; soru soran (birden çok
//    düğmeli) kutuya dokunulmaz — cevabı insan verir.
// Sekme: kaydedilen formun sekmesi kapatılır ki sonraki fatura temiz bir formla başlasın ve açık formlar birikmesin. Yalnız sekmenin
//    KENDİ çarpısına basılır (portalın kendi kapatma yolu); sekme tanınamazsa hiçbir şeye basılmaz.

// Ret: bu dosyanın kodları adım nedeni DEĞİLDİR (hiçbiri kişiye kendi adıyla gitmez): kaydedici.py ve kayit_isi.py okur, kendi sonucuna
// çevirir (uyari_acik · kaydet_yok · kaydet_kapali; kutu / sekme kapanmadıysa yalnız "kapanmadı"). Kişiye giden cümleler iadeToplu
// sözlüğündedir; bu yüzden adımların `hata` yardımcısı kullanılmaz (adım nedenlerinin sözlük denetimi onu tarar).
function red(kod, ayrinti) { return { tamam: false, kod: kod, ayrinti: ayrinti || {} }; }

function belgeSirasi(a, b) { return dom(a) && dom(b) && (dom(a).compareDocumentPosition(dom(b)) & 4) ? -1 : 1; }

// Fatura formunun "Kaydet" düğmeleri: yazısı TAM "kaydet", görünür, yabancı bir pencerenin içinde değil. Belgedeki sırayla.
function kaydetDugmeleri(formKimligi) {
  var form = E.getCmp(formKimligi);
  return hepsi().filter(function (c) {
    if (!turMu(c, 'dugme') || kat(c.text) !== 'kaydet' || !(c.rendered && gorunur(dom(c)))) return false;
    for (var p = c.ownerCt; p; p = p.ownerCt) {
      if (turMu(p, 'pencere') && !(form && dom(p) && dom(form) && dom(p).contains(dom(form)))) return false;
    }
    return true;
  }).sort(belgeSirasi);
}

function kutuKoku() {
  var mb = E && E.MessageBox;
  if (!(mb && mb.isVisible && mb.isVisible())) return null;
  var d = mb.getDialog ? mb.getDialog() : null, kok = d ? (dom(d) || (d.body && d.body.dom)) : null;
  return kok ? { pencere: d, kok: kok.closest && kok.closest('.x-window-dlg') ? kok.closest('.x-window-dlg') : kok } : null;
}
function gorunenDugmeler(kok) { return Array.prototype.filter.call(kok.querySelectorAll('button'), gorunur); }
// Açık mesaj kutusu: {baslik, metin, simge: info | warning | error | question | '', dugmeler: [katlanmış yazılar]}; kutu yoksa null.
function mesajOku() {
  var k = kutuKoku(); if (!k) return null;
  var yazi = k.kok.querySelector('.ext-mb-text'), simgeEl = k.kok.querySelector('.ext-mb-icon'), simge = '';
  if (simgeEl && gorunur(simgeEl)) {
    ['error', 'warning', 'question', 'info'].forEach(function (ad) { if (!simge && new RegExp('ext-mb-' + ad).test(simgeEl.className)) simge = ad; });
  }
  var govde = k.pencere.body && k.pencere.body.dom ? k.pencere.body.dom : k.kok;
  return { baslik: kisa(k.pencere.title, 120), metin: kisa((yazi || govde).innerText, 600).trim(), simge: simge,
    dugmeler: gorunenDugmeler(k.kok).slice(0, 6).map(function (b) { return kat(b.textContent); }) };
}

// Basmadan önce (yalnız okur): kaç "Kaydet" düğmesi var, ilki kapalı mı, açık uyarı / pencere var mı.
KOMUT.kaydet_bak = function (a) {
  var d = kaydetDugmeleri(a.form);
  return { tamam: true, sayi: d.length, kapali: d.length ? !!d[0].disabled : false, pencere: uyari(E.getCmp(a.form)), mesgul: mesgul() };
};
// "Kaydet"e basar. Denetimler aynı çağrıda yeniden yapılır: araya giren uyarı ya da kaybolan düğme varsa basılmaz.
KOMUT.kaydet_bas = function (a) {
  var d = kaydetDugmeleri(a.form), u = uyari(E.getCmp(a.form));
  if (u) return red('pencere', u);
  if (!d.length) return red('dugme_bulunamadi', {});
  if (d[0].disabled) return red('dugme_kapali', { etiket: kisa(d[0].text) });
  ac(d[0]); tikla(d[0]);
  return { tamam: true, sayi: d.length, etiket: kisa(d[0].text) };
};
// "Kaydet"ten sonra: açılan mesaj kutusu; kutu yoksa önde duran başka bir pencere (portalın hata penceresi) ve portalın meşgul olup olmadığı.
KOMUT.mesaj_oku = function (a) {
  var kutu = mesajOku();
  return { tamam: true, kutu: kutu, pencere: kutu ? null : uyari(E.getCmp(a.form)), mesgul: mesgul() };
};
// Tanınan mesajın kutusunu kapatır: yazısı hâlâ `a.metin` ise ve kutuda TEK düğme varsa o düğmeye basar.
KOMUT.mesaj_kapat = async function (a) {
  var k = kutuKoku(); if (!k) return { tamam: true, kapandi: true, zaten: true };
  var okunan = mesajOku();
  if (kat(okunan.metin) !== kat(a.metin)) return red('mesaj_degisti', {});
  var dugmeler = gorunenDugmeler(k.kok);
  if (dugmeler.length !== 1) return red('mesaj_dugmesi', { sayi: dugmeler.length });
  tikla(dugmeler[0]);
  var bitis = Date.now() + 3000;
  while (Date.now() < bitis && kutuKoku()) await bekle(100);
  return { tamam: true, kapandi: !kutuKoku() };
};

// ANA sayfada çalışır (çerçevenin dışı; ExtJS gerekmez): adı verilen çerçeveyi taşıyan sekmenin çarpısına basar. Sekme, ExtJS'in sekme
// şeridindeki düzenden tanınır: başlığın kimliği "<sekme kabı>__<sekme>" biçimindedir ve çerçeve o <sekme> kimlikli kabın içindedir.
KOMUT.sekme_kapat = async function (a) {
  var cerceve = null, sayi = 0;
  Array.prototype.forEach.call(document.querySelectorAll('iframe'), function (f) { if (a.ad && f.name === a.ad) { cerceve = f; sayi++; } });
  if (sayi !== 1) return red('sekme_bulunamadi', { sayi: sayi });
  var basliklar = document.querySelectorAll('.x-tab-strip li'), carpi = null;
  for (var p = cerceve.parentNode; p && p !== document.body && !carpi; p = p.parentNode) {
    if (!p.id) continue;
    var uyan = Array.prototype.filter.call(basliklar, function (li) { return li.id.slice(-(p.id.length + 2)) === '__' + p.id; });
    if (uyan.length === 1) carpi = uyan[0].querySelector('.x-tab-strip-close');
  }
  if (!carpi || !gorunur(carpi)) return red('sekme_kapanmaz', {});
  tikla(carpi);
  var bitis = Date.now() + 5000;
  while (Date.now() < bitis && document.body.contains(cerceve)) await bekle(100);
  return { tamam: true, kapandi: !document.body.contains(cerceve) };
};
