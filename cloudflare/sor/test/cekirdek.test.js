import test from "node:test";
import assert from "node:assert/strict";
import Anthropic from "@anthropic-ai/sdk";
import { cevapla, olaylariSuz, seriOzeti, planSemasi, planSistemi, SoruHatasi, kucuk } from "../src/cekirdek.js";
import isleyici from "../src/index.js";
import { getir, sahteIstemci, bosSuzgec } from "./sahte.js";

const BUGUN = "2026-11-29";
const tumOlaylar = async () => {
  const k = await getir("katalog.json");
  return (await Promise.all(Object.keys(k.olay_yillari).map((y) => getir(`olay/${y}.json`)))).flat();
};

test("Türkçe küçük harf", () => {
  assert.equal(kucuk("İNDİRİLDİ IŞIK"), "indirildi ışık");
});

test("faiz indirimleri kodla sayılır: 2025'ten beri 8", async () => {
  const s = olaylariSuz(await tumOlaylar(), { ...bosSuzgec, kurum: ["TCMB"], konu: ["faiz"], baslangic: "2025-01-01", baslik_anahtar: ["politika faizi", "indirildi"] });
  assert.equal(s.length, 8);
  assert.ok(s.every((o) => /indirildi/.test(o.baslik) && o.tarih >= "2025-01-01"));
  const artirim = olaylariSuz(await tumOlaylar(), { ...bosSuzgec, kurum: ["TCMB"], konu: ["faiz"], baslangic: "2025-01-01", baslik_anahtar: ["politika faizi", "yükseltildi"] });
  // 17.04.2025 (%42,5 → %46) ve 20.03.2025 ara toplantısı (gecelik borç verme yükseldi, politika faizi sabit): başlık
  // süzgeci ikisini de getirir; hangisinin "politika faizi artırımı" olduğunu yanıt adımı kayıtlara bakarak ayırır.
  assert.equal(artirim.length, 2);
  assert.ok(artirim.some((o) => o.baslik.startsWith("PPK ara toplantısı")));
});

test("metin anahtarı: herhangi biri yeter; kurum ve tarih süzer", async () => {
  const s = olaylariSuz(await tumOlaylar(), { ...bosSuzgec, kurum: ["SPK"], baslangic: "2026-09-01", metin_anahtar: ["tasfiye", "tefas"] });
  assert.ok(s.length >= 8, `beklenen ≥ 8, bulunan ${s.length}`);
  assert.ok(s.every((o) => o.kurum === "SPK" && o.tarih >= "2026-09-01"));
});

test("seri özeti: son bir yıl, puan değişimi, uç değerler", async () => {
  const k = await getir("katalog.json");
  const meta = k.seriler.find((s) => s.id === "kredi_buyume");
  const o = seriOzeti(meta, await getir("seri/kredi_buyume.json"), "2025-11-29", "");
  assert.equal(o.birim, "%");
  assert.match(o.degisim, /puan$/);
  assert.equal(o.degisim_yuzde, undefined); // yüzde serisinde yüzde değişim verilmez
  assert.ok(o.noktalar.length <= 31 && o.gozlem_sayisi > 40);
  assert.ok(o.en_yuksek.deger >= o.son_deger.deger && o.en_dusuk.deger <= o.son_deger.deger);
  const duzey = seriOzeti(k.seriler.find((s) => s.id === "rezerv_brut"), await getir("seri/rezerv_brut.json"), "2025-11-29", "");
  assert.equal(typeof duzey.degisim_yuzde, "number");
  const bos = seriOzeti(meta, await getir("seri/kredi_buyume.json"), "2030-01-01", "");
  assert.match(bos.hata, /veri yok/);
  const ceyrek = seriOzeti(k.seriler.find((s) => s.id === "gsyh_buyume"), await getir("seri/gsyh_buyume.json"), "2025-01-01", "");
  assert.ok(ceyrek.gozlem_sayisi >= 4 && ceyrek.ilk_deger.tarih.startsWith("2025"));
});

test("plan şeması ve istemi katalogdan üretilir", async () => {
  const k = await getir("katalog.json");
  const sema = planSemasi(k);
  assert.ok(sema.properties.seriler.items.properties.id.enum.includes("kredi_buyume"));
  assert.ok(sema.properties.duzenleme.properties.konu.items.enum.includes("faiz"));
  const ist = planSistemi(k, BUGUN);
  assert.ok(ist.includes("kredi_buyume") && ist.includes(BUGUN) && ist.includes("2021–2026"));
});

test("uçtan uca: düzenleme sorusu — sayı koddan, uydurma kimlik süzülür", async () => {
  const istemci = sahteIstemci([
    { tur: "duzenleme", duzenleme: { ...bosSuzgec, kurum: ["TCMB"], konu: ["faiz"], baslangic: "2025-01-01", baslik_anahtar: ["politika faizi", "indirildi"] }, seriler: [], piyasa: false, neden: "" },
    (istek) => {
      const kayit = JSON.parse(istek.messages[0].content.split("GETİRİLEN KAYITLAR:\n")[1]);
      assert.equal(kayit.duzenleme.eslesen_sayisi, 8);
      assert.ok(kayit.duzenleme.kayitlar[0].detay, "az kayıtta detay gider");
      return { yanit: `2025'ten beri **${kayit.duzenleme.eslesen_sayisi}** faiz indirimi yapıldı.`, olay_idleri: [kayit.duzenleme.kayitlar[0].id, "uydurma-kimlik"], seri_idleri: ["yok"] };
    },
  ]);
  const s = await cevapla({ soru: "2025'ten beri kaç kere faiz indirimi oldu?", istemci, getir, bugun: BUGUN });
  assert.equal(s.tur, "duzenleme");
  assert.match(s.yanit, /\*\*8\*\*/);
  assert.equal(s.olaylar.length, 1);
  assert.equal(s.olaylar[0].id, "tcmb-2025-05");
  assert.deepEqual(s.seriler, []);
  assert.match(s.arama, /TCMB · Faiz ve likidite · 01\.01\.2025 sonrası · başlıkta: politika faizi \+ indirildi → 8 kayıt/);
  assert.equal(istemci.cagrilar.length, 2);
  assert.equal(istemci.cagrilar[0].fallbacks, "default");
  assert.equal(istemci.cagrilar[0].output_config.format.type, "json_schema");
  assert.equal(istemci.cagrilar[0].model, "claude-opus-5-5");
});

test("uçtan uca: veri sorusu — seri özeti ve sayfa bağlantısı", async () => {
  const istemci = sahteIstemci([
    { tur: "veri", duzenleme: bosSuzgec, seriler: [{ id: "kredi_buyume", baslangic: "2025-11-29", bitis: "" }, { id: "kredi_buyume", baslangic: "", bitis: "" }], piyasa: false, neden: "" },
    (istek) => {
      const kayit = JSON.parse(istek.messages[0].content.split("GETİRİLEN KAYITLAR:\n")[1]);
      assert.equal(kayit.seriler.length, 1, "aynı seri iki kez istenirse bir kez getirilir");
      assert.equal(kayit.duzenleme, undefined);
      return { yanit: "Kredi büyümesi geriledi.", olay_idleri: [], seri_idleri: ["kredi_buyume"] };
    },
  ]);
  const s = await cevapla({ soru: "Kredi büyümesi son 1 yılda nasıl değişti?", istemci, getir, bugun: BUGUN });
  assert.deepEqual(s.seriler, [{ id: "kredi_buyume", ad: "Toplam kredi büyümesi (13 haftalık, yıllıklandırılmış, kur etkisinden arındırılmış)", sayfa: "tcmb-faiz.html", sayfa_ad: "Para Politikası & Beklentiler" }]);
});

test("kapsam dışı soru: ikinci model çağrısı yapılmaz", async () => {
  const istemci = sahteIstemci([{ tur: "kapsam_disi", duzenleme: bosSuzgec, seriler: [], piyasa: false, neden: "tavsiye" }]);
  const s = await cevapla({ soru: "Dolar alayım mı?", istemci, getir, bugun: BUGUN });
  assert.equal(s.tur, "kapsam_disi");
  assert.equal(istemci.cagrilar.length, 1);
  assert.match(s.yanit, /yatırım tavsiyesi vermez/);
});

test("başlık süzgeci tutmazsa aynı kökler metinde aranır", async () => {
  const istemci = sahteIstemci([
    { tur: "duzenleme", duzenleme: { ...bosSuzgec, kurum: ["BDDK"], baslik_anahtar: ["bağımsız denetime tabi"] }, seriler: [], piyasa: false, neden: "" },
    (istek) => {
      const kayit = JSON.parse(istek.messages[0].content.split("GETİRİLEN KAYITLAR:\n")[1]);
      assert.ok(kayit.duzenleme.eslesen_sayisi > 0);
      assert.match(kayit.duzenleme.not, /metnin tamamında arandı/);
      return { yanit: "…", olay_idleri: [], seri_idleri: [] };
    },
  ]);
  const s = await cevapla({ soru: "YP varlığı kısıtı ne zaman geldi?", istemci, getir, bugun: BUGUN });
  assert.match(s.arama, /metinde:/);
});

test("model reddi ve yedek özelliği yokken yeniden deneme", async () => {
  await assert.rejects(
    cevapla({ soru: "bir soru", istemci: sahteIstemci([{ stop_reason: "refusal", content: [] }]), getir, bugun: BUGUN }),
    (e) => e instanceof SoruHatasi && e.kod === "ret",
  );
  // ilk çağrı (beta + fallbacks) 400 verirse yedeksiz çağrı denenir
  const hata = new Anthropic.BadRequestError(400, { type: "error" }, "fallbacks desteklenmiyor", new Headers());
  let n = 0;
  const istemci = sahteIstemci([() => (n++ === 0 ? hata : { tur: "kapsam_disi", duzenleme: bosSuzgec, seriler: [], piyasa: false, neden: "" })]);
  const s = await cevapla({ soru: "merhaba dünya", istemci, getir, bugun: BUGUN });
  assert.equal(s.tur, "kapsam_disi");
  assert.equal(istemci.cagrilar.length, 2);
  assert.equal(istemci.cagrilar[1].fallbacks, undefined);
});

test("soru uzunluğu sınırları", async () => {
  await assert.rejects(cevapla({ soru: "a", istemci: sahteIstemci([]), getir, bugun: BUGUN }), (e) => e.kod === "kisa");
  await assert.rejects(cevapla({ soru: "x".repeat(301), istemci: sahteIstemci([]), getir, bugun: BUGUN }), (e) => e.kod === "uzun");
});

// ── Worker girişi: model çağrısından önceki korumalar ──
const istekYap = (govde, basliklar = {}, yontem = "POST", yol = "/sor") =>
  new Request("https://sor.example" + yol, { method: yontem, headers: { "content-type": "application/json", ...basliklar }, body: yontem === "POST" ? JSON.stringify(govde) : undefined });
const KOKEN = { Origin: "https://ekordion.com.tr" };

test("giriş: köken, yöntem ve yapılandırma denetimleri", async () => {
  assert.equal((await isleyici.fetch(istekYap({ soru: "faiz kaç?" }, { Origin: "https://baska.site" }), { ANTHROPIC_API_KEY: "x" })).status, 403);
  assert.equal((await isleyici.fetch(istekYap({ soru: "faiz kaç?" }), { ANTHROPIC_API_KEY: "x" })).status, 403); // Origin yok
  const on = await isleyici.fetch(istekYap(null, KOKEN, "OPTIONS"), {});
  assert.equal(on.status, 204);
  assert.equal(on.headers.get("access-control-allow-origin"), "https://ekordion.com.tr");
  assert.equal((await isleyici.fetch(istekYap({ soru: "faiz kaç?" }, KOKEN), {})).status, 503); // anahtar yok
  assert.equal((await isleyici.fetch(istekYap({ soru: "a" }, KOKEN), { ANTHROPIC_API_KEY: "x" })).status, 400);
  assert.equal((await isleyici.fetch(istekYap({ soru: "x".repeat(400) }, KOKEN), { ANTHROPIC_API_KEY: "x" })).status, 400);
  assert.equal((await isleyici.fetch(istekYap(null, KOKEN, "GET", "/baska"), {})).status, 404);
  const saglik = await isleyici.fetch(istekYap(null, {}, "GET", "/"), {});
  assert.deepEqual(await saglik.json(), { durum: "hazir" });
});

test("giriş: sayaç bağlı değilse servis kapalı kalır (sınırsız masrafa karşı)", async () => {
  const r = await isleyici.fetch(istekYap({ soru: "faiz kaç?" }, KOKEN), { ANTHROPIC_API_KEY: "x" });
  assert.equal(r.status, 503);
  assert.equal((await r.json()).kod, "sayac");
});

test("giriş: günlük ve IP sınırı dolunca 429 (model çağrılmaz)", async () => {
  const kv = (dolu) => ({ get: async (a) => (a.startsWith(dolu) ? "999" : "0"), put: async () => { throw new Error("yazılmamalı"); } });
  for (const [dolu, kod] of [["gun:", "gun"], ["ip:", "ip"]]) {
    const r = await isleyici.fetch(istekYap({ soru: "faiz kaç?" }, { ...KOKEN, "CF-Connecting-IP": "1.2.3.4" }), { ANTHROPIC_API_KEY: "x", SAYAC: kv(dolu) });
    assert.equal(r.status, 429);
    assert.equal((await r.json()).kod, kod);
  }
});
