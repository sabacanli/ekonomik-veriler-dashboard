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

async function calistir(kartlar) {       // kartlar: dizi → home.json yanıtı; null → yükleme hatası
  const ogeler = {};
  const oge = () => ({ innerHTML: "", textContent: "", style: {}, appendChild() {}, insertAdjacentHTML(_, h) { this.innerHTML += h; } });
  const document = {
    getElementById: id => (ogeler["#" + id] ||= oge()),
    createElement: () => oge(),
    querySelector: s => { const m = s.match(/^\[data-bolum="(.+)"\]$/); return m && kaplar.includes(m[1]) ? (ogeler[m[1]] ||= oge()) : null; },
  };
  const getJSON = async yol => {
    if (yol.includes("home.json")) { if (kartlar === null) throw new Error("sınama: yüklenemedi"); return { updated: "", cards: kartlar }; }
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
}

// ── sonuç ──
for (const u of uyarilar) console.log("  ~ " + u);
if (sorunlar.length) {
  console.log(`✘ menü sınaması: ${sorunlar.length} sorun (${sayac} denetim)`);
  for (const s of sorunlar) console.log("  - " + s);
  process.exit(1);
}
console.log(`✔ menü sınaması: ${sayac} denetim, sorun yok — ${dosyalar.length} sayfa, ${girdiler.length} menü girdisi + abonelik düğmesi, ${basliklar.length} bölüm`);
