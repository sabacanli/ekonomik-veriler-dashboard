// cloudflare/gundem-tetik.js çizelge sınaması (ağ yok):  node kontrol/tetik_sinama.mjs
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const d = mkdtempSync(join(tmpdir(), "tetik-"));
writeFileSync(join(d, "t.mjs"), readFileSync(new URL("../cloudflare/gundem-tetik.js", import.meta.url), "utf8"));
const { karar } = await import(join(d, "t.mjs"));
let kalan = 0, n = 0;
const tr = (gunTarih, saat) => Date.parse(`${gunTarih}T${saat}:00+03:00`);
const bak = (ad, zaman, beklenen) => {
  const k = karar(zaman).map(x => x.is.replace(".yml", "") + (x.girdiler ? `:${x.girdiler.tur}:${x.girdiler.bulten}` : "")).sort().join(",");
  n++; if (k !== beklenen) { kalan++; console.log(`✗ ${ad}: beklenen [${beklenen}] gelen [${k}]`); }
};
// 18.12.2026 Cuma · 19.12 Cumartesi · 20.12 Pazar
bak("Cuma 07:50 günlük bülten", tr("2026-12-18", "07:50"), "gundem:gunluk:evet");
bak("Cumartesi 07:50 bülten yalnız site", tr("2026-12-19", "07:50"), "gundem:gunluk:hayir");
bak("Pazar 19:00 haftalık", tr("2026-12-20", "19:00"), "gundem:haftalik:evet");
bak("Cuma 13:35 fon", tr("2026-12-18", "13:35"), "fon");
bak("Cumartesi 13:35 fon yok", tr("2026-12-19", "13:35"), "");
bak("Cuma 14:35 veri", tr("2026-12-18", "14:35"), "veri-guncelle");
bak("Cumartesi 14:35 veri yok", tr("2026-12-19", "14:35"), "");
bak("Cuma 19:35 tahvil", tr("2026-12-18", "19:35"), "ozel-sektor-tahvilleri");
bak("Pazar 19:35 tahvil (bülten DEĞİL)", tr("2026-12-20", "19:35"), "ozel-sektor-tahvilleri");
bak("23:05 Resmî Gazete", tr("2026-12-18", "23:05"), "resmi-gazete");
bak("23:35 tahvil + Resmî Gazete", tr("2026-12-18", "23:35"), "ozel-sektor-tahvilleri,resmi-gazete");
bak("03:05 Resmî Gazete", tr("2026-12-19", "03:05"), "resmi-gazete");
bak("03:35 iş yok", tr("2026-12-19", "03:35"), "");
bak("07:35 iş yok (bülten başlamaz)", tr("2026-12-18", "07:35"), "");
bak("08:05 iş yok (bülten başlamaz)", tr("2026-12-18", "08:05"), "");
bak("Pazar 17:05 / 18:35 iş yok", tr("2026-12-20", "18:35"), "");
bak("yanlış yazılmış tetik 11:00 → hiçbir şey", tr("2026-12-18", "11:00"), "");
bak("yanlış yazılmış tetik 22:30 → hiçbir şey", tr("2026-12-18", "22:30"), "");
bak("eski öğleden sonra tetiği 14:40", tr("2026-12-18", "14:40"), "veri-guncelle");
// Bir hafta boyunca yarım saatlik tetik: bülten hiç başlamamalı; günlük iş sayıları
let bulten = 0, sayim = {};
for (let t = tr("2026-12-14", "00:05"); t < tr("2026-12-21", "00:05"); t += 30 * 60000)
  for (const k of karar(t)) { if (k.is === "gundem.yml") bulten++; sayim[k.is] = (sayim[k.is] || 0) + 1; }
n++; if (bulten) { kalan++; console.log("✗ yarım saatlik tetik bülten başlattı"); }
const bekle = { "veri-guncelle.yml": 5, "fon.yml": 5, "ozel-sektor-tahvilleri.yml": 21, "resmi-gazete.yml": 63 };
n++; if (JSON.stringify(Object.entries(sayim).sort()) !== JSON.stringify(Object.entries(bekle).sort())) { kalan++; console.log("✗ haftalık sayım", sayim); }
console.log(kalan ? `SONUÇ: ${kalan} DENETİM KALDI (${n} denetim)` : `SONUÇ: hepsi geçti (${n} denetim)`);
process.exit(kalan ? 1 : 0);
