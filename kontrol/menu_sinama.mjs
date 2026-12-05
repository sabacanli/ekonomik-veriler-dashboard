#!/usr/bin/env node
// Menü ↔ sayfalar ↔ ana sayfa kartları tutarlılık sınaması (anahtarsız, ağsız, tarayıcısız).
//
//   node kontrol/menu_sinama.mjs          (çıkış kodu 0 = tamam, 1 = sorun var)
//
// Neden var: menü, sayfalar eklendikçe düz ve karışık bir listeye dönmüştü (kullanıcı uyarısı, 04.12.2026). Menü artık
// konu gruplarına ayrılı (site/assets/app.js → NAV) ve ana sayfa kartları aynı sırayı NAV'dan okuyor (site/index.html).
// Yeni sayfa ya da yeni ana sayfa kartı eklendiğinde bu sınama, yerine konmamış olanı yakalar.
//
// Denetlenenler
//   1. site/*.html içindeki her sayfa menüde TAM BİR KEZ geçer (abonelik sayfası alttaki düğmedir: ABONE).
//   2. Menüdeki her bağlantının dosyası vardır.
//   3. Ana Sayfa dışındaki her girdi bir bölüm başlığının (GÜNDEM / VERİLER / ARAÇLAR) altındadır; başlıksız düz liste yok.
//   4. Ana sayfadaki her bölüm kabı ([data-bolum]) menüdeki bir başlığa karşılık gelir; her menü başlığının kabı vardır.
//   5. Ana sayfa betiği data/home.json kartlarının hepsini, tam bir kez ve menü sırasıyla yerleştirir.
//   6. Menüde olmayan sayfaya giden ya da bağlantısız kart kaybolmaz ("Diğer" başlığına düşer); veri gelmezse hata kartı çıkar.
//   7. Uzun adlar uyarı verir (alt satırda ~29 harften uzunu iki satıra taşabilir — tarayıcıda ölç).
//   8. Analiz Yazıları kartı home.json'da DEĞİLDİR (orada olursa bülten her yeni yazıyı "yeni açıklanan veri" sayar);
//      ana sayfa onu yazı dizininden (data/analiz.json) kurar: son GÖRÜNÜR yazı (deneme ve saati gelmemiş yazı gösterilmez),
//      menüdeki yerinde, zararlı etiketler ayıklanmış, uzun spot kısaltılmış; dizin yoksa ya da bozuksa kart çıkmaz, sayfa bozulmaz.
//   9. Haftanın Veri Özeti kartı da home.json'da DEĞİLDİR (cümlesi her yeni veride değişir; bülten onu her gün ikinci kez listelerdi);
//      ana sayfa onu sayfanın paketindeki (data/haftalik.json) özet cümlesinden kurar: menüdeki yerinde, <b> dışındaki etiketler
//      ayıklanmış; paket yoksa, bozuksa ya da özet boşsa kart çıkmaz, öbür kartlar eksilmez.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const KOK = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SITE = path.join(KOK, "site");
const oku = d => fs.readFileSync(path.join(SITE, d), "utf8");

const sorunlar = [], uyarilar = [];
let sayac = 0;
const sina = (kosul, ileti) => { sayac++; if (!kosul) sorunlar.push(ileti); };

// ── NAV ve ABONE'yi app.js'ten al (dosyanın geri kalanı tarayıcı ister; yalnız iki tanım çalıştırılır) ──
const app = oku("assets/app.js");
function tanim(ad, ac, kapa) {
  const a = app.indexOf("const " + ad + " = " + ac);
  if (a < 0) throw new Error(ad + " bulunamadı");
  const b = app.indexOf("\n" + kapa + ";", a);
  return vm.runInNewContext("(" + app.slice(a + ("const " + ad + " = ").length, b + 1 + kapa.length) + ")");
}
const NAV = tanim("NAV", "[", "]");
const ABONE = vm.runInNewContext("(" + app.match(/const ABONE = (\{[^}]*\})/)[1] + ")");

// ── 1–3: menü ↔ dosyalar ──
const girdiler = [];       // {href, label, bolum, grup}
let bolum = null;
for (const n of NAV) {
  if (n.head) { bolum = n.head; continue; }
  if (n.group) {
    sina(bolum !== null, `"${n.group}" grubu bir bölüm başlığının altında değil`);
    sina(Array.isArray(n.items) && n.items.length > 0, `"${n.group}" grubu boş`);
    if (n.group.length > 26) uyarilar.push(`grup adı uzun (${n.group.length} harf): ${n.group}`);
    for (const i of n.items || []) {
      girdiler.push({ href: i.href, label: i.label, bolum, grup: n.group });
      if (i.label.length > 29) uyarilar.push(`alt satır adı uzun (${i.label.length} harf): ${i.label}`);
    }
  } else if (n.href) {
    girdiler.push({ href: n.href, label: n.label, bolum, grup: null });
    sina(bolum !== null || n.href === "index.html", `"${n.label}" başlıksız düz listede duruyor (bir bölüme ya da gruba konmalı)`);
  } else {
    sina(false, "tanınmayan menü girdisi: " + JSON.stringify(n));
  }
}
const menude = girdiler.map(g => g.href).concat(ABONE.href);
const dosyalar = fs.readdirSync(SITE).filter(d => d.endsWith(".html")).sort();
for (const d of dosyalar) {
  const kac = menude.filter(h => h === d).length;
  sina(kac === 1, kac === 0 ? `${d} menüde yok` : `${d} menüde ${kac} kez geçiyor`);
}
for (const h of menude) sina(dosyalar.includes(h), `menüdeki ${h} dosyası yok`);

// ── 4–6: ana sayfa ──
const index = oku("index.html");
const kaplar = [...index.matchAll(/<div data-bolum="([^"]+)"/g)].map(m => m[1]);   // yalnız HTML öğeleri (betikteki seçici değil)
const basliklar = NAV.filter(n => n.head).map(n => n.head);
for (const b of basliklar) sina(kaplar.includes(b), `ana sayfada "${b}" bölümünün kabı yok`);
for (const k of kaplar) sina(basliklar.includes(k), `ana sayfadaki "${k}" kabının menüde karşılığı yok`);

const betik = [...index.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(b => b.includes("data/home.json"));
sina(!!betik, "ana sayfada kart betiği bulunamadı");

async function calistir(kartlar, analiz, haftalik) {       // kartlar: dizi → home.json yanıtı; null → yükleme hatası · analiz: yazı dizini; verilmezse dizin yüklenemez · haftalik: haftalık paket; verilmezse yüklenemez
  const ogeler = {};
  const oge = () => ({ innerHTML: "", textContent: "", style: {}, appendChild() {}, insertAdjacentHTML(_, h) { this.innerHTML += h; } });
  const document = {
    getElementById: id => (ogeler["#" + id] ||= oge()),
    createElement: () => oge(),
    querySelector: s => { const m = s.match(/^\[data-bolum="(.+)"\]$/); return m && kaplar.includes(m[1]) ? (ogeler[m[1]] ||= oge()) : null; },
  };
  const getJSON = async yol => {
    if (yol.includes("home.json")) { if (kartlar === null) throw new Error("sınama: yüklenemedi"); return { updated: "", cards: kartlar }; }
    if (yol.includes("analiz.json")) { if (analiz === undefined) throw new Error("sınama: dizin yok"); return analiz; }
    if (yol.includes("haftalik.json")) { if (haftalik === undefined) throw new Error("sınama: haftalık paket yok"); return haftalik; }
    return { ozet: [] };
  };
  vm.runInNewContext(betik, { NAV, getJSON, document, console });
  await new Promise(r => setTimeout(r, 30));
  return ogeler;
}
const baglantilar = html => [...html.matchAll(/<(?:a class="card" href="([^"]+)"|div class="card")>/g)].map(m => m[1] || null);

if (betik) {
  const kartlar = JSON.parse(oku("data/home.json")).cards;
  const sirasi = h => { const i = girdiler.findIndex(g => g.href === h); return i < 0 ? 1e9 : i; };

  // 5) gerçek kartlar
  let o = await calistir(kartlar);
  const yerlesen = kaplar.flatMap(k => baglantilar((o[k] || {}).innerHTML || ""));
  const beklenen = kartlar.map(k => k.link).sort((a, b) => sirasi(a) - sirasi(b));
  sina(yerlesen.length === kartlar.length, `ana sayfa: ${kartlar.length} karttan ${yerlesen.length} tanesi yerleşti`);
  sina(JSON.stringify(yerlesen) === JSON.stringify(beklenen), "ana sayfa: kart sırası menü sırasıyla aynı değil\n      beklenen: " + beklenen.join(", ") + "\n      çıkan:    " + yerlesen.join(", "));
  for (const k of kartlar) sina(menude.includes(k.link), `ana sayfa kartı "${k.title}" menüde olmayan bir sayfaya gidiyor (${k.link}) — "Diğer" başlığına düşer`);
  // her kart, menüdeki bölümünün kabında ve grubunun başlığı altında mı
  for (const g of girdiler) {
    if (!kartlar.some(k => k.link === g.href)) continue;
    const html = (o[g.bolum] || {}).innerHTML || "";
    const yer = html.indexOf(`href="${g.href}"`);
    sina(yer >= 0, `${g.href} kartı "${g.bolum}" bölümünde değil`);
    if (yer >= 0) {
      const once = [...html.slice(0, yer).matchAll(/<h3 class="grup-baslik">([^<]*)<\/h3>/g)].map(m => m[1]).pop() || null;
      sina(once === g.grup, `${g.href} kartı "${g.grup || "bölümün üstü"}" yerine "${once || "bölümün üstü"}" altında`);
    }
  }
  sina(!Object.values(o).some(e => e.innerHTML.includes(">Diğer<")), 'ana sayfa: gerçek kartlarda "Diğer" başlığı çıkmamalı');

  // 6) menüde olmayan + bağlantısız kart kaybolmaz
  const fazla = kartlar.concat({ icon: "•", title: "Sınama A", html: "x", link: "olmayan-sayfa.html" }, { icon: "•", title: "Sınama B", html: "y", link: null });
  o = await calistir(fazla);
  const hepsi = kaplar.map(k => (o[k] || {}).innerHTML || "").join("");
  sina(baglantilar(hepsi).length === fazla.length, `menüde olmayan kartlar kayboluyor (${baglantilar(hepsi).length}/${fazla.length})`);
  sina(hepsi.includes(">Diğer<") && hepsi.includes("Sınama A") && hepsi.includes("Sınama B"), 'menüde olmayan kartlar "Diğer" başlığına düşmüyor');

  // veri gelmezse
  o = await calistir(null);
  sina(Object.values(o).some(e => e.innerHTML.includes("Veri yüklenemedi")), "veri gelmeyince hata kartı çıkmıyor");
  o = await calistir(null, { yazilar: [] });
  sina(Object.values(o).some(e => e.innerHTML.includes("Veri yüklenemedi")), "veri gelmeyince (yazı dizini varken) hata kartı çıkmıyor");

  // 8) Analiz Yazıları kartı
  const AH = "analiz.html";
  sina(!kartlar.some(k => k.link === AH), "home.json'da analiz.html kartı var — bu kart ana sayfada yazı dizininden kurulur; home.json'a girerse bülten her yeni yazıyı 'yeni açıklanan veri' sayar");
  sina(girdiler.some(g => g.href === AH && g.bolum === "GÜNDEM" && g.grup === null), "analiz.html menüde GÜNDEM bölümünün üst düzeyinde değil (kartın yeri oradan gelir)");
  const tumu = o => kaplar.map(k => (o[k] || {}).innerHTML || "").join("");
  const akart = o => { const m = tumu(o).match(/<a class="card" href="analiz\.html">([\s\S]*?)<span class="go">/); return m ? m[1] : null; };
  const yz = (id, ek) => Object.assign({ id, tur: "analiz", tur_ad: "Haftanın Analizi", tarih: id.slice(0, 10), baslik: "Başlık " + id, spot: "Spot " + id + "." }, ek);
  const GECMIS = "2020-01-06T12:00:00+03:00", GELECEK = "2999-01-04T12:00:00+03:00";
  const yok = async (ad, dizin) => {
    const o = await calistir(kartlar, dizin);
    sina(akart(o) === null, `analiz kartı: ${ad} — kart çıkmamalıydı`);
    sina(baglantilar(tumu(o)).length === kartlar.length, `analiz kartı: ${ad} — öbür kartlar eksik yerleşti (${baglantilar(tumu(o)).length}/${kartlar.length})`);
  };

  // a) yayındaki gerçek dizin: kart, analiz.html sayfasının açılışta gösterdiği yazıyı tanıtır ve menüdeki yerinde durur
  const dizin = JSON.parse(oku("data/analiz.json"));
  const gorunen = dizin.yazilar.filter(y => !y.deneme && (!y.yayin || new Date(y.yayin) <= new Date()));
  o = await calistir(kartlar, dizin);
  const beklenenA = kartlar.map(k => k.link).concat(gorunen.length ? [AH] : []).sort((a, b) => sirasi(a) - sirasi(b));
  sina(JSON.stringify(baglantilar(tumu(o))) === JSON.stringify(beklenenA), "analiz kartı: gerçek dizinle kart sırası menü sırası değil\n      beklenen: " + beklenenA.join(", ") + "\n      çıkan:    " + baglantilar(tumu(o)).join(", "));
  if (gorunen.length) {
    const g = (o["GÜNDEM"] || {}).innerHTML || "", yer = g.indexOf(`href="${AH}"`), k = akart(o) || "";
    sina(yer >= 0, "analiz kartı GÜNDEM bölümünde değil");
    sina(yer >= 0 && !/<h3 class="grup-baslik">/.test(g.slice(0, yer)), "analiz kartı bir grup başlığının altına düşmüş (bölümün üstünde olmalı)");
    sina(k.includes("Analiz Yazıları") && k.includes(gorunen[0].baslik), "analiz kartı son görünür yazının başlığını taşımıyor: " + gorunen[0].baslik);
    sina(k.includes(gorunen[0].tarih.split("-").reverse().join(".")), "analiz kartında yazının tarihi (GG.AA.YYYY) yok");
    sina(!/undefined|null|NaN/.test(k), "analiz kartında boş değer izi var: " + k.slice(0, 200));
    if (k.replace(/<[^>]+>/g, "").length > 640) uyarilar.push(`analiz kartı uzun (${k.replace(/<[^>]+>/g, "").length} harf) — ana sayfada öbür kartlardan taşabilir`);
  } else uyarilar.push("yayındaki yazı dizininde görünür yazı yok — analiz kartı gerçek veriyle sınanamadı");
  sina(!tumu(o).includes(">Diğer<"), 'analiz kartı "Diğer" başlığına düşmüş');

  // b) yalnız deneme ve saati gelmemiş yazılar → kart yok
  await yok("yalnız deneme + ileri tarihli yazı", { yazilar: [yz("2026-12-07-ileri", { yayin: GELECEK }), yz("2026-12-01-deneme", { deneme: true, yayin: GECMIS })] });

  // c) en yeni yazının saati gelmemişse bir önceki görünür yazı tanıtılır; yayin alanı olmayan (eski) yazı görünürdür
  o = await calistir(kartlar, { yazilar: [yz("2026-12-07-ileri", { yayin: GELECEK }), yz("2026-12-05-deneme", { deneme: true }), yz("2026-12-04-yayinda", { yayin: GECMIS }), yz("2026-12-02-eski", { yayin: GECMIS })] });
  sina((akart(o) || "").includes("Başlık 2026-12-04-yayinda") && !(akart(o) || "").includes("ileri") && !(akart(o) || "").includes("deneme"), "analiz kartı: saati gelmemiş/deneme yazı atlanıp ilk görünür yazı seçilmedi → " + (akart(o) || "kart yok").slice(0, 160));
  sina((akart(o) || "").includes("<b>04.12.2026</b>, Haftanın Analizi"), "analiz kartı: tarih ve tür satırı beklenen biçimde değil");
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-yayinsiz", {})] });
  sina((akart(o) || "").includes("Başlık 2026-12-04-yayinsiz"), "analiz kartı: yayin alanı olmayan yazı görünür sayılmadı");

  // d) zararlı metin: <b> dışındaki etiketler ayıklanır, kaçışlı metin ikinci kez kaçışlanmaz
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-zararli", { yayin: GECMIS,
    baslik: 'A<script>alert(1)</script>B<img src=x onerror=alert(2)>C', spot: '<a href="javascript:alert(3)">tıkla</a> <b>kalın</b> S&amp;P &lt;etiket&gt; <iframe src=x', tur_ad: '<i>tür</i>' })] });
  let k = akart(o) || "";
  sina(k !== "" && !/<(?!\/?b>|div class="[td]">|\/div>)/.test(k), "analiz kartı: <b> dışında etiket kaldı → " + k);
  sina(k.includes("<b>kalın</b>") && k.includes("S&amp;P") && !k.includes("&amp;amp;") && k.includes("&lt;etiket&gt;"), "analiz kartı: güvenli metin bozuldu (çift kaçış ya da <b> kaybı) → " + k);
  sina(k.includes("&lt;i&gt;tür&lt;/i&gt;"), "analiz kartı: tür adı kaçışlanmadı");

  // e) çok uzun spot kısaltılır: cümle sonunda; rakamdan sonraki nokta (sıra sayısı) cümle sonu sayılmaz; yarım varlık/etiket kalmaz
  const SON = " Her Pazartesi 12:00'de ve her Cuma 16:00'da yeni yazı.</div>";
  const spotu = o => ((akart(o) || "").split(" — ")[1] || "").replace(SON, "");
  const c1 = "Birinci cümle " + "çok ".repeat(30) + "uzun bir cümledir.", c2 = "İkinci cümle " + "pek ".repeat(30) + "<b>kalın</b> S&amp;P ile biter.", c3 = "Üçüncü cümle " + "hayli ".repeat(40) + "uzundur.";
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-uzun", { yayin: GECMIS, spot: [c1, c2, c3].join(" ") })] });
  k = akart(o) || "";
  let govde = spotu(o);
  sina(govde.length > 150 && govde.length <= 421, `analiz kartı: uzun spot kısaltılmadı (${govde.length} harf)`);
  sina(govde === c1 + " " + c2.replace(/<[^>]+>/g, ""), "analiz kartı: uzun spot son tam cümlede kesilmedi → …" + govde.slice(-70));
  const d1 = "Kurul kararını " + "uzun ".repeat(36) + "bir metinle açıkladı.";
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-sira", { yayin: GECMIS, spot: d1 + " Kurul 13. Toplantıda " + "yine ".repeat(70) + "konuştu." })] });
  sina(spotu(o) === d1, "analiz kartı: sıra sayısındaki nokta (13.) cümle sonu sayıldı → …" + spotu(o).slice(-40));
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-sinirda", { yayin: GECMIS, spot: "a".repeat(419) + "." })] });
  sina(spotu(o).length === 420, "analiz kartı: tam sınırdaki (420 harf) spot kısaltıldı");
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-kalin", { yayin: GECMIS, spot: "<b>" + "b".repeat(415) + ".</b>" })] });
  sina(spotu(o) === "<b>" + "b".repeat(415) + ".</b>", "analiz kartı: görünen metni sınıra sığan spot (etiketlerle 423 harf) kesildi ya da kalını yitirdi");
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-tekcumle", { yayin: GECMIS, spot: "S&amp;P " + "abcdefg ".repeat(60) })] });
  sina(spotu(o) === "S&amp;P " + "abcdefg ".repeat(50) + "abcdefg…", "analiz kartı: cümlesiz uzun spot sözcük sonunda kesilmedi → …" + spotu(o).slice(-30));
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-kisacumle", { yayin: GECMIS, spot: "Kısa cümle. Abcdefg " + "abcdefg ".repeat(59) })] });
  sina(spotu(o) === "Kısa cümle. Abcdefg " + "abcdefg ".repeat(49) + "abcdefg…", "analiz kartı: baştaki kısa cümlede kesildi (özet fazla kısaldı) → " + spotu(o).slice(0, 40) + "…" + spotu(o).slice(-20));
  o = await calistir(kartlar, { yazilar: [yz("2026-12-04-bosluksuz", { yayin: GECMIS, spot: "x".repeat(417) + "&amp;" + "y".repeat(50) })] });
  sina(spotu(o) === "x".repeat(417) + "…", "analiz kartı: boşluksuz uzun spotta yarım varlık kaldı ya da yanlış kesildi → …" + spotu(o).slice(-12));
  sina(k.endsWith(SON), "analiz kartı yayın takvimi cümlesiyle bitmiyor");

  // f) eksik alanlar: tarih, tür ve spot olmadan da düzgün cümle
  o = await calistir(kartlar, { yazilar: [{ id: "x", baslik: "Yalnız başlık" }] });
  k = akart(o) || "";
  sina(k.includes("Son yazı: <b>“Yalnız başlık”</b>. Her Pazartesi") && !/undefined|null|NaN|\(\)/.test(k), "analiz kartı: eksik alanlarla metin bozuk → " + k);

  // g) dizin yok / boş / bozuk → kart yok, öbür kartlar tam, betik düşmez
  await yok("dizin yüklenemedi", undefined);
  await yok("dizin boş", { yazilar: [] });
  await yok("dizin null", null);
  await yok("yazilar dizi değil", { yazilar: "x" });
  await yok("yazilar alanı yok", {});
  await yok("bozuk girdiler", { yazilar: [null, 5, "x", {}, { baslik: 7 }, { baslik: "   " }, yz("2026-12-04-bozuk-saat", { yayin: "saat değil" })] });
  // home.json'a yanlışlıkla analiz kartı girerse ana sayfada iki kart çıkmaz
  o = await calistir(kartlar.concat({ icon: "•", title: "Çift", html: "z", link: AH }), dizin);
  sina(baglantilar(tumu(o)).filter(h => h === AH).length === 1, "analiz kartı iki kez çıkıyor (home.json + yazı dizini)");

  // 9) Haftanın Veri Özeti kartı (haftalik.html)
  const HH = "haftalik.html";
  sina(!kartlar.some(k => k.link === HH), "home.json'da haftalik.html kartı var — bu kart ana sayfada sayfanın paketinden kurulur; home.json'a girerse bülten onu her gün 'yeni açıklanan veri' sayar");
  sina(girdiler.some(g => g.href === HH && g.bolum === "GÜNDEM" && g.grup === null), "haftalik.html menüde GÜNDEM bölümünün üst düzeyinde değil (kartın yeri oradan gelir)");
  const hkart = o => { const m = tumu(o).match(/<a class="card" href="haftalik\.html">([\s\S]*?)<span class="go">/); return m ? m[1] : null; };
  const hyok = async (ad, paket) => {
    const o = await calistir(kartlar, undefined, paket);
    sina(hkart(o) === null, `haftalık kart: ${ad} — kart çıkmamalıydı`);
    sina(baglantilar(tumu(o)).length === kartlar.length, `haftalık kart: ${ad} — öbür kartlar eksik yerleşti (${baglantilar(tumu(o)).length}/${kartlar.length})`);
  };
  // a) yayındaki gerçek paket: kart menüdeki yerinde, haftanın adını ve özet cümlesini taşır
  const hp = JSON.parse(oku("data/haftalik.json"));
  o = await calistir(kartlar, dizin, hp);
  const beklenenH = kartlar.map(k => k.link).concat(gorunen.length ? [AH] : [], [HH]).sort((a, b) => sirasi(a) - sirasi(b));
  sina(JSON.stringify(baglantilar(tumu(o))) === JSON.stringify(beklenenH), "haftalık kart: gerçek paketle kart sırası menü sırası değil\n      beklenen: " + beklenenH.join(", ") + "\n      çıkan:    " + baglantilar(tumu(o)).join(", "));
  {
    const g = (o["GÜNDEM"] || {}).innerHTML || "", yer = g.indexOf(`href="${HH}"`), k = hkart(o) || "";
    sina(yer >= 0, "haftalık kart GÜNDEM bölümünde değil");
    sina(yer >= 0 && !/<h3 class="grup-baslik">/.test(g.slice(0, yer)), "haftalık kart bir grup başlığının altına düşmüş (bölümün üstünde olmalı)");
    const hAd = (girdiler.find(g => g.href === HH) || {}).label || "";      // sayfanın adı tek yerden: menü (app.js NAV)
    sina(hAd && k.includes(" " + hAd + "</div>"), "haftalık kartın başlığı menüdeki adla aynı değil: " + hAd);
    sina(oku(HH).includes('<h1 class="page-title">' + hAd + "</h1>"), "haftalik.html sayfa başlığı (h1) menüdeki adla aynı değil: " + hAd);
    sina(oku(HH).includes("<title>" + hAd + " — ") && oku(HH).includes('<meta property="og:title" content="' + hAd + " — "), "haftalik.html <title> / og:title menüdeki adla başlamıyor: " + hAd);
    sina(!/Haftalık Veriler/.test(k) && girdiler.filter(g => /Haftalık Veriler/.test(g.label)).every(g => g.href === "bddk.html"), '"Haftalık Veriler" adı yalnız BDDK sayfasında kalmalı (iki sayfa karışıyordu)');
    sina(k.includes(hp.ozet_html), "haftalık kart paketin özet cümlesini taşımıyor");
    const dolu = hp.haftalar.find(h => h.n > 0);
    sina(!dolu || k.includes("<b>" + dolu.aralik + "</b>"), "haftalık kart en son verisi olan haftanın adını taşımıyor: " + (dolu ? dolu.aralik : "—"));
    sina(!/undefined|null|NaN/.test(k), "haftalık kartta boş değer izi var: " + k.slice(0, 200));
    sina(!/<(?!\/?b>|div class="[td]">|\/div>)/.test(k), "haftalık kart: paketin özetinde <b> dışında etiket var → " + k.slice(0, 200));
    if (k.replace(/<[^>]+>/g, "").length > 640) uyarilar.push(`haftalık kart uzun (${k.replace(/<[^>]+>/g, "").length} harf) — ana sayfada öbür kartlardan taşabilir`);
  }
  sina(!tumu(o).includes(">Diğer<"), 'haftalık kart "Diğer" başlığına düşmüş');
  // b) zararlı metin: <b> dışındaki etiketler ayıklanır
  o = await calistir(kartlar, undefined, { ozet_html: 'A<script>alert(1)</script>B <b>kalın</b> S&amp;P <img src=x onerror=alert(2)> <a href="javascript:alert(3)">tıkla</a> <iframe src=x' });
  k = hkart(o) || "";
  sina(k !== "" && !/<(?!\/?b>|div class="[td]">|\/div>)/.test(k), "haftalık kart: <b> dışında etiket kaldı → " + k);
  sina(k.includes("<b>kalın</b>") && k.includes("S&amp;P") && !k.includes("&amp;amp;"), "haftalık kart: güvenli metin bozuldu → " + k);
  // c) paket yok / boş / bozuk → kart yok, öbür kartlar tam
  await hyok("paket yüklenemedi", undefined);
  await hyok("paket null", null);
  await hyok("özet alanı yok", {});
  await hyok("özet boş", { ozet_html: "   " });
  await hyok("özet metin değil", { ozet_html: 7 });
  await hyok("özet yalnız etiket", { ozet_html: "<script></script>" });
  // d) home.json'a yanlışlıkla haftalık kart girerse ana sayfada iki kart çıkmaz
  o = await calistir(kartlar.concat({ icon: "•", title: "Çift", html: "z", link: HH }), undefined, hp);
  sina(baglantilar(tumu(o)).filter(h => h === HH).length === 1, "haftalık kart iki kez çıkıyor (home.json + sayfanın paketi)");
}

// ── sonuç ──
for (const u of uyarilar) console.log("  ~ " + u);
if (sorunlar.length) {
  console.log(`✘ menü sınaması: ${sorunlar.length} sorun (${sayac} denetim)`);
  for (const s of sorunlar) console.log("  - " + s);
  process.exit(1);
}
console.log(`✔ menü sınaması: ${sayac} denetim, sorun yok — ${dosyalar.length} sayfa, ${girdiler.length} menü girdisi + abonelik düğmesi, ${basliklar.length} bölüm`);
