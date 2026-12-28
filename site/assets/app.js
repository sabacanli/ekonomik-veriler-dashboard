/* Ekonomik Veriler — ortak yardımcılar */

/* ── Tema: "acik" (TCMB sunum dili — varsayılan) / "koyu" (Bloomberg) ──
   Tercih localStorage'da; sayfa <head>'indeki küçük betik koyu temayı boyamadan önce uygular. */
const TEMA_AD = (function () {
  try { const t = localStorage.getItem("ekordion-tema"); if (t === "koyu" || t === "acik") return t; } catch (e) {}
  return "acik";
})();
if (TEMA_AD === "koyu") document.documentElement.setAttribute("data-theme", "koyu");
else document.documentElement.removeAttribute("data-theme");
const ACIK_TEMA = TEMA_AD === "acik";
function temaDegistir() {
  try { localStorage.setItem("ekordion-tema", ACIK_TEMA ? "koyu" : "acik"); } catch (e) {}
  location.reload();
}

/* ── Menü ──
   Düzen: Ana Sayfa · GÜNDEM (günlük / haftalık içerik) · VERİLER (konu grupları, katlanır) · ARAÇLAR.
   E-posta aboneliği menü listesinde DEĞİLDİR; kenar çubuğunun altında ayrı düğmedir (ABONE).
   Yeni sayfa eklerken konusuna uyan gruba ekle; hiçbirine uymuyorsa yeni grup aç — başlıksız düz listeye sayfa ekleme
   (kullanıcı 04.12.2026: "alakasız analizler alt alta … biraz profesyonel olsun"). */
const NAV = [
  { href: "index.html", label: "Ana Sayfa" },

  { head: "GÜNDEM" },
  { href: "gundem.html", label: "Finans Gündemi" },
  { href: "haftalik.html", label: "Haftanın Veri Özeti" },    // 05.12.2026: adı "Haftalık Veriler"di; "BDDK Haftalık Veriler"le karışmasın diye değişti
  { href: "piyasa-defteri.html", label: "Piyasa Defteri" },
  { href: "analiz.html", label: "Analiz Yazıları" },
  { href: "duzenlemeler.html", label: "Düzenleme Çizelgesi" },
  { href: "resmi-gazete.html", label: "Resmî Gazete Takibi" },
  { href: "yillik-takvim.html", label: "2027 Takvimi" },          // 21.12.2026: yazdırılıp asılan yıllık takvim (takvim/yillik.py)

  { head: "VERİLER" },
  { group: "TCMB ve Para Politikası", items: [
    { href: "tcmb-faiz.html", label: "Para Politikası & Beklentiler" },
    { href: "ppk-metin.html", label: "PPK Metin Karşılaştırma" },
    { href: "enflasyon-raporu.html", label: "Enflasyon Raporu Tahminleri" },
    { href: "net-rezerv.html", label: "TCMB Rezervleri" },
    { href: "tcmb-alim.html", label: "TCMB Doğrudan Alım" },
  ] },
  { group: "Enflasyon ve Faizler", items: [
    { href: "enflasyon.html", label: "TÜFE Enflasyon" },
    { href: "kredi.html", label: "Kredi Faizleri" },
    { href: "mevduat.html", label: "Mevduat Faizleri" },
  ] },
  { group: "Büyüme ve İstihdam", items: [
    { href: "reel-ekonomi.html", label: "Reel Ekonomi Göstergeleri" },
  ] },
  { group: "Dış Denge ve Döviz", items: [
    { href: "cari.html", label: "Cari Denge" },
    { href: "tcmb-stok.html", label: "Yabancı Menkul Kıymet Stoku" },
    { href: "carry-trade.html", label: "Carry Trade Monitörü" },
    { href: "dth.html", label: "Yabancı Para Hareketi" },
    { href: "dolarizasyon.html", label: "Dolarizasyon" },
  ] },
  { group: "Kamu Maliyesi", items: [
    { href: "butce.html", label: "Bütçe Dengesi" },
    { href: "nakit.html", label: "Hazine Nakit Gerçekleşmeleri" },
    { href: "ic-borc.html", label: "İç Borç Stoku" },
    { href: "hazine.html", label: "Hazine İhale Verileri" },
  ] },
  { group: "Sermaye Piyasaları", items: [
    { href: "ozel-sektor-tahvilleri.html", label: "Özel Sektör Tahvilleri" },
    { href: "fonlar.html", label: "Yatırım Fonları" },
  ] },
  { group: "Dünya Ekonomileri", items: [
    { href: "dunya.html", label: "Ülke Karşılaştırma" },
  ] },
  { group: "Banka Bilanço Analizi", items: [      // grup adını kullanıcı koydu
    { href: "bddk.html", label: "BDDK Haftalık Veriler" },
    { href: "bankacilik.html", label: "Bankacılık Monitörü" },
    { href: "banka-kar.html", label: "Banka Kârlılık Analizi", items: [   // sayfa içi sekmeler (hash)
      { hash: "#genel", label: "Genel Bakış" }, { hash: "#ozettablo", label: "Özet Tablo" }, { hash: "#rapor", label: "Çeyrek Raporu" }, { hash: "#rasyolar", label: "Rasyolar" }, { hash: "#karsilastirma", label: "Banka Karşılaştırma" },
      { hash: "#zaman", label: "Zaman Serisi" }, { hash: "#odak", label: "Banka Odak" }, { hash: "#bolumler", label: "Faaliyet Bölümleri" },
      { hash: "#portfoy", label: "Menkul Kıymet Portföyü" },
    ] },
    { href: "banka-turev.html", label: "Peer Grup Türev Analizi" },
  ] },

  { head: "ARAÇLAR" },
  { href: "atolye.html", label: "Grafik Atölyesi" },
  { group: "Finansal Hesaplar", items: [
    { href: "hesap-kredi.html", label: "Kredi Hesaplama" },
    { href: "hesap-mevduat.html", label: "Mevduat / Stopaj" },
    { href: "hesap-maas.html", label: "Maaş Hesaplama" },
    { href: "hesap-tahvil.html", label: "Tahvil Hesaplama" },
  ] },
];
const ABONE = { href: "abone.html", label: "E-posta Aboneliği" };   // kenar çubuğunun altındaki düğme
const YOUTUBE = { href: "https://www.youtube.com/@ekordion", label: "YouTube Kanalı" };   // abonelik düğmesinin altında; yeni sekmede açılır (06.12.2026)

/* Seri renkleri — temaya göre. Açık tema TCMB paleti: kırmızı ana seri, lacivert ikinci seri,
   açık mavi / bej / gri yardımcı; yeşil yalnız "fazla/artış" anlamı için. */
const C = ACIK_TEMA ? {
  toplam: "#1C3044", hisse: "#D40031", kesin: "#5E8BC5", dolayli: "#A7C0E0",
  ost: "#9AA4B2", euro: "#B99464", line: "#9AA4B2",
  altin: "#B99464", doviz: "#1C3044", tuzel: "#5E8BC5", gercek: "#D40031",
  amber: "#D40031", green: "#2E7D5B", red: "#D40031",
} : {
  toplam: "#4C9AFF", hisse: "#ED7D31", kesin: "#3D7BE0", dolayli: "#6FD1FF",
  ost: "#9AA4B2", euro: "#4CAF7D", line: "#9AA4B2",
  altin: "#FF9E1B", doviz: "#26C281", tuzel: "#4FC3F7", gercek: "#E64980",
  amber: "#FF9E1B", green: "#26C281", red: "#FF5A5F",
};
/* Sayfalarda ad verilerek kullanılan ek kategorik renkler (tür/yöntem kırılımları) */
const PAL = ACIK_TEMA ? {
  mavi: "#1C3044", mor: "#5E8BC5", cyan: "#A7C0E0", yesil: "#2E7D5B", turuncu: "#B99464",
  sari: "#C9A227", pembe: "#D40031", lacivert: "#1C3044", gri: "#9AA4B2", kirmizi: "#D40031", amber: "#D40031",
} : {
  mavi: "#4C9AFF", mor: "#B98AFF", cyan: "#6FD1FF", yesil: "#4CAF7D", turuncu: "#ED7D31",
  sari: "#E8C468", pembe: "#FF7A80", lacivert: "#3D7BE0", gri: "#9AA4B2", kirmizi: "#FF5A5F", amber: "#FF9E1B",
};
/* Etiket yazı tipi: açık temada Open Sans kalın (TCMB değer etiketleri), koyuda Plex Mono */
const ANN_FONT = ACIK_TEMA ? { family: "'Open Sans', sans-serif", weight: 700 } : { family: "'IBM Plex Mono', monospace" };

/* ── Kenar çubuğu ── */
const SIMGE = {   // satır içi SVG: her işletim sisteminde aynı görünür (emoji değil)
  oynat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="4"/><path d="m10 9.5 4.5 2.5-4.5 2.5z" fill="currentColor"/></svg>',
  zarf: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 7.5 8.5 6 8.5-6"/></svg>',
  ay: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/></svg>',
  gunes: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>',
};
function renderShell() {
  const here = (location.pathname.split("/").pop() || "index.html");
  const side = document.getElementById("sidebar");
  if (!side) return;
  function bag(href, label, etkin) {
    return "<a" + (etkin ? ' class="active" aria-current="page"' : "") + ' href="' + href + '">' + label + "</a>";
  }
  function oku(anahtar) { try { return sessionStorage.getItem(anahtar); } catch (e) { return null; } }
  side.innerHTML =
    '<a class="brand" href="index.html">Ekonomik Veriler</a>' +
    '<div class="brand-sub">Piyasa analiz platformu</div>' +
    '<div class="ara"><input type="search" id="araKutu" placeholder="Grafik ya da sayfa ara…" autocomplete="off" spellcheck="false" aria-label="Sitede ara">' +
    '<div class="ara-sonuc" id="araSonuc" hidden></div></div>' +
    '<nav class="nav" aria-label="Site menüsü">' +
    NAV.map(function (n) {
      if (n.head) return '<span class="nav-head">' + n.head + "</span>";
      if (n.group) {
        const icinde = n.items.some(function (i) { return i.href === here; });
        // Site açıldığında gruplar kapalı gelir (kullanıcı isteği). Tek istisna: açık olan sayfanın grubu — ziyaretçi nerede
        // olduğunu ve komşu sayfaları görsün. Aynı sekme oturumunda elle açılan grup açık, elle kapatılan kapalı kalır.
        const kayit = oku("ekordion-nav-" + n.group);
        const acik = kayit === "1" || (kayit === null && icinde);
        return '<div class="nav-grp' + (acik ? " open" : "") + (icinde ? " has-active" : "") + '" data-grp="' + n.group + '">' +
          '<button type="button" class="nav-grp-btn" aria-expanded="' + (acik ? "true" : "false") + '"><span>' + n.group + '</span><span class="chev"></span></button>' +
          '<div class="nav-sub">' + n.items.map(function (i) {
            const act = i.href === here;
            if (i.items) {   // üçüncü düzey: aynı sayfanın hash sekmeleri; ok düğmesiyle açılır/kapanır (her yüklemede kapalı gelir)
              const acik2 = oku("ekordion-nav-item-" + i.href) === "1";
              return '<div class="nav-item' + (acik2 ? " open" : "") + '" data-item="' + i.href + '"><div class="nav-item-row">' + bag(i.href, i.label, act) +
                '<button type="button" class="nav-item-btn" aria-expanded="' + (acik2 ? "true" : "false") + '" aria-label="Alt sekmeleri aç/kapat"><span class="chev"></span></button></div>' +
                '<div class="nav-sub nav-sub2">' + i.items.map(function (t) { return '<a data-hash="' + t.hash + '" href="' + i.href + t.hash + '">' + t.label + "</a>"; }).join("") + "</div></div>";
            }
            return bag(i.href, i.label, act);
          }).join("") + "</div></div>";
      }
      if (n.href) return bag(n.href, n.label, n.href === here);
      return '<span class="soon">' + n.label + "</span>";
    }).join("") +
    "</nav>" +
    '<div class="side-alt">' +
    '<a class="abone-btn' + (here === ABONE.href ? ' active" aria-current="page' : "") + '" href="' + ABONE.href + '">' + SIMGE.zarf + "<span>" + ABONE.label + "</span></a>" +
    '<a class="abone-btn yt-btn" href="' + YOUTUBE.href + '" target="_blank" rel="noopener">' + SIMGE.oynat + "<span>" + YOUTUBE.label + "</span></a>" +
    '<div class="side-satir"><button class="tema-btn" type="button" id="temaBtn">' + (ACIK_TEMA ? SIMGE.ay + "<span>Koyu tema</span>" : SIMGE.gunes + "<span>Açık tema</span>") + "</button>" +
    '<span class="side-foot">v3.0</span></div>' +
    "</div>";
  const tb = document.getElementById("temaBtn");
  if (tb) tb.onclick = temaDegistir;
  // Sayfa içi sekme bağlantıları: etkin olanı hash'e göre işaretle; mobilde menüyü kapat
  function hashIsaretle() {   // yalnız o sayfadayken etkin sekme işaretlenir
    const h = location.hash || "#genel";
    side.querySelectorAll(".nav-item").forEach(function (it) {
      const burada = it.dataset.item === here;
      it.querySelectorAll(".nav-sub2 a").forEach(function (a) { a.classList.toggle("active", burada && a.dataset.hash === h); });
    });
  }
  hashIsaretle();
  window.addEventListener("hashchange", hashIsaretle);
  side.querySelectorAll(".nav-sub2 a").forEach(function (a) {
    a.addEventListener("click", function () { side.classList.remove("open"); const o = document.getElementById("overlay"); if (o) o.classList.remove("show"); });
  });
  side.querySelectorAll(".nav-item-btn").forEach(function (b) {
    b.onclick = function () {
      const it = b.closest(".nav-item"), acik = !it.classList.contains("open");
      it.classList.toggle("open", acik); b.setAttribute("aria-expanded", acik ? "true" : "false");
      try { sessionStorage.setItem("ekordion-nav-item-" + it.dataset.item, acik ? "1" : "0"); } catch (e) {}
    };
  });
  side.querySelectorAll(".nav-grp-btn").forEach(function (b) {
    b.onclick = function () {
      const g = b.parentElement, acik = !g.classList.contains("open");
      g.classList.toggle("open", acik); b.setAttribute("aria-expanded", acik ? "true" : "false");
      try { sessionStorage.setItem("ekordion-nav-" + g.dataset.grp, acik ? "1" : "0"); } catch (e) {}
    };
  });

  const btn = document.getElementById("menuBtn");
  const ovl = document.getElementById("overlay");
  if (btn) btn.onclick = function () { side.classList.toggle("open"); if (ovl) ovl.classList.toggle("show"); };
  if (ovl) ovl.onclick = function () { side.classList.remove("open"); ovl.classList.remove("show"); };
}
renderShell();

/* ── Sayı biçimi (Türkçe) ── */
function trNum(v, d, sign) {
  if (v === null || v === undefined || isNaN(v)) return "—";
  d = d === undefined ? 1 : d;
  const s = Math.abs(v).toLocaleString("tr-TR", { minimumFractionDigits: d, maximumFractionDigits: d });
  return (v < 0 ? "-" : (sign ? "+" : "")) + s;
}

/* ── Merdiven tablosu: bir rakamın adım adım nasıl bulunduğu ──
   basliklar: [ad sütunu başlığı, değer sütunu başlıkları…]; satirlar: {ara: "bölüm başlığı"} ya da
   {ad, v: [biçimlenmiş değerler…], nasil, kalin}. Numara, ara başlık dışındaki satırlara sırayla verilir. */
function merdivenTablo(elId, basliklar, satirlar) {
  const el = document.getElementById(elId);
  if (!el) return;
  let n = 0;
  const nc = basliklar.length + 2;
  el.innerHTML = '<table class="ozet merdiven"><thead><tr><th>#</th><th class="sol">' + basliklar[0] + "</th>" +
    basliklar.slice(1).map(function (b) { return "<th>" + b + "</th>"; }).join("") + '<th class="sol">Nasıl bulunur</th></tr></thead><tbody>' +
    satirlar.map(function (r) {
      if (r.ara) return '<tr class="ara"><td colspan="' + nc + '">' + r.ara + "</td></tr>";
      n++;
      return "<tr" + (r.kalin ? ' class="sonuc"' : "") + "><td>" + n + '</td><td class="sol"><b>' + r.ad + "</b>" +
        (r.nasil ? '<span class="acik-m">' + r.nasil + "</span>" : "") + "</td>" +
        r.v.map(function (x) { return "<td>" + (x === null || x === undefined ? "" : x) + "</td>"; }).join("") +
        '<td class="sol acik">' + (r.nasil || "") + "</td></tr>";
    }).join("") + "</tbody></table>";
}

/* ── JSON yükleme ── */
async function getJSON(path) {
  const r = await fetch(path, { cache: "no-store" });
  if (!r.ok) throw new Error(path + " yüklenemedi (" + r.status + ")");
  return r.json();
}

/* ── Plotly varsayılanları ── */
function deepMerge(base, over) {
  const out = Object.assign({}, base);
  for (const k in over) {
    if (over[k] && typeof over[k] === "object" && !Array.isArray(over[k]) && base[k] && typeof base[k] === "object" && !Array.isArray(base[k])) {
      out[k] = deepMerge(base[k], over[k]);
    } else {
      out[k] = over[k];
    }
  }
  return out;
}

/* Sağ altta ince imza — kopyalanan/paylaşılan görsellerde üretici belli olur */
function imzaAnn(acik) {
  return { text: "bacanlı", xref: "paper", yref: "paper", x: 1, y: 0,
    xanchor: "right", yanchor: "bottom", xshift: -6, yshift: 5, showarrow: false,
    font: { size: 10, color: acik ? "#C3CBD9" : "#39445A", family: acik ? "'Open Sans', sans-serif" : "'IBM Plex Mono', monospace" } };
}

function plLayout(over, acik) {
  const base = acik ? {
    // Açık tema — TCMB sunum dili: beyaz zemin, x'te kılavuz yok, y'de çok açık kılavuz,
    // ince lacivert eksen çizgileri, lejant grafiğin üstünde ortada
    paper_bgcolor: "#FFFFFF",
    plot_bgcolor: "#FFFFFF",
    font: { family: "'Open Sans', 'IBM Plex Sans', sans-serif", color: "#1C3044", size: 13 },
    separators: ",.",
    margin: { l: 54, r: 18, t: 10, b: 44 },
    xaxis: { showgrid: false, zeroline: false, showline: true, linecolor: "#1C3044", linewidth: 1.2,
             ticks: "outside", tickcolor: "#1C3044", ticklen: 4, tickfont: { color: "#1C3044" } },
    yaxis: { gridcolor: "#EDEFF3", zerolinecolor: "#1C3044", zerolinewidth: 1.2, showline: true,
             linecolor: "#1C3044", linewidth: 1.2, tickfont: { color: "#1C3044" } },
    legend: { orientation: "h", x: 0.5, xanchor: "center", y: 1.02, yanchor: "bottom", font: { size: 12.5 } },
    hoverlabel: { bgcolor: "#FFFFFF", bordercolor: "#1C3044", font: { color: "#1C3044", family: "'Open Sans', sans-serif" } },
    bargap: 0.3,
    height: 380,
  } : {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "'IBM Plex Sans', sans-serif", color: "#E6EAF2", size: 13 },
    separators: ",.",
    margin: { l: 54, r: 18, t: 10, b: 44 },
    xaxis: { gridcolor: "#1C2230", zerolinecolor: "#2A3245", linecolor: "#1C2230" },
    yaxis: { gridcolor: "#1C2230", zerolinecolor: "#2A3245", linecolor: "#1C2230" },
    legend: { orientation: "h", y: -0.22, font: { size: 12 } },
    hoverlabel: { bgcolor: "#151B29", bordercolor: "#1C2230", font: { color: "#E6EAF2", family: "'IBM Plex Sans', sans-serif" } },
    bargap: 0.25,
    height: 380,
  };
  const out = deepMerge(base, over || {});
  // Açık temada lejant veri alanının ÜSTÜNDE durur (TCMB düzeni); üst kenar boşluğu ona yer açar
  if (acik && out.showlegend !== false) out.margin = Object.assign({}, out.margin, { t: Math.max(out.margin.t || 0, 42) });
  out.annotations = (out.annotations || []).concat([imzaAnn(!!acik)]);
  return out;
}

const PCFG = { displayModeBar: false, responsive: true };

/* Aynı grafiğe art arda gelen çizim ve temizleme istekleri sırayla çalışır: Plotly, henüz bitmemiş bir çizimin üstüne
   gelen temizlemede (purge) hata verir — hızlı yazarken ya da art arda tıklarken olur. anahtar: grafik kimliği. */
function sirayla(anahtar, is) {
  const k = sirayla._k || (sirayla._k = {});
  return (k[anahtar] = (k[anahtar] || Promise.resolve()).catch(function () {}).then(is));
}

function draw(id, traces, layoutOver, acik) {
  const gd = document.getElementById(id);
  return Plotly.newPlot(gd, traces, plLayout(layoutOver, acik || ACIK_TEMA), PCFG).then(function () {
    zoomSifirlaKur(gd);
    return gd;
  });
}

/* ── Faiz/oran grafikleri için ortak takım ──
   Etiketler grafiğin O ANKİ görünür serilerinden hesaplanır (lejant aç/kapa dahil):
   sağ kenarda seri başına son değer, ▲/▼ pencere uçları (kenardaysa içeri bakar). */
const ANN_MONO = Object.assign({ size: 12.5 }, ANN_FONT);

function annGuncelle(gd) {
  const fmt = gd.__fmt || function (v) { return "%" + trNum(v, 2); };   // varsayılan: yüzde
  const gorunur = gd.data.filter(function (tr) { return tr.visible === undefined || tr.visible === true; });
  const annlar = [];
  let gMax = null, gMin = null;
  const sonlar = [];
  for (const tr of gorunur) {
    const y = tr.y, x = tr.x, renk = tr.line.color, n = y.length;
    let iSon = -1;
    for (let i = n - 1; i >= 0; i--) if (y[i] !== null && y[i] !== undefined) { iSon = i; break; }
    if (iSon < 0) continue;
    sonlar.push({ x: x[iSon], y: y[iSon], renk: renk });
    for (let i = 0; i < n; i++) {
      const v = y[i];
      if (v === null || v === undefined) continue;
      if (!gMax || v > gMax.v) gMax = { v: v, x: x[i], renk: renk, i: i, n: n };
      if (!gMin || v < gMin.v) gMin = { v: v, x: x[i], renk: renk, i: i, n: n };
    }
  }
  // Son değerler çizgi ucunun sağına (kenar boşluğu); yakın olanlar dikeyde kademelenir
  const aralik = gMax && gMin ? Math.max(gMax.v - gMin.v, 0.01) : 1;
  sonlar.sort(function (a, b) { return b.y - a.y; });
  let sonShift = 0, oncekiY = null;
  for (const s_ of sonlar) {
    sonShift = (oncekiY !== null && (oncekiY - s_.y) < aralik * 0.05) ? sonShift - 16 : 0;
    oncekiY = s_.y;
    annlar.push({ x: s_.x, y: s_.y, text: fmt(s_.y), showarrow: false,
      xanchor: "left", xshift: 8, yshift: sonShift,
      font: Object.assign({ color: s_.renk }, ANN_MONO) });
  }
  const kenar = function (u) {
    return u.i >= u.n - 2 ? { xanchor: "right", xshift: -6 }
         : u.i <= 1 ? { xanchor: "left", xshift: 6 }
         : { xanchor: "center", xshift: 0 };
  };
  if (gMax) annlar.push(Object.assign({ x: gMax.x, y: gMax.v, text: "▲ " + fmt(gMax.v),
    showarrow: false, yshift: 15, font: Object.assign({ color: gMax.renk }, ANN_MONO) }, kenar(gMax)));
  if (gMin) annlar.push(Object.assign({ x: gMin.x, y: gMin.v, text: "▼ " + fmt(gMin.v),
    showarrow: false, yshift: -15, font: Object.assign({ color: gMin.renk }, ANN_MONO) }, kenar(gMin)));
  annlar.push(imzaAnn(gd.layout.paper_bgcolor === "#FFFFFF"));  // imza korunur
  Plotly.relayout(gd, { annotations: annlar });
}

/* Pencereli çok serili çizgi grafiği + görünürlüğe duyarlı etiketler.
   veriler: [[dizi, ad, renk, kalınlık?], ...] */
function cokSerili(id, veriler, tarih, W, yukseklik, acik, secenek) {
  secenek = secenek || {};
  const t = tail(tarih, W);
  const hoverBirim = secenek.hoverBirim || "%%{y:.2f}";
  const izler = veriler.map(function (v) {
    const iz = { type: "scatter", mode: "lines", x: v[5] ? tail(v[5], W) : t, y: tail(v[0], W), name: v[1],
      line: { color: v[2], width: v[3] || 2 }, connectgaps: true,
      hovertemplate: "%{x|%d.%m.%Y}<br>" + hoverBirim + "<extra>" + v[1] + "</extra>" };
    return v[4] ? Object.assign(iz, v[4]) : iz;
  });
  return draw(id, izler, Object.assign({ height: yukseklik, margin: { l: 54, r: 74, t: 26, b: 44 } }, secenek.layout || {}), acik)
    .then(function (gd) {
      if (secenek.fmt) gd.__fmt = secenek.fmt;
      annGuncelle(gd);
      gd.on("plotly_restyle", function () { annGuncelle(gd); });  // lejant aç/kapa
      return gd;
    });
}

/* Kart başına "Beyaz zemin (sunum)" + "Resim olarak kopyala" düğmeleri.
   Kural: kart id'si secN, grafik id'si chN. CIZ[secN]() grafiği yeniden çizer (promise döner). */
/* html2canvas yalnız gerektiğinde (ilk "resim olarak kopyala" tıklamasında) yüklenir */
function html2canvasYukle() {
  if (window.html2canvas) return Promise.resolve();
  return new Promise(function (res, rej) {
    const s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/npm/html2canvas@1.4.1/dist/html2canvas.min.js";
    s.onload = res; s.onerror = function () { rej(new Error("html2canvas yüklenemedi")); };
    document.head.appendChild(s);
  });
}

function sunumAraclariKur(TEMA, CIZ) {
  document.querySelectorAll(".apko-btn").forEach(function (b) {
    b.onclick = function () {
      const sec = b.dataset.sec;
      TEMA[sec] = !TEMA[sec];
      document.getElementById(sec).classList.toggle("apko", TEMA[sec]);
      CIZ[sec]();
      b.textContent = TEMA[sec] ? "🌙 Koyu zemine dön" : "🖨 Beyaz zemin (sunum)";
    };
  });
  function grafikResmi(sec) {
    const onceki = TEMA[sec];
    TEMA[sec] = true;
    return Promise.resolve(CIZ[sec]())
      .then(function (gd) { return Plotly.toImage(gd, { format: "png", scale: 2 }); })
      .then(function (url) { return fetch(url).then(function (r) { return r.blob(); }); })
      .finally(function () { TEMA[sec] = onceki; CIZ[sec](); });
  }
  /* Birden çok grafik ya da tablo içeren kart (ör. Rasyolar): kartın tamamı tek resim olur.
     Başlık, açıklama ve tablolar html2canvas ile yakalanır; Plotly grafikleri PNG olarak yerlerine bindirilir
     (html2canvas SVG grafikleri güvenilir çizemez). Kontroller ve düğmeler yakalama sırasında gizlenir. */
  function kartResmi(sec) {
    const el = document.getElementById(sec);
    const onceki = TEMA[sec], geciciBeyaz = !el.classList.contains("apko");
    TEMA[sec] = true;
    if (geciciBeyaz) el.classList.add("apko");
    el.classList.add("kopya-modu");
    let gds = [];
    return Promise.resolve(CIZ[sec]())
      .then(function () {
        gds = Array.from(el.querySelectorAll(".js-plotly-plot")).filter(function (gd) { return gd._fullLayout; });
        return Promise.all(gds.map(function (gd) { return Promise.all(gd._promises || []); }));
      })
      .then(html2canvasYukle)
      .then(function () { return new Promise(function (r) { setTimeout(r, 80); }); })   // stil/yerleşim otursun (rAF gizli sekmede askıda kalır)
      .then(function () {
        gds.forEach(function (gd) { gd.style.visibility = "hidden"; });
        return html2canvas(el, { scale: 2, backgroundColor: "#FFFFFF", logging: false, width: Math.max(el.offsetWidth, el.scrollWidth) })
          .finally(function () { gds.forEach(function (gd) { gd.style.visibility = ""; }); });
      })
      .then(function (cv) {
        const ctx = cv.getContext("2d"), r0 = el.getBoundingClientRect();
        ctx.setTransform(1, 0, 0, 1, 0, 0);   // html2canvas bağlamı ölçekli bırakır; grafikler piksel koordinatıyla bindirilir
        return Promise.all(gds.map(function (gd) {
          const r = gd.getBoundingClientRect(), w = gd._fullLayout.width, h = gd._fullLayout.height;
          return Plotly.toImage(gd, { format: "png", width: w, height: h, scale: 2 })
            .then(function (url) { return new Promise(function (res, rej) { const im = new Image(); im.onload = function () { res(im); }; im.onerror = rej; im.src = url; }); })
            .then(function (im) { ctx.drawImage(im, (r.left - r0.left) * 2, (r.top - r0.top) * 2, w * 2, h * 2); });
        })).then(function () { return cv; });
      })
      .then(function (cv) { return new Promise(function (r) { cv.toBlob(r, "image/png"); }); })
      .finally(function () { el.classList.remove("kopya-modu"); if (geciciBeyaz) el.classList.remove("apko"); TEMA[sec] = onceki; CIZ[sec](); });
  }
  function tekGrafik(sec) {   // tek Plotly grafiği olan tablosuz kart: yalnız grafik (eski davranış)
    const el = document.getElementById(sec);
    return !!el && el.querySelectorAll(".js-plotly-plot").length === 1 && !el.querySelector("table");
  }
  function resim(sec) { return tekGrafik(sec) ? grafikResmi(sec) : kartResmi(sec); }
  window.ekordionSunum = { resim: resim };   // sınama kancası
  document.querySelectorAll(".resim-btn").forEach(function (b) {
    b.onclick = async function () {
      const sec = b.dataset.sec;
      b.textContent = "⏳ Hazırlanıyor...";
      const blobP = resim(sec);          // resim bir kez üretilir; jest anında başlatılır (Safari)
      blobP.catch(function () {});
      try {
        try {
          await navigator.clipboard.write([new ClipboardItem({ "image/png": blobP })]);
        } catch (e1) {
          const blob = await blobP;      // söz kabul etmeyen eski tarayıcılar
          await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
        }
        b.textContent = "✓ Resim kopyalandı — yapıştırabilirsin";
      } catch (e) {
        window.__kopyaHata = String(e && e.name) + ": " + String(e && e.message || e);   // tanı: son hata
        try {   // pano yazma izni yoksa resim dosya olarak indirilir
          const blob = await blobP;
          const a = document.createElement("a");
          a.href = URL.createObjectURL(blob); a.download = "ekordion-" + sec.replace(/^sec/, "").toLowerCase() + ".png";
          document.body.appendChild(a); a.click(); a.remove();
          setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
          b.textContent = "Pano izni yok — resim PNG olarak indirildi";
        } catch (e2) {
          b.textContent = "Kopyalanamadı — beyaz zemin + ekran görüntüsü kullan";
        }
      }
      setTimeout(function () { b.textContent = "🖼 Resim olarak kopyala"; }, 4000);
    };
  });
}

/* Tablo kartları için sunum araçları: kart içindeki .apko-btn beyaz zemini açıp kapatır,
   .kopya-btn tabloyu Excel/PowerPoint'e renkleriyle yapışacak şekilde panoya yazar,
   .resim-btn tabloyu HER ZAMAN beyaz zeminli PNG olarak kopyalar (sayfada html2canvas gerekir).
   kopyaVerisi() → { html: satır-içi stilli tablo, duz: sekmeyle ayrılmış düz metin } */
function tabloSunumKur(sec, kopyaVerisi, resimUret) {   // resimUret: isteğe bağlı özel resim üretici (Promise<Blob>)
  const apko = sec.querySelector(".apko-btn"), kopya = sec.querySelector(".kopya-btn"),
        resim = sec.querySelector(".resim-btn");
  if (apko) apko.onclick = function () {
    const acik = sec.classList.toggle("apko");
    apko.textContent = acik ? "🌙 Koyu zemine dön" : "🖨 Beyaz zemin (sunum)";
  };
  if (kopya) kopya.onclick = async function () {
    const v = kopyaVerisi();
    try {
      await navigator.clipboard.write([new ClipboardItem({
        "text/html": new Blob([v.html], { type: "text/html" }),
        "text/plain": new Blob([v.duz], { type: "text/plain" }),
      })]);
      kopya.textContent = "✓ Kopyalandı — Excel'e yapıştır";
    } catch (e) {
      kopya.textContent = "Kopyalanamadı — beyaz zemin + ekran görüntüsü kullan";
    }
    setTimeout(function () { kopya.textContent = "📋 Panoya kopyala (Excel)"; }, 3000);
  };
  // Dar ekranda kesilmesin diye sarmalayıcı geçici olarak tablo genişliğine açılır
  function tabloResmi() {
    const geciciBeyaz = !sec.classList.contains("apko");
    const wrap = sec.querySelector(".table-wrap"), tbl = sec.querySelector("table.heat");
    const eskiW = wrap.style.width;
    if (geciciBeyaz) sec.classList.add("apko");
    wrap.style.width = tbl.scrollWidth + "px";
    return new Promise(function (r) { setTimeout(r, 80); })
      .then(function () { return html2canvas(wrap, { scale: 2, backgroundColor: "#FFFFFF", logging: false }); })
      .then(function (cv) { return new Promise(function (r) { cv.toBlob(r, "image/png"); }); })
      .finally(function () { wrap.style.width = eskiW; if (geciciBeyaz) sec.classList.remove("apko"); });
  }
  if (resim) resim.onclick = async function () {
    resim.textContent = "⏳ Hazırlanıyor...";
    // html2canvas yalnız gerektiğinde yüklenir; resim bir kez üretilir ve jest anında başlatılır (Safari)
    const blobP = html2canvasYukle().then(function () { return resimUret ? resimUret() : tabloResmi(); });
    blobP.catch(function () {});
    try {
      try {
        await navigator.clipboard.write([new ClipboardItem({ "image/png": blobP })]);
      } catch (e1) {
        const blob = await blobP;
        await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
      }
      resim.textContent = "✓ Resim kopyalandı — yapıştırabilirsin";
    } catch (e) {
      window.__kopyaHata = String(e && e.name) + ": " + String(e && e.message || e);
      try {   // pano yazma izni yoksa resim dosya olarak indirilir
        const blob = await blobP;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob); a.download = "ekordion-" + (sec.dataset.resimAd || (sec.id || "tablo").replace(/^sec/, "").toLowerCase()) + ".png";
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
        resim.textContent = "Pano izni yok — resim PNG olarak indirildi";
      } catch (e2) {
        resim.textContent = "Kopyalanamadı — beyaz zemin + ekran görüntüsü kullan";
      }
    }
    setTimeout(function () { resim.textContent = "🖼 Resim olarak kopyala"; }, 4000);
  };
}

/* Zoom yapılınca kartın sağ üstünde "sıfırla" düğmesi belirir (çift tıklama da sıfırlar) */
function zoomSifirlaKur(gd) {
  let b = gd.__resetBtn;
  if (!b) {
    const kap = gd.parentElement || gd;
    if (getComputedStyle(kap).position === "static") kap.style.position = "relative";
    b = document.createElement("button");
    b.type = "button";
    b.className = "pl-reset";
    b.textContent = "↺ Zoom'u sıfırla";
    b.style.display = "none";
    b.onclick = function () {
      Plotly.relayout(gd, { "xaxis.autorange": true, "yaxis.autorange": true });
    };
    kap.appendChild(b);
    gd.__resetBtn = b;
  }
  b.style.display = "none";
  gd.on("plotly_relayout", function (e) {
    if (!e) return;
    const sifirlandi = e["xaxis.autorange"] === true || e["yaxis.autorange"] === true;
    const zoomlandi = Object.keys(e).some(function (k) {
      return k.indexOf("range") !== -1 && k.indexOf("autorange") === -1;
    });
    if (sifirlandi) b.style.display = "none";
    else if (zoomlandi) b.style.display = "";
  });
}

/* Son bar etiketi — işarete göre üste/alta */
function annLast(x, y, text, color) {
  return {
    x: x, y: y, text: text, showarrow: false,
    yshift: y >= 0 ? 14 : -14,
    font: Object.assign({ size: 13, color: color }, ANN_FONT),
  };
}

/* Yığılmış son bar etiketleri — [ [değer, renk, metin], ... ] yığın sırasında.
   Etiketler değer konumuna değil, barın ucuna sabit piksel merdiveniyle dizilir:
   pozitifler üstte, negatifler altta alt alta — değerler ne kadar yakın olursa
   olsun üst üste binemezler (renk hangi bileşen olduğunu söyler). */
function annStack(x, items) {
  const gecerli = items.filter(function (it) {
    return it[0] !== null && it[0] !== undefined && !isNaN(it[0]);
  });
  let posT = 0, negT = 0;
  for (const it of gecerli) { if (it[0] >= 0) posT += it[0]; else negT += it[0]; }
  const out = [];
  let pi = 0, ni = 0;
  for (const it of gecerli) {
    const v = it[0], color = it[1], txt = it[2];
    const ust = v >= 0;
    out.push({ x: x, y: ust ? posT : negT, text: txt, showarrow: false,
               yshift: ust ? 14 + 17 * pi++ : -14 - 17 * ni++,
               font: Object.assign({ size: 13, color: color }, ANN_FONT) });
  }
  return out;
}

/* ── Sayfa parçaları ── */
function setUpdated(txt) {
  const el = document.getElementById("updated");
  if (el && txt) el.textContent = "📅 Son veri güncellemesi: " + txt;
}

function setOzet(html) {
  const el = document.getElementById("ozet");
  if (el) el.innerHTML = "📋 " + html;
}

function setMetrics(rows) {
  const el = document.getElementById("metrics");
  if (!el) return;
  el.innerHTML = rows.map(function (r) {
    const dlt = r[2] ? '<div class="dlt ' + (r[3] || "flat") + '">' + r[2] + "</div>" : "";
    return '<div class="metric"><div class="lbl">' + r[0] + '</div><div class="val">' + r[1] + "</div>" + dlt + "</div>";
  }).join("");
}

function rangeCtl(el, options, initial, onChange) {
  if (!el) return;
  el.innerHTML = options.map(function (o) {
    return '<button data-n="' + o[1] + '"' + (o[1] === initial ? ' class="active"' : "") + ">" + o[0] + "</button>";
  }).join("");
  el.querySelectorAll("button").forEach(function (b) {
    b.onclick = function () {
      el.querySelectorAll("button").forEach(function (x) { x.classList.remove("active"); });
      b.classList.add("active");
      onChange(parseInt(b.dataset.n, 10));
    };
  });
}

function tail(arr, n) { return arr.slice(-n); }

/* ── Adres parçası: başlık → "api-portfoyu-aylik-degisim" ──
   arama_dizin.py'deki `kisa` ile AYNI olmalı (arama sonucu sayfa.html?b=<kısa ad> ile o başlığa gider). */
function kisa(metin) {
  const TR = { "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u",
               "Ç": "c", "Ğ": "g", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u", "Â": "a", "Î": "i", "Û": "u" };
  return String(metin).replace(/[çğıöşüâîûÇĞİÖŞÜÂÎÛ]/g, function (h) { return TR[h]; }).toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}
function basDuz(metin) {   // başlıktaki emoji ve süs işaretlerini at (liste ve arama için)
  return String(metin).replace(/[^\p{L}\p{N}\s%\/&().,:;'’+\-–—]/gu, " ").replace(/\s+/g, " ").replace(/^[\s\-–—·]+|[\s\-–—·]+$/g, "");
}

/* ── Site içi arama (kenar çubuğu) ──
   Dizin: assets/arama.json (arama_dizin.py üretir: sayfa adı, grubu, açıklaması, grafik başlıkları). İlk odaklanmada yüklenir.
   Her sözcük başlıkta ya da sayfa adında geçmeli; Türkçe harf ve büyük/küçük ayrımı yapılmaz ("itfa", "İTFA", "ıtfa" aynı). */
(function aramaKur() {
  const kutu = document.getElementById("araKutu"), sonuc = document.getElementById("araSonuc");
  if (!kutu || !sonuc) return;
  const nav = document.querySelector("#sidebar .nav");
  let dizin = null, yukleniyor = null, secili = -1;
  function yukle() {
    if (!yukleniyor) yukleniyor = fetch("assets/arama.json?v=" + (document.querySelector('script[src*="app.js"]') || { src: "" }).src.split("v=").pop())
      .then(function (r) { return r.json(); }).then(function (d) {
        dizin = d.map(function (s) {
          return { s: s.s, p: s.p, g: s.g || "", np: kisa(s.p + " " + (s.g || "")), nk: kisa(s.k || ""),
                   b: (s.b || []).map(function (t) { return [t[0], kisa(t[0]), t[1], t[2] || ""]; }), t: (s.t || []).map(function (t) { return [t[0], t[1], kisa(t[1])]; }) };
        });
      }).catch(function () { dizin = []; });
    return yukleniyor;
  }
  function kac(m) { return m.replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function ara() {
    const soz = kisa(kutu.value).split("-").filter(function (x) { return x.length > 1 || /\d/.test(x); });
    if (!soz.length || !dizin) { sonuc.hidden = true; if (nav) nav.hidden = false; sonuc.innerHTML = ""; secili = -1; return; }
    const sayfa = [], baslik = [];
    const var_ = function (m, x) { return ("-" + m).indexOf("-" + x) >= 0; };   // sözcük başından eşleşir: "api" → "APİ", ama "yapı" değil
    dizin.forEach(function (s) {
      const hepsi = function (m) { return soz.every(function (x) { return var_(m, x); }); };
      if (hepsi(s.np)) sayfa.push([0, s]); else if (hepsi(s.np + "-" + s.nk)) sayfa.push([1, s]);
      s.b.forEach(function (b) {   // başlık: her sözcük başlıkta ya da sayfa adında; en az biri başlığın kendisinde
        if (soz.every(function (x) { return var_(b[1], x) || var_(s.np, x); }) && soz.some(function (x) { return var_(b[1], x); }))
          baslik.push([soz.every(function (x) { return var_(b[1], x); }) ? 0 : 1, s, b[0], s.s + "?b=" + encodeURIComponent(b[2]) + b[3]]);
      });
      s.t.forEach(function (t) { if (hepsi(t[2] + "-" + s.np) && soz.some(function (x) { return var_(t[2], x); })) baslik.push([0, s, t[1], s.s + t[0]]); });
    });
    sayfa.sort(function (a, b) { return a[0] - b[0]; }); baslik.sort(function (a, b) { return a[0] - b[0]; });
    let h = "";
    if (sayfa.length) h += '<div class="ara-bas">Sayfalar</div>' + sayfa.slice(0, 6).map(function (x) {
      return '<a href="' + x[1].s + '"><b>' + kac(x[1].p) + "</b>" + (x[1].g ? "<span>" + kac(x[1].g) + "</span>" : "") + "</a>"; }).join("");
    if (baslik.length) h += '<div class="ara-bas">Grafik ve tablolar' + (baslik.length > 30 ? " (ilk 30)" : "") + "</div>" + baslik.slice(0, 30).map(function (x) {
      return '<a href="' + x[3] + '"><b>' + kac(x[2]) + "</b><span>" + kac(x[1].p) + "</span></a>"; }).join("");
    if (!h) h = '<div class="ara-yok">Sonuç yok. Daha kısa ya da başka bir sözcük deneyin.</div>';
    sonuc.innerHTML = h; sonuc.hidden = false; if (nav) nav.hidden = true; secili = -1;
  }
  kutu.addEventListener("focus", function () { yukle().then(ara); });
  kutu.addEventListener("input", function () { yukle().then(ara); });
  kutu.addEventListener("keydown", function (e) {
    const bag = sonuc.querySelectorAll("a");
    if (e.key === "Escape") { kutu.value = ""; ara(); kutu.blur(); return; }
    if (!bag.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      secili = (secili + (e.key === "ArrowDown" ? 1 : -1) + bag.length) % bag.length;
      bag.forEach(function (a, i) { a.classList.toggle("sec", i === secili); });
      bag[secili].scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") { e.preventDefault(); bag[secili < 0 ? 0 : secili].click(); }
  });
  document.addEventListener("keydown", function (e) {   // "/" ile aramaya geç (yazı alanında değilken)
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
    const el = document.activeElement, ad = el && el.tagName;
    if (ad === "INPUT" || ad === "TEXTAREA" || ad === "SELECT" || (el && el.isContentEditable)) return;
    e.preventDefault(); kutu.focus();
  });
})();

/* ── Sayfa içi içindekiler ("Bu sayfada") + başa dön ──
   Sayfadaki grafik / tablo başlıklarından (bölüm ve kartların h2/h3'leri) kendiliğinden kurulur; yeni grafik eklenince
   ayrıca bir şey yazmak gerekmez. Sayfanın başında ince bir çubuk: kaydırırken üstte kalır, o an hangi bölümde olunduğunu
   ve kaçıncı olduğunu gösterir; tıklanınca bölüm listesi açılır. Üçten az başlığı olan sayfada görünmez.
   Sağda sabit sütun yapılmadı: grafikler ekranın tamamını kullanıyor, sütun onları daraltırdı.
   ?b=<kısa ad> ile gelindiyse (arama sonucu) o başlığa inilir; başlık geç çiziliyorsa birkaç saniye yeniden denenir. */
(function sayfaIciKur() {
  const ana = document.querySelector("main");
  const burasi = location.pathname.split("/").pop() || "index.html";
  if (!ana || ["index.html", "abone.html", "analiz.html", "resmi-gazete.html", "duzenlemeler.html", "yillik-takvim.html"].indexOf(burasi) >= 0) return;   // bölümleri grafik değil (kart, yazı, gün / yıl listesi)
  const SEC = "main > h2, main > h3, main section > h2, main section > h3, main .chart-card > h3, main .card > h3, main .panel > h3, main [data-bolum] > h3";
  let cubuk = null, liste = [], imza = "", acik = false, etkin = -1;
  const hedef = (function () { try { return new URLSearchParams(location.search).get("b"); } catch (e) { return null; } })();
  let hedefBitti = !hedef, elleKaydi = false;

  function basliklar() {
    const g = [], gorulen = {};
    document.querySelectorAll(SEC).forEach(function (h) {
      if (h.offsetParent === null || h.closest(".bu-sayfada")) return;
      const ad = basDuz(h.textContent), k = kisa(ad);
      if (ad.length < 3 || !k || gorulen[k]) return;
      gorulen[k] = 1;
      const kap = h.closest("section, .chart-card, .card");   // hedef kimliği: kendi id'si ya da ilk başlığı olduğu bölümün id'si
      const kim = h.id || (kap && kap.id && kap.querySelector("h2, h3") === h ? kap.id : "");
      g.push({ el: h, ad: ad, k: k, kim: kim });
    });
    return g;
  }
  function git(b, yumusak) {
    const kap = b.el.closest("section, .chart-card, .card") || b.el;
    const y = (kap.contains(b.el) && kap !== ana ? Math.min(kap.getBoundingClientRect().top, b.el.getBoundingClientRect().top) : b.el.getBoundingClientRect().top)
      + window.scrollY - (cubuk ? cubuk.offsetHeight : 0) - 14;
    window.scrollTo({ top: Math.max(0, y), behavior: yumusak ? "smooth" : "auto" });
  }
  function isaretle() {
    if (!cubuk || !liste.length) return;
    const sinir = cubuk.offsetHeight + 60;
    let i = -1;
    for (let j = 0; j < liste.length; j++) { if (liste[j].el.getBoundingClientRect().top <= sinir) i = j; else break; }
    if (i === etkin) return;
    etkin = i;
    cubuk.querySelector(".bs-simdi").textContent = i < 0 ? "Bölüm seçin" : liste[i].ad;
    cubuk.querySelector(".bs-sayi").textContent = (i < 0 ? "" : (i + 1) + " / ") + liste.length + (i < 0 ? " bölüm" : "");
    cubuk.querySelectorAll(".bs-liste a").forEach(function (a, j) { a.classList.toggle("active", j === i); });
  }
  function ac(d) {
    acik = d;
    if (cubuk) { cubuk.classList.toggle("open", d); cubuk.querySelector(".bs-btn").setAttribute("aria-expanded", d ? "true" : "false"); }
  }
  function kur() {
    const yeni = basliklar(), im = yeni.map(function (b) { return b.k; }).join("|");
    if (im !== imza || yeni.some(function (b, i) { return !liste[i] || liste[i].el !== b.el; })) {
      imza = im; liste = yeni; etkin = -2;
      if (liste.length < 3) { if (cubuk) cubuk.hidden = true; }
      else {
        if (!cubuk) {
          cubuk = document.createElement("div");
          cubuk.className = "bu-sayfada";
          cubuk.innerHTML = '<button type="button" class="bs-btn" aria-expanded="false"><span class="bs-et">Bu sayfada</span><span class="bs-simdi"></span><span class="bs-sayi"></span><span class="chev"></span></button><nav class="bs-liste" aria-label="Bu sayfadaki bölümler"></nav>';
          const once = ana.querySelector(":scope > .update-info") || ana.querySelector(":scope > .page-title, :scope > h1");
          if (once) once.insertAdjacentElement("afterend", cubuk); else ana.insertAdjacentElement("afterbegin", cubuk);
          cubuk.querySelector(".bs-btn").onclick = function () { ac(!acik); };
          document.addEventListener("click", function (e) { if (acik && !cubuk.contains(e.target)) ac(false); });
          document.addEventListener("keydown", function (e) { if (e.key === "Escape") ac(false); });
        }
        cubuk.hidden = false;
        const nav = cubuk.querySelector(".bs-liste");
        nav.innerHTML = liste.map(function (b, i) { return '<a href="?b=' + b.k + '" data-i="' + i + '"><span>' + (i + 1) + "</span>" + b.ad.replace(/[&<>]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]; }) + "</a>"; }).join("");
        nav.querySelectorAll("a").forEach(function (a) {
          a.onclick = function (e) { e.preventDefault(); ac(false); elleKaydi = true; git(liste[+a.dataset.i], true); };
        });
      }
    }
    if (!hedefBitti && !elleKaydi) {   // arama sonucundan gelindi: başlık çizildikçe (yerleşim kaydıkça) yeniden hizala
      const hk = kisa(hedef);
      const b = liste.filter(function (x) { return x.kim === hedef || x.k === hedef; })[0] ||
        liste.filter(function (x) { return hk.length > 5 && (x.k.indexOf(hk) >= 0 || hk.indexOf(x.k) >= 0); })[0];   // başlığa tarih / banka adı eklenmiş olabilir
      if (b) git(b, false);
    }
    isaretle();
  }
  ["wheel", "touchstart", "keydown", "mousedown"].forEach(function (o) {
    window.addEventListener(o, function () { elleKaydi = true; }, { passive: true, once: true });
  });
  let bekle = null;
  function sonra(ms) { clearTimeout(bekle); bekle = setTimeout(kur, ms); }
  let kare = false;
  window.addEventListener("scroll", function () {
    if (kare) return; kare = true;
    requestAnimationFrame(function () { kare = false; isaretle(); if (basaDon) basaDon.classList.toggle("show", window.scrollY > 700); });
  }, { passive: true });
  window.addEventListener("resize", function () { sonra(200); });
  window.addEventListener("hashchange", function () { sonra(250); });
  document.addEventListener("click", function () { sonra(350); });      // sekme / süzgeç değişince görünen bölümler değişebilir
  document.addEventListener("change", function () { sonra(350); });
  [0, 400, 1000, 2000, 3500, 6000].forEach(function (ms) { setTimeout(kur, ms); });
  setTimeout(function () { hedefBitti = true; }, 6500);

  const basaDon = document.createElement("button");
  basaDon.type = "button"; basaDon.className = "basa-don"; basaDon.setAttribute("aria-label", "Sayfanın başına dön"); basaDon.title = "Başa dön";
  basaDon.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 14 6-6 6 6"/></svg>';
  basaDon.onclick = function () { window.scrollTo({ top: 0, behavior: "smooth" }); };
  document.body.appendChild(basaDon);
})();

/* ── Cloudflare Web Analytics (ziyaretçi ölçümü; yerel önizlemede kapalı) ── */
(function () {
  if (location.hostname === "localhost" || location.hostname === "127.0.0.1") return;
  var s = document.createElement("script");
  s.src = "https://static.cloudflareinsights.com/beacon.min.js";
  s.type = "module";
  s.defer = true;
  s.setAttribute("data-cf-beacon", '{"token": "f251039fc2e04dde870f0912e7ea774a"}');
  document.head.appendChild(s);
})();
