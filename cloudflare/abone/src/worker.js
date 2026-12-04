// Ekordion e-posta aboneliği — Cloudflare Worker (abone.ekordion.com.tr)
//
// Ne yapar: sitedeki "e-posta aboneliği" kutusundan gelen adresi alır, o adrese ONAY e-postası gönderir; kişi onaylayınca
// listeye girer. Her e-postadaki bağlantıyla tek tıkla çıkılır. Site sahibi /yonetim sayfasından adres ekler ve çıkarır.
// Bülten ve analiz e-postalarını gönderen GitHub iş akışları onaylı listeyi /liste ucundan (gizli anahtarla) okur.
//
// Neden ayrı Worker: bülteni her sabah tetikleyen gundem-tetik'e dokunulmaz; burada ne olursa olsun bülten etkilenmez.
//
// Kullanıcı kararları (04.12.2026): tek liste (abone olan her e-postayı alır) · ücretsiz sınırda kalınır: e-posta servisi
// günde 100 e-postaya izin verdiği için liste ABONE_SINIRI ile sınırlıdır; dolunca yeni kayıtlar SIRAYA alınır.
//
// Gizlilik: adresler yalnız bu Worker'ın KV deposunda durur; günlüğe (log) ASLA adres yazılmaz. Depo herkese açıktır.
// Bağlantıları otomatik açan e-posta tarayıcıları aboneliği onaylamasın / iptal etmesin diye onay ve çıkış iki adımlıdır:
// bağlantı yalnız bir düğme gösterir (GET), işlem düğmeye basınca yapılır (POST).
//
// Depo (KV "ABONE"):  a:<sha256(adres)[:32]> → kayıt {e, d, k, s, t, to, og, os}  (+ aynı alanlar metadata'da: tek listelemeyle okunur)
//                     k:<anahtar> → adres özeti   ·   ip:… / gun:… / giris:… → sayaçlar (süreli)
//   og: onay e-postası gitti mi · os: son gönderim zamanı · on: kaç kez gönderildi (bir adrese en çok 3: başkasının adresini
//   yazan biri o kişiyi e-posta yağmuruna tutamasın)
//   d (durum): bekliyor (onay bekliyor) · onayli · cikti · sirada (liste dolu)      s (kaynak): site · elle
// Gizli değerler (wrangler secret): RESEND_API_KEY, LISTE_ANAHTARI, YONETIM_SIFRESI
// Değişkenler (wrangler.toml [vars]): ABONE_SINIRI, GUNLUK_ONAY_SINIRI, GONDEREN, SITE, KENDI

const ADRES = /^[a-z0-9._%+\-]+@[a-z0-9\-]+(\.[a-z0-9\-]+)+$/;
const GUN = 86400000;

export default {
  async fetch(request, env, ctx) {
    try {
      return await yonlendir(request, env);
    } catch (e) {
      console.error("beklenmeyen hata:", e && e.name);          // ileti adres içerebilir: yalnız hata türü
      return sayfa("Bir sorun oluştu", "<p>İşlem tamamlanamadı. Lütfen biraz sonra yeniden deneyin.</p>", 500, env);
    }
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(saatlik(env));
  },
};

// ── yardımcılar ─────────────────────────────────────────────────────────────────────────────────────────────────────
const sayi = (v, varsayilan) => (Number.isFinite(parseInt(v, 10)) ? parseInt(v, 10) : varsayilan);
const ayar = (env) => ({
  sinir: sayi(env.ABONE_SINIRI, 38), gunluk: sayi(env.GUNLUK_ONAY_SINIRI, 10),
  gonderen: env.GONDEREN || "Ekordion <bulten@ekordion.com.tr>",
  site: (env.SITE || "https://ekordion.com.tr").replace(/\/$/, ""), kendi: (env.KENDI || "https://abone.ekordion.com.tr").replace(/\/$/, ""),
});
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
async function sha(metin) { return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(metin))); }
function anahtarUret() { const b = new Uint8Array(16); crypto.getRandomValues(b); return hex(b); }
function adresDuzelt(ham) {
  const e = String(ham || "").trim().toLowerCase();
  return e.length <= 254 && ADRES.test(e) ? e : null;
}
async function esitMi(a, b) {                                     // zamanlama sızdırmayan karşılaştırma
  const [x, y] = await Promise.all([sha("k|" + a), sha("k|" + b)]);
  let f = 0;
  for (let i = 0; i < x.length; i++) f |= x.charCodeAt(i) ^ y.charCodeAt(i);
  return f === 0;
}
async function hmac(gizli, metin) {
  const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(gizli), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return hex(await crypto.subtle.sign("HMAC", k, new TextEncoder().encode(metin)));
}
const ipOzeti = async (request) => (await sha("ip|" + (request.headers.get("cf-connecting-ip") || "bilinmiyor"))).slice(0, 20);

const GUVENLIK = {
  "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "cache-control": "no-store", "x-robots-tag": "noindex",
};
function sayfa(baslik, govde, kod, env, ek = {}) {
  const A = ayar(env || {});
  const html = `<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(baslik)} | Ekordion</title><style>
body{margin:0;background:#F3F5F9;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;color:#1A2233}
.kap{max-width:560px;margin:40px auto;padding:0 16px}.kart{background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.06)}
.ust{background:#0B0E14;color:#FF9E1B;font-weight:700;font-size:19px;padding:18px 24px}.ic{padding:22px 24px 26px;font-size:15.5px;line-height:1.6}
h1{font-size:21px;margin:0 0 10px}p{margin:0 0 12px}a{color:#1C5FB8}
button,.dugme{display:inline-block;background:#FF9E1B;color:#0B0E14;border:0;border-radius:8px;font-size:15px;font-weight:700;padding:11px 22px;cursor:pointer;text-decoration:none}
button.ikincil{background:#E9EDF3;color:#1A2233;font-weight:600;padding:6px 12px;font-size:13px}
input,textarea{width:100%;box-sizing:border-box;border:1px solid #C9D2E0;border-radius:8px;padding:10px 12px;font-size:15px;font-family:inherit;margin:0 0 10px}
table{width:100%;border-collapse:collapse;font-size:13.5px}td,th{padding:7px 6px;border-bottom:1px solid #EDF0F4;text-align:left;vertical-align:middle}th{color:#55627A;font-size:12px}
.not{color:#6B7689;font-size:13px}.uyari{background:#FFF4E0;border:1px solid #FFCF87;border-radius:8px;padding:10px 14px;margin:0 0 14px;font-size:14px}
.rozet{display:inline-block;border-radius:999px;padding:2px 9px;font-size:12px;background:#E9EDF3}.rozet.onayli{background:#DDF3E6;color:#1B6B43}.rozet.sirada,.rozet.bekliyor{background:#FFF0D6;color:#8A5300}
</style></head><body><div class="kap"><div class="kart"><div class="ust">Ekordion</div><div class="ic"><h1>${esc(baslik)}</h1>${govde}</div></div>
<p class="not" style="text-align:center;margin-top:14px"><a href="${esc(A.site)}">ekordion.com.tr</a></p></div></body></html>`;
  return new Response(html, { status: kod || 200, headers: { "content-type": "text/html; charset=utf-8", ...GUVENLIK, ...ek } });
}
const json = (veri, kod, ek = {}) => new Response(JSON.stringify(veri), { status: kod || 200, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...ek } });
const metin = (t, kod) => new Response(t + "\n", { status: kod || 200, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" } });

// ── depo ────────────────────────────────────────────────────────────────────────────────────────────────────────────
const ust = (r) => ({ e: r.e, d: r.d, k: r.k, s: r.s, t: r.t, to: r.to || null, og: !!r.og });
async function kayitYaz(env, ozet, r) {
  await env.ABONE.put("a:" + ozet, JSON.stringify(r), { metadata: ust(r) });
  await env.ABONE.put("k:" + r.k, ozet);
}
async function kayitOku(env, ozet) {
  const v = await env.ABONE.get("a:" + ozet);
  return v ? JSON.parse(v) : null;
}
async function kayitSil(env, ozet, r) {
  await env.ABONE.delete("a:" + ozet);
  if (r && r.k) await env.ABONE.delete("k:" + r.k);
}
async function hepsi(env) {                                       // [{ozet, e, d, k, s, t, to, og}]
  const out = [];
  let cursor;
  do {
    const s = await env.ABONE.list({ prefix: "a:", cursor });
    for (const x of s.keys) if (x.metadata && x.metadata.e) out.push({ ozet: x.name.slice(2), ...x.metadata });
    cursor = s.list_complete ? null : s.cursor;
  } while (cursor);
  return out;
}
const say = (liste) => liste.reduce((s, x) => ((s[x.d] = (s[x.d] || 0) + 1), s), { onayli: 0, bekliyor: 0, sirada: 0, cikti: 0 });
async function sayac(env, ad, sure) {                             // artırır, yeni değeri döndürür (yaklaşık: KV işlemsel değildir)
  const n = sayi(await env.ABONE.get(ad), 0) + 1;
  await env.ABONE.put(ad, String(n), { expirationTtl: sure });
  return n;
}
const bugun = () => new Date().toISOString().slice(0, 10);       // UTC günü: e-posta servisinin günlük kotası da UTC'ye göre

// ── onay e-postası ──────────────────────────────────────────────────────────────────────────────────────────────────
async function onayGonder(env, r) {
  const A = ayar(env);
  const gunAnahtari = "gun:" + bugun();
  if (sayi(await env.ABONE.get(gunAnahtari), 0) >= A.gunluk || !env.RESEND_API_KEY) return false;   // günlük pay doldu: saatlik iş sonra gönderir
  const bag = `${A.kendi}/onay?k=${r.k}`;
  const html = `<div style="font-family:Arial,Helvetica,sans-serif;max-width:560px;margin:0 auto;color:#1A2233">
<div style="background:#0B0E14;color:#FF9E1B;font-weight:700;font-size:19px;padding:18px 24px;border-radius:10px 10px 0 0">Ekordion</div>
<div style="background:#fff;border:1px solid #E4E9F2;border-top:0;border-radius:0 0 10px 10px;padding:22px 24px;font-size:15px;line-height:1.6">
<p style="margin:0 0 12px"><b>E-posta aboneliğinizi onaylayın</b></p>
<p style="margin:0 0 16px">ekordion.com.tr üzerinden bu adres için e-posta aboneliği istendi. Onaylarsanız hafta içi her sabah Finans Gündemi, Pazar akşamı Haftaya Bakış, Pazartesi ve Cuma analiz yazıları ve ayda bir Bankacılık Monitörü raporu e-posta kutunuza gelir.</p>
<p style="margin:0 0 18px"><a href="${bag}" style="display:inline-block;background:#FF9E1B;color:#0B0E14;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:8px">Aboneliği onayla</a></p>
<p style="margin:0;color:#6B7689;font-size:13px">Bu isteği siz yapmadıysanız hiçbir şey yapmanız gerekmez; onaylanmayan kayıt kendiliğinden silinir.</p></div></div>`;
  const duz = `Ekordion e-posta aboneliğinizi onaylayın\n\nekordion.com.tr üzerinden bu adres için e-posta aboneliği istendi. Onaylamak için:\n${bag}\n\nBu isteği siz yapmadıysanız hiçbir şey yapmanız gerekmez; onaylanmayan kayıt kendiliğinden silinir.`;
  let tamam = false;
  try {
    const y = await fetch("https://api.resend.com/emails", {
      method: "POST",
      headers: { Authorization: `Bearer ${env.RESEND_API_KEY}`, "Content-Type": "application/json", "Idempotency-Key": "abone-onay-" + r.k },
      body: JSON.stringify({ from: A.gonderen, to: [r.e], subject: "Ekordion aboneliğinizi onaylayın", html, text: duz }),
    });
    tamam = y.ok;
    if (!y.ok) console.log("onay e-postası gönderilemedi: HTTP", y.status);
  } catch (e) {
    console.log("onay e-postası gönderilemedi:", e && e.name);
  }
  if (tamam) await sayac(env, gunAnahtari, 2 * 86400);
  return tamam;
}

// ── yönlendirme ─────────────────────────────────────────────────────────────────────────────────────────────────────
async function yonlendir(request, env) {
  const url = new URL(request.url);
  const yol = url.pathname.replace(/\/+$/, "") || "/";
  const M = request.method;
  if (yol === "/abone") return M === "OPTIONS" ? new Response(null, { status: 204, headers: cors(request, env) }) : M === "POST" ? aboneOl(request, env) : metin("Yalnız POST", 405);
  if (yol === "/onay") return M === "GET" ? onaySayfasi(url, env) : M === "POST" ? onayla(url, env) : metin("Desteklenmeyen yöntem", 405);
  if (yol === "/cik") return M === "GET" ? cikisSayfasi(url, env) : M === "POST" ? cik(url, env) : metin("Desteklenmeyen yöntem", 405);
  if (yol === "/liste") return M === "GET" ? liste(request, env) : metin("Yalnız GET", 405);
  if (yol === "/yonetim" || yol.startsWith("/yonetim/")) return yonetim(request, env, yol);
  if (yol === "/") return Response.redirect(ayar(env).site + "/abone.html", 302);
  return sayfa("Sayfa bulunamadı", `<p>Aradığınız sayfa yok. <a href="${esc(ayar(env).site)}/abone.html">E-posta aboneliği</a> sayfasına gidebilirsiniz.</p>`, 404, env);
}

function cors(request, env) {
  const A = ayar(env), o = request.headers.get("origin") || "";
  const izinli = [A.site, "http://localhost:8503", "http://127.0.0.1:8503"];
  return { "access-control-allow-origin": izinli.includes(o) ? o : A.site, "access-control-allow-methods": "POST, OPTIONS",
           "access-control-allow-headers": "content-type", "access-control-max-age": "86400", vary: "Origin" };
}

// Siteden kayıt. Yanıt, adres zaten kayıtlı olsa da aynıdır (kimin abone olduğu dışarıdan sınanamasın).
async function aboneOl(request, env) {
  const C = cors(request, env), A = ayar(env);
  let g = {};
  try { g = await request.json(); } catch (e) { return json({ durum: "gecersiz" }, 400, C); }
  if (g.site) return json({ durum: "onay" }, 200, C);             // gizli alan doluysa bottur: bir şey yapmadan olumlu yanıt
  const e = adresDuzelt(g.eposta);
  if (!e) return json({ durum: "gecersiz" }, 400, C);
  if ((await sayac(env, `ip:${await ipOzeti(request)}:${new Date().toISOString().slice(0, 13)}`, 3700)) > 6) return json({ durum: "cok" }, 429, C);
  const ozet = (await sha(e)).slice(0, 32);
  let r = await kayitOku(env, ozet);
  const simdi = Date.now();
  if (r && r.d === "onayli") return json({ durum: "onay" }, 200, C);
  if (r && r.d === "sirada") return json({ durum: "sira" }, 200, C);
  if (r && r.d === "bekliyor") {
    if (simdi - (r.os || 0) > 10 * 60000 && (r.on || 0) < 3) {    // onay e-postası en çok 10 dakikada bir ve toplam 3 kez yinelenir
      r.og = await onayGonder(env, r); if (r.og) { r.os = simdi; r.on = (r.on || 0) + 1; }
      await kayitYaz(env, ozet, r);
    }
    return json({ durum: "onay" }, 200, C);
  }
  if (r && r.k) await env.ABONE.delete("k:" + r.k);              // çıkmış kayıt yeniden abone oluyor: eski anahtar geçersiz
  r = { e, d: "bekliyor", k: anahtarUret(), s: "site", t: new Date(simdi).toISOString(), to: null, og: false, os: 0 };
  if (say(await hepsi(env)).onayli >= A.sinir) {                  // liste dolu: sıraya al, e-posta gönderme
    r.d = "sirada";
    await kayitYaz(env, ozet, r);
    return json({ durum: "sira" }, 200, C);
  }
  r.og = await onayGonder(env, r); if (r.og) { r.os = simdi; r.on = 1; }
  await kayitYaz(env, ozet, r);
  return json({ durum: "onay" }, 200, C);
}

async function anahtarla(url, env) {
  const k = url.searchParams.get("k") || "";
  if (!/^[0-9a-f]{32}$/.test(k)) return null;
  const ozet = await env.ABONE.get("k:" + k);
  const r = ozet ? await kayitOku(env, ozet) : null;
  return r && r.k === k ? { ozet, r } : null;
}
const gecersiz = (env) => sayfa("Bağlantı geçerli değil", `<p>Bu bağlantı geçersiz ya da süresi dolmuş. <a href="${esc(ayar(env).site)}/abone.html">E-posta aboneliği</a> sayfasından yeniden kayıt olabilirsiniz.</p>`, 404, env);
const dugmeli = (yol, k, yazi) => `<form method="post" action="${yol}?k=${esc(k)}"><button type="submit">${esc(yazi)}</button></form>`;

async function onaySayfasi(url, env) {
  const x = await anahtarla(url, env);
  if (!x || x.r.d === "cikti") return gecersiz(env);
  if (x.r.d === "onayli") return sayfa("Aboneliğiniz zaten onaylı", "<p>Bu adres Ekordion e-postalarını alıyor.</p>", 200, env);
  return sayfa("Aboneliği onaylayın", `<p>Ekordion e-postalarını bu adrese almak için düğmeye basın.</p>${dugmeli("/onay", x.r.k, "Aboneliği onayla")}`, 200, env);
}
async function onayla(url, env) {
  const x = await anahtarla(url, env);
  if (!x || x.r.d === "cikti") return gecersiz(env);
  const { ozet, r } = x;
  if (r.d !== "onayli") {
    if (say(await hepsi(env)).onayli >= ayar(env).sinir) {
      r.d = "sirada";
      await kayitYaz(env, ozet, r);
      return sayfa("Sıraya alındınız", "<p>Liste şu an dolu. Kaydınız sırada; yer açıldığında size yeniden onay e-postası göndereceğiz.</p>", 200, env);
    }
    r.d = "onayli"; r.to = new Date().toISOString();
    await kayitYaz(env, ozet, r);
  }
  return sayfa("Aboneliğiniz onaylandı", "<p>Teşekkürler. Ekordion e-postaları bundan sonra bu adrese gelecek. Her e-postanın altındaki bağlantıyla dilediğiniz zaman çıkabilirsiniz.</p>", 200, env);
}
async function cikisSayfasi(url, env) {
  const x = await anahtarla(url, env);
  if (!x) return gecersiz(env);
  if (x.r.d === "cikti") return sayfa("Abonelikten çıkmışsınız", `<p>Bu adrese artık e-posta göndermiyoruz. Fikir değiştirirseniz <a href="${esc(ayar(env).site)}/abone.html">yeniden abone olabilirsiniz</a>.</p>`, 200, env);
  return sayfa("Abonelikten çıkın", `<p>Ekordion e-postalarını almayı bırakmak için düğmeye basın.</p>${dugmeli("/cik", x.r.k, "Abonelikten çık")}`, 200, env);
}
async function cik(url, env) {
  const x = await anahtarla(url, env);
  if (!x) return gecersiz(env);
  if (x.r.d !== "cikti") {
    x.r.d = "cikti"; x.r.to = new Date().toISOString();
    await kayitYaz(env, x.ozet, x.r);
  }
  return sayfa("Abonelikten çıktınız", `<p>Bu adrese artık e-posta göndermeyeceğiz. Fikir değiştirirseniz <a href="${esc(ayar(env).site)}/abone.html">yeniden abone olabilirsiniz</a>.</p>`, 200, env);
}

// Gönderen iş akışları için: onaylı adresler + çıkış anahtarları. Yalnız gizli anahtarla.
async function liste(request, env) {
  const b = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!env.LISTE_ANAHTARI || !b || !(await esitMi(b, env.LISTE_ANAHTARI))) return json({ hata: "yetkisiz" }, 401);
  const L = await hepsi(env);
  return json({ aboneler: L.filter((x) => x.d === "onayli").map((x) => ({ e: x.e, k: x.k })),
                cikanlar: await Promise.all(L.filter((x) => x.d === "cikti").map((x) => sha(x.e))),       // sabit listedeki adres çıktıysa da gönderilmesin
                sayilar: { ...say(L), sinir: ayar(env).sinir } });
}

// ── yönetim sayfası (site sahibi) ───────────────────────────────────────────────────────────────────────────────────
async function oturumAnahtari(env) { return sha("oturum|" + env.YONETIM_SIFRESI + "|" + (env.LISTE_ANAHTARI || "")); }
async function oturumVar(request, env) {
  const m = /(?:^|;\s*)oturum=(\d+)\.([0-9a-f]{64})/.exec(request.headers.get("cookie") || "");
  if (!m || !env.YONETIM_SIFRESI || Number(m[1]) < Date.now()) return false;
  return esitMi(m[2], await hmac(await oturumAnahtari(env), m[1]));
}
const TR_TARIH = (iso) => (iso ? new Date(new Date(iso).getTime() + 3 * 3600000).toISOString().slice(0, 16).replace("T", " ").replace(/^(\d{4})-(\d{2})-(\d{2})/, "$3.$2.$1") : "");

async function yonetim(request, env, yol) {
  const A = ayar(env), M = request.method;
  if (!env.YONETIM_SIFRESI) return sayfa("Yönetim kapalı", "<p>Yönetim şifresi henüz tanımlanmamış.</p>", 503, env);
  // Form bu sayfadan mı gönderildi (başka bir site sizin adınıza işlem yaptıramasın)? Tarayıcı Origin başlığını her zaman
  // adresle göndermez: Referrer-Policy "no-referrer" iken form gönderiminde "null" yazar (04.12.2026'da giriş bu yüzden
  // reddedildi). O durumda Sec-Fetch-Site: same-origin yeterlidir. İkisi de başka siteyi gösteriyorsa ya da hiçbiri yoksa reddedilir.
  const kaynak = request.headers.get("origin") || "", ayniSite = request.headers.get("sec-fetch-site") === "same-origin";
  if (M === "POST" && !(kaynak === A.kendi || ((kaynak === "" || kaynak === "null") && ayniSite)))
    return sayfa("İstek reddedildi", "<p>Bu istek yönetim sayfasından gelmiyor. Sayfayı yenileyip yeniden deneyin.</p>", 403, env, YONETIM_BASLIK);
  if (yol === "/yonetim/giris" && M === "POST") {
    const ipk = `giris:${await ipOzeti(request)}`;
    if (sayi(await env.ABONE.get(ipk), 0) >= 5) return girisSayfasi(env, "Çok fazla deneme yapıldı. 15 dakika sonra yeniden deneyin.", 429);
    const f = await request.formData();
    if (!String(f.get("sifre") || "")) return girisSayfasi(env, "Şifrenizi yazın.", 400);       // boş gönderim deneme sayılmaz
    if (!(await esitMi(String(f.get("sifre") || ""), env.YONETIM_SIFRESI))) {
      await sayac(env, ipk, 900);
      return girisSayfasi(env, "Şifre yanlış.", 401);
    }
    const son = String(Date.now() + 12 * 3600000);
    return new Response(null, { status: 303, headers: { location: "/yonetim", "set-cookie": `oturum=${son}.${await hmac(await oturumAnahtari(env), son)}; Path=/yonetim; HttpOnly; Secure; SameSite=Strict; Max-Age=43200`, "cache-control": "no-store" } });
  }
  if (!(await oturumVar(request, env))) return M === "GET" ? girisSayfasi(env) : new Response(null, { status: 303, headers: { location: "/yonetim" } });
  if (M === "GET" && yol === "/yonetim") {
    const q = new URL(request.url).searchParams, ozetler = (ad) => (q.get(ad) || "").split(",").filter((x) => /^[0-9a-f]{32}$/.test(x)).slice(0, 200);
    return yonetimSayfasi(env, q.get("m"), ozetler("y"), ozetler("s"));
  }
  if (M !== "POST") return metin("Desteklenmeyen yöntem", 405);
  const f = await request.formData();
  let ileti = "", ek = "";                                         // ek: az önce eklenen / silinen kayıtların özetleri (aşağıya bakın)
  if (yol === "/yonetim/ekle") {
    const yeniler = [];
    const adaylar = String(f.get("adresler") || "").split(/[\s,;]+/).filter(Boolean);
    let eklendi = 0, vardi = 0, gecersizdi = 0, dolu = 0;
    let onayli = say(await hepsi(env)).onayli;
    for (const ham of adaylar.slice(0, 200)) {
      const e = adresDuzelt(ham);
      if (!e) { gecersizdi++; continue; }
      const ozet = (await sha(e)).slice(0, 32);
      let r = await kayitOku(env, ozet);
      if (r && r.d === "onayli") { vardi++; continue; }
      if (onayli >= A.sinir) { dolu++; continue; }
      if (r && r.k) await env.ABONE.delete("k:" + r.k);
      const simdi = new Date().toISOString();
      r = { e, d: "onayli", k: anahtarUret(), s: "elle", t: (r && r.t) || simdi, to: simdi, og: false, os: 0 };
      await kayitYaz(env, ozet, r);
      eklendi++; onayli++; yeniler.push(ozet);
    }
    if (yeniler.length) ek = "&y=" + yeniler.join(",");
    ileti = `${eklendi} adres eklendi` + (vardi ? `, ${vardi} adres zaten listedeydi` : "") + (gecersizdi ? `, ${gecersizdi} adres geçersizdi` : "") + (dolu ? `, ${dolu} adres liste dolu olduğu için eklenemedi` : "") + ".";
  } else if (yol === "/yonetim/sil") {
    const ozet = String(f.get("ozet") || "");
    if (/^[0-9a-f]{32}$/.test(ozet)) { await kayitSil(env, ozet, await kayitOku(env, ozet)); ileti = "Adres silindi."; ek = "&s=" + ozet; }
  } else if (yol === "/yonetim/cikis") {
    return new Response(null, { status: 303, headers: { location: "/yonetim", "set-cookie": "oturum=; Path=/yonetim; HttpOnly; Secure; SameSite=Strict; Max-Age=0" } });
  } else return metin("Bilinmeyen işlem", 404);
  return new Response(null, { status: 303, headers: { location: "/yonetim?m=" + encodeURIComponent(ileti) + ek, "cache-control": "no-store" } });
}
// Yönetim sayfalarında adres çubuğunda gizli anahtar yoktur; "same-origin" ile tarayıcı form gönderiminde Origin'i doğru yazar.
const YONETIM_BASLIK = { "referrer-policy": "same-origin" };
function girisSayfasi(env, hata, kod) {
  return sayfa("Yönetim girişi", `${hata ? `<div class="uyari">${esc(hata)}</div>` : ""}<form method="post" action="/yonetim/giris">
<input type="password" name="sifre" placeholder="Yönetim şifresi" autocomplete="current-password" required autofocus><button type="submit">Giriş</button></form>`, kod || 200, env, YONETIM_BASLIK);
}
// Depo (KV) yeni yazılan kaydı LİSTELEMEYE birkaç saniye gecikmeyle yansıtır; tek kaydı doğrudan okumak ise hemen sonuç verir.
// Bu yüzden az önce eklenen kayıtlar (yeniler) doğrudan okunup listeye katılır, az önce silinenler (silinenler) listeden düşülür —
// yoksa "ekledim ama listede yok" görünür (04.12.2026'da öyle oldu; kayıt yazılmıştı, liste geç gösterdi).
async function yonetimSayfasi(env, ileti, yeniler = [], silinenler = []) {
  const A = ayar(env);
  let L = (await hepsi(env)).filter((x) => !silinenler.includes(x.ozet));
  for (const ozet of yeniler) {
    if (L.some((x) => x.ozet === ozet)) continue;
    const r = await kayitOku(env, ozet);
    if (r) L.push({ ozet, ...ust(r) });
  }
  L = L.sort((a, b) => ((a.to || a.t) < (b.to || b.t) ? 1 : -1));
  const S = say(L);
  const AD = { onayli: "onaylı", bekliyor: "onay bekliyor", sirada: "sırada", cikti: "çıktı" };
  const satirlar = L.map((x) => `<tr><td>${esc(x.e)}</td><td><span class="rozet ${esc(x.d)}">${esc(AD[x.d] || x.d)}</span></td><td>${x.s === "elle" ? "siz eklediniz" : "siteden"}</td><td>${esc(TR_TARIH(x.to || x.t))}</td>
<td><form method="post" action="/yonetim/sil" style="margin:0"><input type="hidden" name="ozet" value="${esc(x.ozet)}"><button class="ikincil" type="submit">Sil</button></form></td></tr>`).join("");
  const govde = `${ileti ? `<div class="uyari">${esc(ileti)}</div>` : ""}
<p><b>${S.onayli}</b> onaylı abone (sınır ${A.sinir}) · ${S.bekliyor} onay bekliyor · ${S.sirada} sırada · ${S.cikti} çıkmış</p>
${S.onayli >= A.sinir ? '<div class="uyari">Liste dolu: yeni kayıtlar sıraya alınıyor. Sınırı yükseltmek için e-posta servisinin ücretli planı gerekir.</div>' : ""}
<form method="post" action="/yonetim/ekle"><p style="margin-bottom:6px"><b>Adres ekle</b> <span class="not">— bir ya da birden çok adres; boşluk, virgül ya da satırla ayırın. Onay e-postası gitmez, doğrudan listeye girer.</span></p>
<textarea name="adresler" rows="3" placeholder="ornek@kurum.com" required></textarea><button type="submit">Listeye ekle</button></form>
<p class="not" style="margin-top:14px">Listeyi yenilediğinizde yeni kayıtların görünmesi birkaç saniye sürebilir. Eklediğiniz kişiler de her e-postanın altındaki bağlantıyla kendileri çıkabilir. “Çıktı” durumundaki adrese siz yeniden eklemedikçe e-posta gitmez.</p>
<div style="overflow-x:auto;margin-top:8px"><table><tr><th>Adres</th><th>Durum</th><th>Kaynak</th><th>Tarih</th><th></th></tr>${satirlar || '<tr><td colspan="5" class="not">Henüz kayıt yok.</td></tr>'}</table></div>
<form method="post" action="/yonetim/cikis" style="margin-top:16px"><button class="ikincil" type="submit">Oturumu kapat</button></form>`;
  return sayfa("Abone listesi", govde, 200, env, YONETIM_BASLIK);
}

// ── saatlik iş ──────────────────────────────────────────────────────────────────────────────────────────────────────
// Onay e-postası gönderilememiş kayıtları (günlük pay dolmuştu ya da servis yanıt vermedi) yeniden dener; yer açıldıysa
// sıradakileri onay bekleyene alır; 14 gündür onaylanmamış kayıtları siler.
async function saatlik(env) {
  const A = ayar(env);
  const L = (await hepsi(env)).sort((a, b) => (a.t < b.t ? -1 : 1));
  let onayli = say(L).onayli, gonderilen = 0, silinen = 0;
  let bekleyen = L.filter((x) => x.d === "bekliyor").length;
  for (const x of L) {
    if (x.d === "bekliyor" && Date.now() - new Date(x.t).getTime() > 14 * GUN) {
      await kayitSil(env, x.ozet, x); silinen++; bekleyen--;
      continue;
    }
    const r = (x.d === "bekliyor" && !x.og) || (x.d === "sirada" && onayli + bekleyen < A.sinir) ? await kayitOku(env, x.ozet) : null;
    if (!r) continue;
    if (r.d === "sirada") { r.d = "bekliyor"; r.t = new Date().toISOString(); bekleyen++; }
    r.og = await onayGonder(env, r);
    if (r.og) { r.os = Date.now(); r.on = (r.on || 0) + 1; gonderilen++; }
    await kayitYaz(env, x.ozet, r);
    if (!r.og) break;                                             // günlük pay doldu ya da servis yanıt vermiyor: sonraki saate kalır
  }
  console.log(`saatlik: ${gonderilen} onay e-postası gönderildi, ${silinen} süresi dolmuş kayıt silindi`);
}
