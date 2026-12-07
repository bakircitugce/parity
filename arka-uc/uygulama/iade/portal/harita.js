// Parity → portal sayfası yardımcı betiği (T-220), 3/3: formun durumu ve "portal haritası" (tanılama dosyası).
//
// Portalı Parity'yi yazan göremiyor: giriş insanda. Bir adım takılırsa neden takıldığını anlamanın tek yolu sayfanın YAPISINI görmek.
// `harita` bunu çıkarır: hangi alan var (kimliği, türü, etiketi), hangi liste hangi seçenekleri sunuyor, tablonun sütunları neler.
// - Alanlara YAZILMIŞ DEĞERLER haritaya GİRMEZ (VKN, adres, tutar yok): yalnız yapı. Liste seçenekleri girer (şehirler, fatura
//   tipleri, muafiyet kodları — sayfanın sunduğu seçenekler); uzun listeden yalnız ilk 60 seçenek, her biri en çok 80 harf.
// - Dosya Parity'de kalır; kişi "Tanılama dosyasını indir" ile alır ve kendisi iletir. Parity hiçbir yere göndermez.

var HARITA_TURLERI = ['field', 'button', 'editorgrid', 'grid', 'window', 'tabpanel', 'fieldset', 'form'];

function haritaBileseni(c) {
  var tur = '';
  try { tur = c.getXType ? String(c.getXType() || '') : ''; } catch (e) { tur = ''; }
  var zincir = '';
  try { zincir = c.getXTypes ? String(c.getXTypes() || '') : ''; } catch (e) { zincir = ''; }
  var ilgili = HARITA_TURLERI.some(function (t) { return ('/' + zincir + '/').indexOf('/' + t + '/') >= 0; })
    || ['alan', 'dugme', 'izgara', 'pencere'].some(function (t) { return turMu(c, t); });
  if (!ilgili) return null;
  var b = { id: kisa(c.id, 60), tur: kisa(tur, 30), etiket: kisa(etiketi(c), 80), ad: kisa(c.name || '', 60), gorunur: !!(c.rendered && gorunur(dom(c))),
    kapali: !!(c.disabled || c.readOnly), ust: kisa(c.ownerCt ? c.ownerCt.id : '', 60) };
  if (c.iconCls) b.simge = kisa(c.iconCls, 40);
  if (c.collapsed) b.daraltilmis = true;
  if (turMu(c, 'combo')) {
    var kayitlar = depoKayitlari(c);
    b.liste = { sayi: kayitlar.length, uzak: c.mode !== 'local', gorunenAlan: kisa(c.displayField, 40), degerAlan: kisa(c.valueField, 40),
      alanlar: kayitlar.length ? Object.keys(kayitlar[0].data).slice(0, 12) : [],
      secenekler: kayitlar.slice(0, 60).map(function (r) { return [kisa(r.data[c.valueField || c.displayField], 80), kisa(gorunenMetin(c, r), 80)]; }) };
  }
  if (c.getColumnModel && c.getStore) {
    var cm = c.getColumnModel(), sutunlar = [];
    for (var k = 0; k < cm.getColumnCount(); k++) {
      var ed = null;
      try { var duz = cm.isCellEditable(k, 0) ? cm.getCellEditor(k, 0) : null; ed = duz && duz.field && duz.field.getXType ? String(duz.field.getXType()) : (duz ? 'var' : null); } catch (e) { ed = null; }
      sutunlar.push({ sira: k, kimlik: kisa(cm.getColumnId(k), 30), baslik: kisa(kat(cm.getColumnHeader(k)), 60), veri: kisa(cm.getDataIndex(k), 40),
        gizli: !!cm.isHidden(k), duzenleyici: ed });
    }
    b.sutunlar = sutunlar;
    b.satir = c.getStore().getCount();
  }
  return b;
}

KOMUT.harita = function (a) {
  var bilesenler = [];
  hepsi().forEach(function (c) { try { var b = haritaBileseni(c); if (b) bilesenler.push(b); } catch (e) { /* tek bileşen okunamadı: ötekiler girer */ } });
  return { tamam: true, harita: { ext: kisa(E.version || '?', 20), extNet: !!E.net, yol: kisa(location.pathname, 120), bilesenSayisi: bilesenler.length,
    pencere: uyari(E.getCmp(a && a.form)), mesgul: mesgul(), bilesenler: bilesenler.slice(0, 1500) } };
};

// Yazısı desene TAM uyan, görünen, en içteki öğeler (hangi etiketle yazılmış olursa olsun; uzun yazılı kaplar hiç denenmez).
function yazisiUyanlar(desen) {
  var bulunan = [], ogeler = document.body ? document.body.getElementsByTagName('*') : [];
  for (var i = 0; i < ogeler.length; i++) {
    var o = ogeler[i], yazi = o.textContent || '';
    if (yazi.length > 200 || !desen.test(kat(yazi)) || !gorunur(o)) continue;
    if (!Array.prototype.some.call(o.children, function (alt) { return desen.test(kat(alt.textContent)); })) bulunan.push(o);
  }
  return bulunan;
}

// Açık sekmenin başlığı mı (sekme şeridinin içinde): form açıkken aynı yazı ("Fatura Oluştur") orada da durur; ona basmak yeni form AÇMAZ.
function sekmeBasligi(o) {
  for (var p = o; p && p !== document.body; p = p.parentNode) {
    if ((typeof p.className === 'string' && /(^|\s)x-tab-strip/.test(p.className)) || (p.getAttribute && p.getAttribute('role') === 'tablist')) return true;
  }
  return false;
}
function anaDugmeler(duzen) {
  var hepsi_ = yazisiUyanlar(new RegExp(duzen)), menude = hepsi_.filter(function (o) { return !sekmeBasligi(o); });
  return { menude: menude, sekmede: hepsi_.length - menude.length };
}
// Ana sayfadaki (çerçevenin dışındaki) düğme / menü satırı: yazısı desene TAM uyan, görünen, en içteki öğe; sekme başlığı sayılmaz
// (T-222: gerçek portalda "Fatura Oluştur" soldaki menü ağacında; form açılınca aynı ad sekme başlığında da görünür). ExtJS gerekmez.
KOMUT.ana_dugme = function (a) {
  var d = anaDugmeler(a.duzen);
  if (!d.menude.length) return hata('dugme_bulunamadi', { sekmede: d.sekmede });
  tikla(d.menude[0]);
  return { tamam: true, sayi: d.menude.length, sekmede: d.sekmede };
};

// Ana sayfanın (çerçevenin dışı) kısa görünümü: form açılamadığında "ne vardı" sorusunun cevabı. Yazı içerikleri değil, yalnız sayılar ve
// çerçeve adları; aranan düğmenin kaç yerde göründüğü.
KOMUT.ana_harita = function (a) {
  var cerceveler = [], d = anaDugmeler(a.duzen), dugme = d.menude.length;
  Array.prototype.forEach.call(document.querySelectorAll('iframe'), function (f) { cerceveler.push({ ad: kisa(f.name, 60), gorunur: gorunur(f) }); });
  return { tamam: true, harita: { ext: E && E.version ? kisa(E.version, 20) : null, yol: kisa(location.pathname, 120), cerceveler: cerceveler.slice(0, 40),
    dugme: dugme, sekmeBasligi: d.sekmede, pencere: E && E.MessageBox ? uyari() : null } };
};

// Doldurmaya başlamadan önce: form boş mu (alanlar dolu mu, tabloda satır var mı), açık uyarı var mı. Yalnız okur.
KOMUT.durum = function (a) {
  var dolu = [];
  (a.bosOlmali || []).forEach(function (kimlik) {
    var f = E.getCmp(kimlik);
    if (f && f.getValue && metinle(f.getValue()) !== '') dolu.push(kimlik);
  });
  var g = a.izgara ? izgaraBul(a.izgara) : { c: null };
  return { tamam: true, dolu: dolu, satir: g.c ? g.c.getStore().getCount() : null, pencere: uyari(E.getCmp(a.form)), mesgul: mesgul() };
};
