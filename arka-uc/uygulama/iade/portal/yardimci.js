// Parity → portal sayfası yardımcı betiği (T-220), 1/3: ortak parçalar; alanı bulma, yazma, listeden seçme, düğmeye basma.
//
// Bu dosya Parity'nin sunucusunda ÇALIŞMAZ: sayfa.py onu (izgara.js ve harita.js ile birlikte) portalın fatura formunun açık olduğu
// çerçeveye gönderir; orada tek bir kapalı işlevin içinde çalışır ve sayfada iz bırakmaz.
//
// Neden böyle yazıldı (Tuğçe'nin kendi aracı neden "351'i seçemiyordu"): o araç alanları sayfanın o an ürettiği numaralarla
// (ext-gen591 …) ve listedeki seçeneği GÖRÜNEN YAZISIYLA arıyordu; numara her açılışta kayabiliyor, yazı tahmin edilenden farklı
// çıkabiliyordu. Portal ExtJS ile yazılmış: her alanın arkasında bir bileşen ve her listenin arkasında bir kayıt deposu var. Burada
//   - alan, kalıcı kimliğiyle (txtVKN …), etiketiyle ya da listesinin içeriğiyle bulunur; sayfanın ürettiği numaraya güvenilmez;
//   - listeden seçim, deponun kayıtlarında KODLA aranır (351, USD …), bulunan kayıt portalın kendi seçme işleviyle seçilir;
//   - tablo hücresi portalın kendi düzenleme yoluyla yazılır (izgara.js) — portalın hesapları ve denetimleri elle yazılmış gibi çalışır;
//   - her işten sonra alanın değeri GERİ OKUNUR ve döndürülür; doğru mu, yanlış mı kararını Parity verir (doldurucu.py).
// Bulunamayan ya da birden çok aday çıkan alan için TAHMİN YAPILMAZ: {tamam: false, kod, ayrinti} döner.
// 🔴 Görünmeyen (çizilmemiş) alana da yazılmaz — `alan_gorunmuyor`: ExtJS değeri bileşende tutar ve geri okuma "doğru" der ama forma
//    hiçbir şey girmez (07.12.2026 ilk gerçek deneme: iade edilen faturanın tarihi ve numarası böyle "yazılmış" sayıldı, tablo boş kaldı).
// Karşılaştırmalar Türkçe harf ve büyük-küçük harf ayrımı gözetmez (kat): desenler küçük harf ve aksansız yazılır.

var E = window.Ext;
var TUR = { combo: 'combo', tarih: 'datefield', sayi: 'numberfield', alan: 'field', dugme: 'button', izgara: 'editorgrid', pencere: 'window' };
var KOMUT = {};

function kat(s) {
  return String(s == null ? '' : s).replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ')
    .replace(/[İIıi]/g, 'i').replace(/[Şş]/g, 's').replace(/[Ğğ]/g, 'g').replace(/[Üü]/g, 'u').replace(/[Öö]/g, 'o').replace(/[Çç]/g, 'c')
    .toLowerCase().replace(/\s+/g, ' ').replace(/^[\s*:]+|[\s*:]+$/g, '');
}
function hata(kod, ayrinti) { return { tamam: false, kod: kod, ayrinti: ayrinti || {} }; }
function bekle(ms) { return new Promise(function (c) { setTimeout(c, ms); }); }
function kisa(s, n) { return String(s == null ? '' : s).slice(0, n || 60); }

// Görünür mü: yer kaplıyor, gizli değil ve SAYFANIN dışına (ExtJS'in gizleme yöntemi: -10000px) taşınmamış. Ekranın o an kaydırılmış
// olması görünmez saymaz (ölçü belgeye göredir) — form doldurulurken sayfa aşağı kayar, yukarıdaki düğme yine "görünür"dür.
function gorunur(dom) {
  if (!dom || !dom.getClientRects || !dom.getClientRects().length) return false;
  var r = dom.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && r.right + window.scrollX > 0 && r.bottom + window.scrollY > 0 && window.getComputedStyle(dom).visibility !== 'hidden';
}
function dom(c) { return c && c.el && c.el.dom ? c.el.dom : null; }
function hepsi() { return E.ComponentMgr.all.items.filter(function (c) { return c && !c.isDestroyed; }); }
// Bileşenin türü: önce ExtJS'in kendi tür zinciri; kayıtsız (xtype'sız) bir alt sınıfsa o türe özgü işlevlerinden tanınır.
var IZ = { combo: ['doQuery', 'onTriggerClick'], tarih: ['parseDate', 'formatDate'], sayi: ['fixPrecision', 'parseValue'], alan: ['getRawValue', 'setValue'],
  dugme: ['setHandler', 'toggle'], izgara: ['startEditing', 'getColumnModel'], pencere: ['toFront', 'center'] };
function turMu(c, tur) {
  try { if (c.isXType && c.isXType(TUR[tur] || tur)) return true; } catch (e) { /* tür zinciri okunamadı: işlevlerine bakılır */ }
  return !!IZ[tur] && IZ[tur].every(function (ad) { return typeof c[ad] === 'function'; });
}
function etiketi(c) {
  var ipucu = c.tooltip && (c.tooltip.text || c.tooltip.title || c.tooltip);
  return c.fieldLabel || c.text || c.title || (typeof ipucu === 'string' ? ipucu : '') || c.boxLabel || '';
}
function depoKayitlari(c) {
  var d = c && c.store, k = d && (d.snapshot || d.data);
  return k && k.items ? k.items : [];
}
function gorunenMetin(c, r) { return r.data[c.displayField || c.valueField]; }

// Bir arama ölçütüne uyan bileşenler. Ölçüt: id | tur + etiket (desen) + icerik (listesinde bulunması gereken desenler) + simge.
// `kap` verilirse yalnız onun sayfadaki alanının içindekiler. Görünen aday varsa yalnız görünenler sayılır (kapalı sekmedeki eş elenir).
function eslesenler(s, kap) {
  if (s.id) { var tek = E.getCmp(s.id); return tek && !(s.gorunur && !(tek.rendered && gorunur(dom(tek)))) ? [tek] : []; }  // gorunur: görünmüyorsa yok say
  var liste = hepsi().filter(function (c) {
    if (kap && !(dom(kap) && dom(c) && dom(kap).contains(dom(c)))) return false;
    if (s.tur && !turMu(c, s.tur)) return false;
    if (s.etiket && !new RegExp(s.etiket).test(kat(etiketi(c)))) return false;
    if (s.simge && !new RegExp(s.simge).test(kat(c.iconCls))) return false;
    if (s.icerik) {
      var metinler = depoKayitlari(c).map(function (r) { return kat(gorunenMetin(c, r)); });
      return s.icerik.every(function (d) { var desen = new RegExp(d); return metinler.some(function (m) { return desen.test(m); }); });
    }
    return true;
  });
  var gorunenler = liste.filter(function (c) { return c.rendered && gorunur(dom(c)); });
  return gorunenler.length ? gorunenler : liste;
}

// Seçenekleri sırayla dener; TAM BİR bileşen veren ilk seçenek kazanır. `yakin`: o kimlikli alanın en yakın üst kabından başlayıp
// dışa doğru arar (aynı bölümdeki düğme). `icinde`: yalnız verilen kabın (tablonun) içinde. `bolum`: verilen kabın kendisinden başlayıp
// dışa doğru — aday bulunan İLK katta tek aday varsa o (tablonun bölümündeki düğme; 13.12.2026: iade tablosunun "Satır Ekle"si tablonun
// dışındaydı). `kacinci`: birden çok aday varsa sayfadaki sırayla n'inci (zayıf kanıt — "kontrol edin"). Kaç aday çıktığı da döner (tanılama).
function coz(secenekler, icKap) {
  var denenen = [];
  for (var i = 0; i < (secenekler || []).length; i++) {
    var s = secenekler[i], e;
    if (s.yakin || s.bolum) {
      var kap = s.bolum ? icKap : E.getCmp(s.yakin); kap = s.bolum ? kap : kap && kap.ownerCt; e = [];
      while (kap && !e.length) { e = eslesenler(s, kap); kap = kap.ownerCt; }
    } else { e = eslesenler(s, s.icinde ? icKap : null); }
    denenen.push({ secenek: i, sayi: e.length });
    if (s.kacinci != null && e.length > s.kacinci) {
      e.sort(function (a, b) { return dom(a) && dom(b) && (dom(a).compareDocumentPosition(dom(b)) & 4) ? -1 : 1; });
      return { c: e[s.kacinci], secenek: i, zayif: true, denenen: denenen };
    }
    if (e.length === 1) return { c: e[0], secenek: i, zayif: !!s.zayif, denenen: denenen };
  }
  return { c: null, denenen: denenen };
}
function bulunamadi(b) { return hata(b.denenen.some(function (d) { return d.sayi > 1; }) ? 'alan_belirsiz' : 'alan_bulunamadi', { denenen: b.denenen }); }

// Alanı görünür kılar: üstündeki kapalı bölüm açılır, sekmesi öne alınır, gizli penceresi gösterilir (belgede "İade fatura bilgileri
// bölümünü aç" adımı). Yalnız hedef alanın KENDİ üst zinciri — başka hiçbir şey açılmaz.
function ac(c) {
  var zincir = [], p = c;
  while (p) { zincir.unshift(p); p = p.ownerCt; }
  zincir.forEach(function (x) {
    try {
      var ust = x.ownerCt;
      if (ust && ust.setActiveTab && ust.getActiveTab && ust.getActiveTab() !== x) ust.setActiveTab(x);
      if (x.collapsed && x.expand) x.expand(false);
      if (x.hidden && turMu(x, 'pencere') && x.show) x.show();
    } catch (e) { /* açılamayan üst: alan görünmez kalır, yazma adımı bunu söyler */ }
  });
  try { if (dom(c) && dom(c).scrollIntoView) dom(c).scrollIntoView({ block: 'center' }); } catch (e) { /* kaydırma şart değil */ }
}

// Alana girme ve alandan çıkma: portal "değişti" olayını alandan çıkarken üretir (VKN yazılınca firma bilgisini getirmesi gibi).
// Liste alanlarında çıkış ExtJS'te ayrı bir işlevdir (triggerBlur); pencere arkadaysa tarayıcı odak olayı üretmeyebilir, o zaman
// bileşenin kendi işlevi çağrılır.
function odakla(f) {
  try { dom(f).focus(); } catch (e) { /* odaklanamayan alan: aşağıdaki çağrı yeter */ }
  if (!f.hasFocus && f.onFocus) { try { f.onFocus(); } catch (e) { /* salt okunur alan */ } }
}
function birak(f) {
  try {
    if (f.triggerBlur) { f.triggerBlur(); return; }
    if (dom(f) && document.activeElement === dom(f)) dom(f).blur();
    if (f.hasFocus && f.onBlur) f.onBlur();
  } catch (e) { /* çıkış olayı üretilemedi: değer yine yazıldı, geri okuma bunu gösterir */ }
}

// Portal sunucusuna giden istek ya da "Yükleniyor…" perdesi var mı.
function mesgul() {
  try {
    if (E.Ajax && E.Ajax.isLoading && E.Ajax.isLoading()) return true;
    if (E.net && E.net.DirectEvent && E.net.DirectEvent.isLoading && E.net.DirectEvent.isLoading()) return true;
  } catch (e) { /* sayılamadı: perdeye bakılır */ }
  var perdeler = document.querySelectorAll('.x-mask-loading, .ext-el-mask-msg, .ext-el-mask');
  for (var i = 0; i < perdeler.length; i++) { if (gorunur(perdeler[i])) return true; }
  return false;
}
async function sakin(sure) {
  var bitis = Date.now() + (sure || 20000), art = 0;
  while (Date.now() < bitis) {
    art = mesgul() ? 0 : art + 1;
    if (art >= 3) return true;
    await bekle(100);
  }
  return false;
}

// Portalın açtığı uyarı kutusu ya da önde duran başka bir pencere: varsa Parity yazmayı keser, kutuyu insan okur ve kapatır.
// Hedef alanın KENDİ penceresi (alan o pencerenin içindeyse) engel sayılmaz.
function uyari(hedef) {
  try {
    var mb = E.MessageBox;
    if (mb && mb.isVisible && mb.isVisible()) {
      var d = mb.getDialog();
      return { baslik: kisa(d && d.title, 80), metin: kisa(d && d.body && d.body.dom ? d.body.dom.innerText : '', 300) };
    }
    var acik = null;
    if (E.WindowMgr && E.WindowMgr.each) {
      E.WindowMgr.each(function (w) {
        var icinde = hedef && dom(w) && dom(hedef) && dom(w).contains(dom(hedef));
        if (!acik && !icinde && w.modal && w.isVisible && w.isVisible()) acik = w;
      });
    }
    if (acik) return { baslik: kisa(acik.title, 80), metin: '' };
  } catch (e) { /* okunamadı: uyarı yok sayılır, yazılan değer yine geri okunur */ }
  return null;
}

function metinle(v) {
  if (v == null) return '';
  if (v instanceof Date) return isNaN(v.getTime()) ? '' : v.getFullYear() + '-' + ('0' + (v.getMonth() + 1)).slice(-2) + '-' + ('0' + v.getDate()).slice(-2);
  return String(v);
}
// Değeri alanın kendi türüne göre yazar: tarih alanına tarih, sayı alanına sayı (ondalık ayracını ve biçimi alan kendisi bilir —
// Parity biçim tahmin etmez). Düz yazı alanına tarih gün.ay.yıl, sayı noktalı yazılır (portalın kur alanı noktalı).
function yazDeger(f, tur, deger) {
  if (tur === 'tarih') {
    var p = String(deger).split('-');
    f.setValue(turMu(f, 'tarih') ? new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2])) : p[2] + '.' + p[1] + '.' + p[0]);
  } else if (tur === 'sayi') {
    f.setValue(turMu(f, 'sayi') ? Number(deger) : String(deger));
  } else { f.setValue(String(deger)); }
}
function alanDurumu(f) {
  var gecersiz = '';
  try { if (f.isValid && !f.isValid(true)) gecersiz = kisa(f.getActiveError ? f.getActiveError() : f.activeError, 120) || 'gecersiz'; } catch (e) { /* denetlenemedi */ }
  return { okunan: metinle(f.getValue ? f.getValue() : ''), ham: kisa(f.getRawValue ? f.getRawValue() : '', 120), etiket: kisa(etiketi(f), 60),
    kapali: !!(f.disabled || f.readOnly), gecersiz: gecersiz, hassasiyet: f.decimalPrecision == null ? null : f.decimalPrecision };
}

// Listede kayıt arama: kademeler sırayla; eşleşme veren İLK kademe karar verir (tek kayıt → o; birden çok → belirsiz, seçilmez).
// Kademe: {nerede: 'deger' | 'gorunen' | 'herhangi', duzen}. 'deger' listenin sakladığı kod, 'gorunen' ekranda yazan, 'herhangi' kaydın her alanı.
function kayitBul(c, ara) {
  var kayitlar = depoKayitlari(c);
  var ornek = function (liste) { return liste.slice(0, 8).map(function (r) { return kisa(gorunenMetin(c, r)); }); };
  for (var i = 0; i < ara.length; i++) {
    var k = ara[i], desen = new RegExp(k.duzen);
    var e = kayitlar.filter(function (r) {
      if (k.nerede === 'deger') return desen.test(kat(r.data[c.valueField || c.displayField]));
      if (k.nerede === 'gorunen') return desen.test(kat(gorunenMetin(c, r)));
      return Object.keys(r.data).some(function (a) { return desen.test(kat(r.data[a])); });
    });
    if (e.length === 1) return { kayit: e[0], kademe: i };
    if (e.length > 1) return { belirsiz: e.length, kademe: i, ornek: ornek(e) };
  }
  return { yok: true, sayi: kayitlar.length, ornek: ornek(kayitlar) };
}
// Listeyi portalın kendi sorgusuyla yükletir ve yüklenmesini bekler (sunucudan gelen listede "yüklendi" olayı; yerel listede hemen).
function sorgula(c, sorgu, sure) {
  return new Promise(function (coz_) {
    var d = c.store, bitti = false, zamanlayici = null, uzak = c.mode !== 'local' && d && d.on;
    var son = function () { if (bitti) return; bitti = true; clearTimeout(zamanlayici); setTimeout(coz_, 30); };
    if (uzak) { try { d.on('load', son, null, { single: true }); d.on('exception', son, null, { single: true }); } catch (e) { /* olay yok: süreyle */ } }
    try { if (c.doQuery) { c.lastQuery = null; c.doQuery(sorgu, true); } } catch (e) { /* sorgu yok: eldeki kayıtlar */ }
    zamanlayici = setTimeout(son, uzak ? sure : 60);
  });
}
// Liste boşsa (ya da aranan yoksa) yükletir: önce eldeki kayıtlar, sonra verilen sorgular sırayla; boş listede en sonda "hepsi".
async function secenekAra(c, ara, sorgular, sure) {
  var sonuc = kayitBul(c, ara), sirada = (sorgular || []).slice();
  if (sonuc.yok && !sonuc.sayi && sirada.indexOf('') < 0) sirada.push('');
  while (sonuc.yok && sirada.length) {
    var s = sirada.shift();
    await sorgula(c, s === '' ? (c.allQuery || '') : s, sure || 8000);
    sonuc = kayitBul(c, ara);
  }
  try { if (c.collapse) c.collapse(); } catch (e) { /* liste açık değildi */ }
  return sonuc;
}
function secilenDeger(c, kayit) { return metinle(kayit.data[c.valueField || c.displayField]); }
function kayitSec(c, kayit) {
  var sira = c.store.indexOf ? c.store.indexOf(kayit) : -1;
  if (c.onSelect) c.onSelect(kayit, sira);
  else { c.setValue(kayit.data[c.valueField || c.displayField]); c.fireEvent('select', c, kayit, sira); }
}

function tikla(hedef) {
  var d = hedef.btnEl && hedef.btnEl.dom ? hedef.btnEl.dom : (dom(hedef) || hedef);
  ['mousedown', 'mouseup', 'click'].forEach(function (ad) {
    d.dispatchEvent(new MouseEvent(ad, { bubbles: true, cancelable: true, view: window, button: 0, detail: 1 }));
  });
}

KOMUT.yokla = function (a) {
  if (!E || !E.ComponentMgr || !E.getCmp) return { tamam: true, ext: null, form: false };
  return { tamam: true, ext: kisa(E.version || '?', 20), form: !!E.getCmp(a.kimlik), gorunur: gorunur(dom(E.getCmp(a.kimlik))) };
};
KOMUT.sakin = async function (a) { return { tamam: true, sakin: await sakin(a.sure), pencere: uyari(E.getCmp(a.form)) }; };
KOMUT.oku = function (a) {
  var b = coz(a.bul);
  return b.c ? Object.assign({ tamam: true, zayif: !!b.zayif }, alanDurumu(b.c)) : bulunamadi(b);
};
KOMUT.yaz = function (a) {
  var b = coz(a.bul); if (!b.c) return bulunamadi(b);
  var f = b.c, u = uyari(f); if (u) return hata('pencere', u);
  ac(f);
  if (!(f.rendered && gorunur(dom(f)))) return hata('alan_gorunmuyor', { etiket: kisa(etiketi(f)) });
  // Kilitli alana yazılmaz; o anki değeri döner (kapali: true). Değer zaten doğruysa sorun yok — kararı Parity verir (doldurucu.py).
  if (!(f.disabled || f.readOnly)) { odakla(f); yazDeger(f, a.tur, a.deger); birak(f); }
  return Object.assign({ tamam: true, zayif: !!b.zayif }, alanDurumu(f));
};
KOMUT.sec = async function (a) {
  var b = coz(a.bul); if (!b.c) return bulunamadi(b);
  var c = b.c, u = uyari(c); if (u) return hata('pencere', u);
  ac(c);
  if (!(c.rendered && gorunur(dom(c)))) return hata('alan_gorunmuyor', { etiket: kisa(etiketi(c)) });
  var s = await secenekAra(c, a.ara, a.sorgular, a.sure);
  if (!s.kayit) return hata(s.belirsiz ? 'secenek_belirsiz' : 'secenek_yok', { sayi: s.belirsiz || s.sayi, ornek: s.ornek, etiket: kisa(etiketi(c)) });
  if (!(c.disabled || c.readOnly)) { odakla(c); kayitSec(c, s.kayit); birak(c); }  // kilitli listede seçim yapılmaz; o anki değeri döner
  return Object.assign({ tamam: true, zayif: !!b.zayif, kademe: s.kademe, gorunen: kisa(gorunenMetin(c, s.kayit), 120), secilen: secilenDeger(c, s.kayit) }, alanDurumu(c));
};
KOMUT.ac = function (a) {
  var b = coz(a.bul); if (!b.c) return bulunamadi(b);
  ac(b.c);
  return { tamam: true, gorunur: gorunur(dom(b.c)) };
};
KOMUT.tikla = function (a) {
  var b = coz(a.bul); if (!b.c) return bulunamadi(b);
  var u = uyari(b.c); if (u) return hata('pencere', u);
  if (b.c.disabled) return hata('dugme_kapali', { etiket: kisa(etiketi(b.c)) });
  ac(b.c); tikla(b.c);
  return { tamam: true, zayif: !!b.zayif, etiket: kisa(etiketi(b.c)) };
};
function parityCalistir(komut, arg) {
  var is = KOMUT[komut];
  if (!is) return hata('komut_yok', { komut: komut });
  if (['yokla', 'ana_dugme', 'ana_harita', 'sekme_kapat'].indexOf(komut) < 0 && (!E || !E.ComponentMgr || !E.getCmp)) return hata('ext_yok');
  var yakala = function (e) { return hata('betik_hatasi', { mesaj: kisa(e && e.message ? e.message : e, 300) }); };
  try { return Promise.resolve(is(arg || {})).catch(yakala); } catch (e) { return yakala(e); }
}
