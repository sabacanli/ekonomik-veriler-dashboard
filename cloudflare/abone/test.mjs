// Abonelik Worker'ının yerel sınaması — Cloudflare'e bağlanmadan: sahte KV deposu + sahte e-posta servisi.
// Çalıştırma:  node --test cloudflare/abone/test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "./src/worker.js";

class SahteKV {
  constructor() { this.m = new Map(); }
  async get(k) { const x = this.m.get(k); return x ? x.v : null; }
  async put(k, v, o = {}) { this.m.set(k, { v: String(v), metadata: o.metadata || null }); }
  async delete(k) { this.m.delete(k); }
  async list({ prefix = "" } = {}) {      // gecikmeli: gerçek KV gibi, listeleme "dondurulduğu" andaki hâli gösterir (yeni yazılanı / silineni henüz görmez)
    const kaynak = this.donuk || this.m;
    return { keys: [...kaynak.entries()].filter(([k]) => k.startsWith(prefix)).map(([k, x]) => ({ name: k, metadata: x.metadata })), list_complete: true, cursor: null };
  }
  dondur() { this.donuk = new Map(this.m); }
  coz() { this.donuk = null; }
}
const KENDI = "https://abone.ekordion.com.tr", SITE = "https://ekordion.com.tr";
let POSTA = [], POSTA_TAMAM = true;
globalThis.fetch = async (url, o) => {
  assert.equal(url, "https://api.resend.com/emails");
  POSTA.push({ ...JSON.parse(o.body), yetki: o.headers.Authorization, iz: o.headers["Idempotency-Key"] });
  return { ok: POSTA_TAMAM, status: POSTA_TAMAM ? 200 : 429 };
};
function ortam(ek = {}) {
  POSTA = []; POSTA_TAMAM = true;
  return { ABONE: new SahteKV(), RESEND_API_KEY: "sahte-resend", LISTE_ANAHTARI: "liste-gizli", YONETIM_SIFRESI: "dogru-sifre", ABONE_SINIRI: "38", GUNLUK_ONAY_SINIRI: "10", SITE, KENDI, ...ek };
}
const istek = (env, yol, o = {}) => worker.fetch(new Request(KENDI + yol, o), env, {});
const kayit = (env, eposta, ip = "1.1.1.1", ek = {}) => istek(env, "/abone", { method: "POST", headers: { "content-type": "application/json", origin: SITE, "cf-connecting-ip": ip },
  body: JSON.stringify({ eposta, ...ek }) });
const kayitlar = (env) => [...env.ABONE.m.entries()].filter(([k]) => k.startsWith("a:")).map(([k, x]) => ({ ozet: k.slice(2), ...JSON.parse(x.v) }));
const bul = (env, e) => kayitlar(env).find((x) => x.e === e);
const listeAl = async (env, anahtar = "liste-gizli") => { const r = await istek(env, "/liste", { headers: anahtar ? { authorization: "Bearer " + anahtar } : {} }); return { kod: r.status, v: await r.json() }; };
async function abone(env, e, ip) {                      // kayıt + onay (iki adım)
  await kayit(env, e, ip);
  const k = bul(env, e).k;
  return istek(env, "/onay?k=" + k, { method: "POST" });
}

test("kayıt → onay e-postası → bağlantı yalnız düğme gösterir → düğmeyle onay → listede", async () => {
  const env = ortam();
  const r = await kayit(env, "  Ali.Veli@Kurum.com ");
  assert.equal(r.status, 200); assert.deepEqual(await r.json(), { durum: "onay" });
  assert.equal(r.headers.get("access-control-allow-origin"), SITE);
  const k = bul(env, "ali.veli@kurum.com");
  assert.equal(k.d, "bekliyor"); assert.equal(k.s, "site"); assert.equal(k.og, true);
  assert.equal(POSTA.length, 1); assert.deepEqual(POSTA[0].to, ["ali.veli@kurum.com"]);
  assert.ok(POSTA[0].html.includes(`${KENDI}/onay?k=${k.k}`) && POSTA[0].text.includes(`${KENDI}/onay?k=${k.k}`));
  assert.equal(POSTA[0].yetki, "Bearer sahte-resend"); assert.equal(POSTA[0].from, "Ekordion <bulten@ekordion.com.tr>");
  assert.equal((await listeAl(env)).v.aboneler.length, 0, "onaylanmadan listeye girmez");
  const g = await istek(env, "/onay?k=" + k.k);        // e-posta tarayıcısı bağlantıyı açarsa: yalnız sayfa
  assert.equal(g.status, 200); assert.ok((await g.text()).includes("Aboneliği onayla"));
  assert.equal(bul(env, "ali.veli@kurum.com").d, "bekliyor", "GET onaylamaz");
  assert.equal(g.headers.get("referrer-policy"), "no-referrer");
  const p = await istek(env, "/onay?k=" + k.k, { method: "POST" });
  assert.ok((await p.text()).includes("Aboneliğiniz onaylandı"));
  const L = await listeAl(env);
  assert.deepEqual(L.v.aboneler, [{ e: "ali.veli@kurum.com", k: k.k }]); assert.equal(L.v.sayilar.onayli, 1); assert.equal(L.v.sayilar.sinir, 38);
});

test("liste yalnız gizli anahtarla okunur", async () => {
  const env = ortam(); await abone(env, "a@x.com");
  assert.equal((await listeAl(env, null)).kod, 401); assert.equal((await listeAl(env, "yanlis")).kod, 401); assert.equal((await listeAl(env)).kod, 200);
  assert.equal((await listeAl({ ...env, LISTE_ANAHTARI: "" }, "")).kod, 401, "anahtar tanımsızken boş anahtar kabul edilmez");
});

test("zaten abone olan yeniden kaydolursa yanıt aynıdır ve e-posta gitmez; geçersiz adres ve bot alanı", async () => {
  const env = ortam(); await abone(env, "a@x.com"); POSTA = [];
  assert.deepEqual(await (await kayit(env, "a@x.com")).json(), { durum: "onay" }); assert.equal(POSTA.length, 0);
  for (const kotu of ["", "ali", "ali@", "ali@kurum", "a b@x.com", "x".repeat(250) + "@x.com", "<script>@x.com"]) assert.equal((await kayit(env, kotu, "2.2.2.2")).status, 400, kotu.slice(0, 20));
  assert.deepEqual(await (await kayit(env, "bot@x.com", "3.3.3.3", { site: "http://spam" })).json(), { durum: "onay" });
  assert.equal(bul(env, "bot@x.com"), undefined, "gizli alan doluysa kayıt açılmaz"); assert.equal(POSTA.length, 0);
});

test("onay bekleyen yeniden kaydolursa e-posta en çok 10 dakikada bir yinelenir", async () => {
  const env = ortam(); await kayit(env, "a@x.com"); await kayit(env, "a@x.com");
  assert.equal(POSTA.length, 1);
  const k = bul(env, "a@x.com"); k.os = Date.now() - 11 * 60000;
  await env.ABONE.put("a:" + k.ozet, JSON.stringify(k), { metadata: k });
  await kayit(env, "a@x.com"); assert.equal(POSTA.length, 2); assert.equal(POSTA[1].iz, POSTA[0].iz, "aynı kişi için aynı onay bağlantısı");
  for (let i = 0; i < 4; i++) {                             // ne kadar yinelenirse yinelensin bir adrese toplam 3 onay e-postası
    const x = bul(env, "a@x.com"); x.os = Date.now() - 11 * 60000;
    await env.ABONE.put("a:" + x.ozet, JSON.stringify(x), { metadata: x });
    await kayit(env, "a@x.com", "4.4.4." + i);
  }
  assert.equal(POSTA.length, 3); assert.equal(bul(env, "a@x.com").on, 3);
});

test("aynı adresten saatte en çok 6 kayıt isteği", async () => {
  const env = ortam();
  for (let i = 0; i < 6; i++) assert.equal((await kayit(env, `k${i}@x.com`, "9.9.9.9")).status, 200);
  assert.equal((await kayit(env, "k7@x.com", "9.9.9.9")).status, 429);
  assert.equal((await kayit(env, "k8@x.com", "8.8.8.8")).status, 200, "başka adres etkilenmez");
});

test("liste dolunca yeni kayıt sıraya alınır; yer açılınca saatlik iş onay e-postası gönderir", async () => {
  const env = ortam({ ABONE_SINIRI: "2" });
  await abone(env, "a@x.com", "1.0.0.1"); await abone(env, "b@x.com", "1.0.0.2"); POSTA = [];
  assert.deepEqual(await (await kayit(env, "c@x.com", "1.0.0.3")).json(), { durum: "sira" });
  assert.equal(bul(env, "c@x.com").d, "sirada"); assert.equal(POSTA.length, 0, "sıradakine e-posta gitmez");
  await worker.scheduled({}, env, { waitUntil: (p) => (env._is = p) }); await env._is;
  assert.equal(bul(env, "c@x.com").d, "sirada", "yer açılmadan sıradan çıkmaz");
  await istek(env, "/cik?k=" + bul(env, "a@x.com").k, { method: "POST" });
  await worker.scheduled({}, env, { waitUntil: (p) => (env._is = p) }); await env._is;
  assert.equal(bul(env, "c@x.com").d, "bekliyor"); assert.equal(POSTA.length, 1); assert.deepEqual(POSTA[0].to, ["c@x.com"]);
  const p = await istek(env, "/onay?k=" + bul(env, "c@x.com").k, { method: "POST" });
  assert.ok((await p.text()).includes("onaylandı")); assert.equal((await listeAl(env)).v.sayilar.onayli, 2);
});

test("liste onay sırasında dolduysa onaylayan kişi sıraya alınır", async () => {
  const env = ortam({ ABONE_SINIRI: "1" });
  await kayit(env, "a@x.com", "1.0.0.1"); await kayit(env, "b@x.com", "1.0.0.2");
  await istek(env, "/onay?k=" + bul(env, "a@x.com").k, { method: "POST" });
  const p = await istek(env, "/onay?k=" + bul(env, "b@x.com").k, { method: "POST" });
  assert.ok((await p.text()).includes("Sıraya alındınız")); assert.equal(bul(env, "b@x.com").d, "sirada");
});

test("günlük onay e-postası payı dolunca kayıt alınır, e-posta saatlik işe kalır", async () => {
  const env = ortam({ GUNLUK_ONAY_SINIRI: "1" });
  await kayit(env, "a@x.com", "1.0.0.1"); await kayit(env, "b@x.com", "1.0.0.2");
  assert.equal(POSTA.length, 1); assert.equal(bul(env, "b@x.com").og, false); assert.equal(bul(env, "b@x.com").d, "bekliyor");
  for (const [k] of [...env.ABONE.m.entries()]) if (k.startsWith("gun:")) env.ABONE.m.delete(k);     // ertesi gün
  await worker.scheduled({}, env, { waitUntil: (p) => (env._is = p) }); await env._is;
  assert.equal(POSTA.length, 2); assert.deepEqual(POSTA[1].to, ["b@x.com"]); assert.equal(bul(env, "b@x.com").og, true);
});

test("e-posta servisi reddederse kayıt durur, saatlik iş yeniden dener", async () => {
  const env = ortam(); POSTA_TAMAM = false;
  assert.deepEqual(await (await kayit(env, "a@x.com")).json(), { durum: "onay" }); assert.equal(bul(env, "a@x.com").og, false);
  POSTA_TAMAM = true;
  await worker.scheduled({}, env, { waitUntil: (p) => (env._is = p) }); await env._is;
  assert.equal(bul(env, "a@x.com").og, true);
});

test("çıkış: bağlantı yalnız düğme gösterir; düğme ya da tek tıkla çıkış listeden düşürür; yeniden kayıt olunabilir", async () => {
  const env = ortam(); await abone(env, "a@x.com"); await abone(env, "b@x.com", "1.0.0.2");
  const ka = bul(env, "a@x.com").k;
  const g = await istek(env, "/cik?k=" + ka); assert.ok((await g.text()).includes("Abonelikten çık")); assert.equal(bul(env, "a@x.com").d, "onayli", "GET çıkarmaz");
  const p = await istek(env, "/cik?k=" + ka, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: "List-Unsubscribe=One-Click" });
  assert.equal(p.status, 200); assert.equal(bul(env, "a@x.com").d, "cikti");
  const L = (await listeAl(env)).v;
  assert.deepEqual(L.aboneler.map((x) => x.e), ["b@x.com"]); assert.equal(L.cikanlar.length, 1); assert.match(L.cikanlar[0], /^[0-9a-f]{64}$/);
  assert.equal((await istek(env, "/onay?k=" + ka, { method: "POST" })).status, 404, "çıkan kişinin eski onay bağlantısı işlemez");
  POSTA = []; await kayit(env, "a@x.com", "1.0.0.9");
  assert.equal(bul(env, "a@x.com").d, "bekliyor"); assert.notEqual(bul(env, "a@x.com").k, ka); assert.equal(POSTA.length, 1);
  assert.equal((await istek(env, "/cik?k=" + ka)).status, 404, "eski anahtar artık geçersiz");
  for (const kotu of ["", "abc", "0".repeat(32), "' OR 1=1"]) assert.equal((await istek(env, "/cik?k=" + encodeURIComponent(kotu))).status, 404);
});

test("14 gündür onaylanmayan kayıt silinir", async () => {
  const env = ortam(); await kayit(env, "eski@x.com"); await kayit(env, "yeni@x.com", "1.0.0.2");
  const k = bul(env, "eski@x.com"); k.t = new Date(Date.now() - 15 * 86400000).toISOString();
  await env.ABONE.put("a:" + k.ozet, JSON.stringify(k), { metadata: k });
  await worker.scheduled({}, env, { waitUntil: (p) => (env._is = p) }); await env._is;
  assert.equal(bul(env, "eski@x.com"), undefined); assert.ok(bul(env, "yeni@x.com")); assert.equal(await env.ABONE.get("k:" + k.k), null);
});

test("yönetim: şifre, oturum, adres ekleme ve silme; dışarıdan gelen istek reddedilir", async () => {
  const env = ortam();
  const form = (o) => new URLSearchParams(o).toString();
  const F = { "content-type": "application/x-www-form-urlencoded", origin: KENDI, "cf-connecting-ip": "5.5.5.5" };
  assert.ok((await (await istek(env, "/yonetim")).text()).includes("Yönetim şifresi"), "oturumsuz: giriş sayfası");
  assert.equal((await istek(env, "/yonetim/giris", { method: "POST", headers: F, body: form({ sifre: "yanlis" }) })).status, 401);
  assert.equal((await istek(env, "/yonetim/giris", { method: "POST", headers: { ...F, origin: "https://kotu.example" }, body: form({ sifre: "dogru-sifre" }) })).status, 403, "başka siteden gelen giriş");
  const g = await istek(env, "/yonetim/giris", { method: "POST", headers: F, body: form({ sifre: "dogru-sifre" }) });
  assert.equal(g.status, 303); const cerez = g.headers.get("set-cookie");
  assert.match(cerez, /^oturum=\d+\.[0-9a-f]{64}; Path=\/yonetim; HttpOnly; Secure; SameSite=Strict/);
  const C = { ...F, cookie: cerez.split(";")[0] };
  await abone(env, "site@x.com");
  const e = await istek(env, "/yonetim/ekle", { method: "POST", headers: C, body: form({ adresler: "Bir@Kurum.com, iki@kurum.com\nbozuk-adres site@x.com" }) });
  assert.equal(e.status, 303); assert.ok(decodeURIComponent(e.headers.get("location")).includes("2 adres eklendi, 1 adres zaten listedeydi, 1 adres geçersizdi"));
  assert.equal(bul(env, "bir@kurum.com").d, "onayli"); assert.equal(bul(env, "bir@kurum.com").s, "elle");
  assert.equal(POSTA.filter((x) => x.to[0] !== "site@x.com").length, 0, "elle eklenene onay e-postası gitmez");
  const s = await (await istek(env, "/yonetim", { headers: C })).text();
  assert.ok(s.includes("bir@kurum.com") && s.includes("<b>3</b> onaylı abone") && s.includes("siz eklediniz"));
  assert.equal((await listeAl(env)).v.aboneler.length, 3);
  assert.equal((await istek(env, "/yonetim/sil", { method: "POST", headers: { ...C, origin: "https://kotu.example" }, body: form({ ozet: bul(env, "iki@kurum.com").ozet }) })).status, 403);
  await istek(env, "/yonetim/sil", { method: "POST", headers: C, body: form({ ozet: bul(env, "iki@kurum.com").ozet }) });
  assert.equal(bul(env, "iki@kurum.com"), undefined);
  assert.ok((await (await istek(env, "/yonetim", { headers: { cookie: "oturum=9999999999999." + "0".repeat(64) } })).text()).includes("Yönetim şifresi"), "uydurma çerez kabul edilmez");
  assert.ok((await (await istek(env, "/yonetim", { headers: { cookie: cerez.split(";")[0].replace(/=\d+/, "=1") } })).text()).includes("Yönetim şifresi"), "süresi geçmiş çerez");
});

test("yönetim: 5 yanlış şifreden sonra kilitlenir; liste doluyken elle ekleme reddedilir; şifre tanımsızsa kapalı", async () => {
  const env = ortam({ ABONE_SINIRI: "1" });
  const F = { "content-type": "application/x-www-form-urlencoded", origin: KENDI, "cf-connecting-ip": "6.6.6.6" };
  for (let i = 0; i < 5; i++) assert.equal((await istek(env, "/yonetim/giris", { method: "POST", headers: F, body: "sifre=yanlis" })).status, 401);
  assert.equal((await istek(env, "/yonetim/giris", { method: "POST", headers: F, body: "sifre=dogru-sifre" })).status, 429, "doğru şifre de kilit süresince kabul edilmez");
  const g = await istek(env, "/yonetim/giris", { method: "POST", headers: { ...F, "cf-connecting-ip": "7.7.7.7" }, body: "sifre=dogru-sifre" });
  const C = { ...F, cookie: g.headers.get("set-cookie").split(";")[0] };
  const e = await istek(env, "/yonetim/ekle", { method: "POST", headers: C, body: "adresler=a%40x.com+b%40x.com" });
  assert.ok(decodeURIComponent(e.headers.get("location")).includes("1 adres eklendi, 1 adres liste dolu olduğu için eklenemedi"));
  assert.equal((await istek({ ...env, YONETIM_SIFRESI: "" }, "/yonetim")).status, 503);
});

test("yönetim: gerçek tarayıcı başlıkları — Origin 'null' gelse de aynı siteden gelen form kabul edilir, başka siteden gelen reddedilir", async () => {
  const env = ortam();
  const F = { "content-type": "application/x-www-form-urlencoded", "cf-connecting-ip": "8.1.1.1" };
  const giris = (basliklar, govde = "sifre=dogru-sifre") => istek(env, "/yonetim/giris", { method: "POST", headers: { ...F, ...basliklar }, body: govde });
  assert.equal((await giris({ origin: "null", "sec-fetch-site": "same-origin" })).status, 303, "Referrer-Policy: no-referrer iken tarayıcının gönderdiği biçim");
  assert.equal((await giris({ "sec-fetch-site": "same-origin" })).status, 303, "Origin hiç yok, aynı site");
  assert.equal((await giris({ origin: KENDI })).status, 303, "Origin adresle geldi");
  assert.equal((await giris({ origin: "null", "sec-fetch-site": "cross-site" })).status, 403, "başka siteden gelen form");
  assert.equal((await giris({ origin: "null" })).status, 403, "kaynağı hiç belli olmayan istek");
  assert.equal((await giris({ origin: "https://kotu.example", "sec-fetch-site": "same-origin" })).status, 403, "Origin başka siteyi gösteriyor");
  assert.equal((await giris({})).status, 403);
  const bos = await giris({ origin: "null", "sec-fetch-site": "same-origin" }, "sifre=");
  assert.equal(bos.status, 400); assert.ok((await bos.text()).includes("Şifrenizi yazın"));
  assert.equal([...env.ABONE.m.keys()].filter((k) => k.startsWith("giris:")).length, 0, "boş gönderim yanlış deneme sayılmaz");
  const g = await istek(env, "/yonetim"); assert.equal(g.headers.get("referrer-policy"), "same-origin", "giriş sayfası tarayıcıya Origin'i doğru yazdırır");
  assert.equal((await istek(env, "/onay?k=" + "0".repeat(32))).headers.get("referrer-policy"), "no-referrer", "anahtarlı sayfalarda adres dışarı sızmaz");
  const C = { cookie: (await giris({ origin: "null", "sec-fetch-site": "same-origin" })).headers.get("set-cookie").split(";")[0] };
  const e = await istek(env, "/yonetim/ekle", { method: "POST", headers: { ...F, ...C, origin: "null", "sec-fetch-site": "same-origin" }, body: "adresler=yeni%40kurum.com" });
  assert.equal(e.status, 303); assert.equal(bul(env, "yeni@kurum.com").d, "onayli");
});

test("yönetim: depo listelemeyi geç güncellese de eklenen adres hemen görünür, silinen hemen kaybolur", async () => {
  const env = ortam();
  const F = { "content-type": "application/x-www-form-urlencoded", origin: KENDI, "cf-connecting-ip": "8.2.2.2" };
  const C = { ...F, cookie: (await istek(env, "/yonetim/giris", { method: "POST", headers: F, body: "sifre=dogru-sifre" })).headers.get("set-cookie").split(";")[0] };
  await abone(env, "eski@x.com");
  env.ABONE.dondur();                                       // bundan sonra yazılanlar listelemede GÖRÜNMEZ (gerçek depodaki gecikme)
  const e = await istek(env, "/yonetim/ekle", { method: "POST", headers: C, body: "adresler=yeni1%40kurum.com+yeni2%40kurum.com" });
  const yer = e.headers.get("location");
  assert.match(yer, /&y=[0-9a-f]{32},[0-9a-f]{32}$/);
  assert.ok(!(await (await istek(env, "/yonetim", { headers: C })).text()).includes("yeni1@kurum.com"), "önkoşul: düz listeleme henüz göstermiyor");
  const s1 = await (await istek(env, yer, { headers: C })).text();
  assert.ok(s1.includes("yeni1@kurum.com") && s1.includes("yeni2@kurum.com") && s1.includes("eski@x.com") && s1.includes("<b>3</b> onaylı abone"), "eklenenler hemen listede ve sayıda");
  env.ABONE.coz(); env.ABONE.dondur();                      // şimdi üçü de listelemede; silme listelemeye geç yansıyacak
  const d = await istek(env, "/yonetim/sil", { method: "POST", headers: C, body: "ozet=" + bul(env, "yeni1@kurum.com").ozet });
  const s2 = await (await istek(env, d.headers.get("location"), { headers: C })).text();
  assert.ok(!s2.includes("yeni1@kurum.com") && s2.includes("yeni2@kurum.com") && s2.includes("<b>2</b> onaylı abone"), "silinen hemen kayboldu");
  const s3 = await (await istek(env, "/yonetim?y=" + "f".repeat(32) + ",bozuk,<script>&s=xyz", { headers: C })).text();
  assert.ok(s3.includes("Abone listesi") && !s3.includes("<script>"), "bozuk parametreler yok sayılır");
});

test("tarayıcı izinleri (CORS), ana sayfa yönlendirmesi, bilinmeyen yol", async () => {
  const env = ortam();
  const o = await istek(env, "/abone", { method: "OPTIONS", headers: { origin: SITE } });
  assert.equal(o.status, 204); assert.equal(o.headers.get("access-control-allow-origin"), SITE);
  assert.equal((await istek(env, "/abone", { method: "OPTIONS", headers: { origin: "https://kotu.example" } })).headers.get("access-control-allow-origin"), SITE, "yabancı kaynağa izin verilmez");
  assert.equal((await istek(env, "/abone", { method: "OPTIONS", headers: { origin: "http://localhost:8503" } })).headers.get("access-control-allow-origin"), "http://localhost:8503");
  const a = await istek(env, "/", { redirect: "manual" }); assert.equal(a.status, 302); assert.equal(a.headers.get("location"), SITE + "/abone.html");
  assert.equal((await istek(env, "/olmayan")).status, 404); assert.equal((await istek(env, "/abone")).status, 405);
});
