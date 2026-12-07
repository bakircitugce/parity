// Parity → portal sayfası yardımcı betiği (T-220), 2/3: mal ve hizmet satırları tablosu (yardimci.js'in devamı; aynı kapalı işlevde).
//
// Tablo, portalın KENDİ düzenleme yoluyla doldurulur: hücrenin düzenleyicisi açılır (çift tıklamanın yaptığı iş), değer düzenleyiciye
// yazılır ya da listesinden seçilir, düzenleme tamamlanır. Böylece portal satırı elle girilmiş gibi görür: tutar ve vergi hesapları,
// denetimler ve "değişti" olayları çalışır. Kayda doğrudan yazılmaz.
// - Tablo, sütun başlıklarıyla bulunur; sütun önce başlığı VE kayıttaki sırasıyla (ikisi birden), sonra yalnız başlığıyla, en son
//   yalnız sırasıyla aranır. Yalnız sırayla bulunan sütun "zayıf" işaretlenir: Parity o hücreyi "kontrol edin" diye gösterir.
// - Yeni satır, "Satır ekle" düğmesine basılıp depoya giren YENİ kayıttan tanınır; sonraki hücreler o kaydın kimliğiyle bulunur
//   (satır numarası kayarsa yanlış satıra yazılmasın).
// - Muafiyet (351) listeden KODLA seçilir: önce listenin sakladığı kod, sonra kaydın herhangi bir alanı, sonra yazının içindeki sayı.
// - Her hücreden sonra kayıttaki değer ve hücrede görünen yazı geri okunur; hangi sütuna yazıldığı (başlığı) da döner.
// - Bir satırda aynı sütuna iki adım yazamaz (`kullanilan`): ikinci adım `kolon_kullanildi` ile reddedilir — yanlış bulunan sütun,
//   önceki adımın yazdığını sessizce ezmesin (07.12.2026: mal / hizmet adı, kod sütununa yazılmıştı).

function basliklar(g) {
  var cm = g.getColumnModel(), liste = [];
  for (var k = 0; k < cm.getColumnCount(); k++) liste.push(kat(cm.getColumnHeader(k)));
  return liste;
}
// Seçenek: {basliklar: [desen…]} (hepsi bir sütun başlığında geçmeli) ve/ya {enAz: sütun sayısı}. `duz`: yerinde yazılamayan (düz) tablo da sayılır.
function izgaraBul(secenekler, duz) {
  var adaylar = hepsi().filter(function (c) { return (duz || turMu(c, 'izgara')) && c.getColumnModel && c.getStore; });
  var gorunenler = adaylar.filter(function (c) { return c.rendered && gorunur(dom(c)); });
  if (gorunenler.length) adaylar = gorunenler;
  var denenen = [];
  for (var i = 0; i < (secenekler || []).length; i++) {
    var s = secenekler[i];
    var e = adaylar.filter(function (g) {
      var b = basliklar(g);
      if (s.enAz && b.length < s.enAz) return false;
      return (s.basliklar || []).every(function (d) { var desen = new RegExp(d); return b.some(function (x) { return desen.test(x); }); });
    });
    denenen.push({ secenek: i, sayi: e.length });
    if (e.length === 1) return { c: e[0], secenek: i, denenen: denenen };
  }
  return { c: null, denenen: denenen };
}
function izgaraYok(g) { return hata(g.denenen.some(function (d) { return d.sayi > 1; }) ? 'izgara_belirsiz' : 'izgara_bulunamadi', { denenen: g.denenen }); }

// Seçenek: {sira} (sütunun kimliği / sırası), {baslik} (desen), {duzenlenebilir: n} (görünen, yazılabilir sütunların n'incisi) — birlikte de.
function kolonBul(g, secenekler) {
  var cm = g.getColumnModel(), n = cm.getColumnCount(), denenen = [], yazilabilir = [], k;
  for (k = 0; k < n; k++) { if (!cm.isHidden(k) && cm.isCellEditable(k, 0)) yazilabilir.push(k); }
  for (var i = 0; i < (secenekler || []).length; i++) {
    var s = secenekler[i], e = [];
    for (k = 0; k < n; k++) {
      if (s.sira != null) { var hedef = cm.getIndexById(s.sira); if (k !== (hedef < 0 ? s.sira : hedef)) continue; }
      if (s.duzenlenebilir != null && yazilabilir[s.duzenlenebilir] !== k) continue;
      if (s.baslik && !new RegExp(s.baslik).test(kat(cm.getColumnHeader(k)))) continue;
      e.push(k);
    }
    denenen.push({ secenek: i, sayi: e.length });
    if (e.length === 1) return { k: e[0], secenek: i, zayif: !!s.zayif, denenen: denenen };
  }
  return { k: -1, denenen: denenen };
}
function hucreMetni(g, satir, k) {
  try { var h = g.getView().getCell(satir, k); return kisa(String(h ? (h.innerText || h.textContent || '') : '').replace(/\s+/g, ' ').trim(), 120); } catch (e) { return ''; }
}

KOMUT.izgara = function (a) {
  var g = izgaraBul(a.izgara); if (!g.c) return izgaraYok(g);
  return { tamam: true, satir: g.c.getStore().getCount(), sutun: g.c.getColumnModel().getColumnCount(), secenek: g.secenek };
};

KOMUT.satir_ekle = async function (a) {
  var g = izgaraBul(a.izgara); if (!g.c) return izgaraYok(g);
  var grid = g.c, u = uyari(grid); if (u) return hata('pencere', u);
  var depo = grid.getStore(), once = depo.data.items.map(function (r) { return r.id; });
  ac(grid);
  var b = coz(a.dugme, grid);
  if (!b.c) return hata(b.denenen.some(function (d) { return d.sayi > 1; }) ? 'dugme_belirsiz' : 'dugme_bulunamadi', { denenen: b.denenen });
  if (b.c.disabled) return hata('dugme_kapali', { etiket: kisa(etiketi(b.c)) });
  try { grid.stopEditing(); } catch (e) { /* açık düzenleme yoktu */ }
  tikla(b.c);
  var bitis = Date.now() + (a.sure || 8000), yeni = [];
  while (Date.now() < bitis && !yeni.length) {
    await bekle(100);
    yeni = depo.data.items.filter(function (r) { return once.indexOf(r.id) < 0; });
  }
  if (yeni.length !== 1) return hata(yeni.length ? 'satir_fazla' : 'satir_eklenmedi', { sayi: yeni.length, dugme: kisa(etiketi(b.c)) });
  await bekle(250);  // portal yeni satırda kendiliğinden bir hücre açıyorsa o iş bitsin (araya girip değeri kaybetmeyelim)
  await sakin(a.sure);
  return { tamam: true, kayit: yeni[0].id, satir: depo.indexOf(yeni[0]), toplam: depo.getCount(), zayif: !!b.zayif, dugme: kisa(etiketi(b.c)) };
};

// Bir hücreyi yazar (tur: metin · sayi · oran · secim) ya da yalnız okur (yalnizOku). `oran`: düzenleyici listeyse listeden, değilse sayı.
KOMUT.hucre = async function (a) {
  var g = izgaraBul(a.izgara); if (!g.c) return izgaraYok(g);
  var grid = g.c, u = uyari(grid); if (u) return hata('pencere', u);
  var depo = grid.getStore(), cm = grid.getColumnModel(), satir = depo.indexOfId(a.kayit);
  if (satir < 0) return hata('satir_yok');
  var kb = kolonBul(grid, a.kolon);
  if (kb.k < 0) return hata(kb.denenen.some(function (d) { return d.sayi > 1; }) ? 'kolon_belirsiz' : 'kolon_bulunamadi', { denenen: kb.denenen });
  var k = kb.k, alan = cm.getDataIndex(k), bilgi = { baslik: kisa(kat(cm.getColumnHeader(k))), sira: k, zayif: !!kb.zayif, secenek: kb.secenek,
    yer: kisa(String(cm.getColumnHeader(k) || '').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim(), 60) };
  if (a.yalnizOku) return Object.assign({ tamam: true, okunan: metinle(depo.getAt(satir).get(alan)), hucre: hucreMetni(grid, satir, k) }, bilgi);
  if ((a.kullanilan || []).indexOf(k) >= 0) return hata('kolon_kullanildi', bilgi);
  if (!cm.isCellEditable(k, satir)) return hata('hucre_kapali', bilgi);

  var ed = null, f = null, ek = {};
  var duzenlemeyiAc = async function () {  // portal o anda başka hücreyi açtıysa bir kez daha denenir
    for (var deneme = 0; deneme < 2; deneme++) {
      satir = depo.indexOfId(a.kayit);
      grid.stopEditing(); grid.startEditing(satir, k);
      var bitis = Date.now() + 600;  // ExtJS'in eski sürümleri düzenleyiciyi kısa bir gecikmeyle açar: hemen yoksa beklenir
      while (Date.now() < bitis && !(grid.activeEditor && grid.activeEditor.field && grid.activeEditor.editing)) await bekle(20);
      ed = grid.activeEditor;
      if (!ed || !ed.field) continue;
      await bekle(40);
      if (grid.activeEditor === ed && (ed.row == null || ed.row === satir) && (ed.col == null || ed.col === k)) return ed.field;
    }
    return null;
  };
  f = await duzenlemeyiAc();
  if (!f) return hata('duzenleyici_yok', bilgi);
  try {
    if (a.tur === 'secim' || (a.tur === 'oran' && turMu(f, 'combo'))) {
      var s = await secenekAra(f, a.ara, a.sorgular, a.sure);
      if (!s.kayit) {
        grid.stopEditing(true);
        return hata(s.belirsiz ? 'secenek_belirsiz' : 'secenek_yok', Object.assign({ sayi: s.belirsiz || s.sayi, ornek: s.ornek }, bilgi));
      }
      if (grid.activeEditor !== ed) { f = await duzenlemeyiAc(); if (!f) return hata('duzenleyici_yok', bilgi); }  // liste yüklenirken kapandıysa
      kayitSec(f, s.kayit);
      ek = { kademe: s.kademe, gorunen: kisa(gorunenMetin(f, s.kayit), 120), secilen: secilenDeger(f, s.kayit) };
    } else { yazDeger(f, a.tur === 'oran' ? 'sayi' : a.tur, a.deger); }
    ek.gecersiz = alanDurumu(f).gecersiz;
  } catch (e) {
    try { grid.stopEditing(true); } catch (e2) { /* düzenleme zaten kapalı */ }
    throw e;
  }
  grid.stopEditing();
  await bekle(60);
  await sakin(a.sure);  // hücre değişince portal sunucuya soruyorsa (hesap) bitmesini bekle
  var kayit = depo.getById(a.kayit);
  if (!kayit) return hata('satir_yok', bilgi);
  return Object.assign({ tamam: true, okunan: metinle(kayit.get(alan)), hucre: hucreMetni(grid, depo.indexOf(kayit), k) }, bilgi, ek);
};

// "Ekle"den sonra doğrulama: değer (asıl fatura numarası) sayfadaki bir listenin kayıtlarına girdi mi.
KOMUT.depoda_ara = function (a) {
  var aranan = kat(a.deger), sayi = 0;
  hepsi().forEach(function (c) {
    if (!c.getColumnModel || !c.store) return;
    depoKayitlari(c).forEach(function (r) { if (Object.keys(r.data).some(function (x) { return kat(r.data[x]) === aranan; })) sayi++; });
  });
  return { tamam: true, sayi: sayi };
};
