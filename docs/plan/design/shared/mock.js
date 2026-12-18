/* Shared data and chart helpers for the P14 mockups. Static, no build step, not part of the app.
   Numbers are the dev dataset's (docs/plan/screens/P10 and P11); item names are stand-ins.
   Charts are plain SVG here; the app keeps ECharts (every mark below exists there: line with area
   gradient, markArea band, markLine limits, scatter marks, a second grid for the quantity strip). */
(function () {
  const FAH = (window.FAH = {});

  /* ---------- gold ---------- */
  FAH.goldParts = function (c) {
    const neg = c < 0; c = Math.abs(c);
    const g = Math.floor(c / 10000), s = Math.floor((c % 10000) / 100), k = c % 100;
    const p = [];
    if (g) p.push([g.toLocaleString("en-US"), "g"]);
    if (g || s) p.push([g ? String(s).padStart(2, "0") : String(s), "s"]);
    p.push([g || s ? String(k).padStart(2, "0") : String(k), "c"]);
    return { neg, p };
  };
  /* gold(c, {sign, compact}) -> HTML; compact drops silver and copper from 1,000 g (spec 09). */
  FAH.gold = function (c, o) {
    o = o || {};
    let { neg, p } = FAH.goldParts(c);
    if (o.compact && Math.abs(c) >= 10000000) p = p.slice(0, 1);
    if (o.short && p.length === 3) p = p.slice(0, 2);
    const sign = neg ? "\u2212" : o.sign ? "+" : "";
    const cls = o.sign ? (neg ? " neg" : " pos") : "";
    return '<span class="gold' + cls + '">' + sign +
      p.map(([n, u]) => "<span>" + n + '<i class="u u' + u + '">' + u + "</i></span>").join(" ") + "</span>";
  };
  FAH.goldText = function (c, short) {
    let { neg, p } = FAH.goldParts(c);
    if (short && p.length === 3) p = p.slice(0, 2);
    return (neg ? "-" : "") + p.map(([n, u]) => n + u).join(" ");
  };

  /* ---------- data ---------- */
  function rng(seed) { let s = seed; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
  function series(seed, n, base, vol, tail) {
    const r = rng(seed), out = []; let drift = 0;
    for (let i = 0; i < n; i++) {
      drift = drift * 0.82 + (r() - 0.5) * vol;
      let v = base * (1 + drift + 0.012 * Math.sin((i / 24) * 2 * Math.PI));
      if (tail && i >= n - tail.len) v = v + (tail.to - v) * Math.pow((i - (n - tail.len) + 1) / tail.len, 0.7);
      out.push(Math.round(v));
    }
    return out;
  }
  const N = 168; /* 7 days of hours, ending "now" */
  const price = series(7, N, 25200, 0.045, { len: 5, to: 21716 });
  const r2 = rng(11);
  const sold = price.map((_, i) => Math.max(0, Math.round(8 + 5 * Math.sin(((i - 5) / 24) * 2 * Math.PI) + (r2() - 0.5) * 6)));
  const listed = price.map((_, i) => Math.round(330 + 60 * Math.sin((i / 60) * 2 * Math.PI) + (r2() - 0.5) * 30 + (i > N - 6 ? 14 * (i - N + 6) : 0)));
  const now = Date.UTC(2026, 11, 17, 10, 0);
  const heat = []; { const r = rng(23); for (let i = 0; i < 168; i++) heat.push((r() - 0.5) * 0.042); }
  [[5, 3], [5, 4], [5, 5]].forEach(([d, h]) => (heat[d * 24 + h] = -0.021 + h * 0.001));
  [[5, 21], [5, 22], [5, 23]].forEach(([d, h]) => (heat[d * 24 + h] = 0.019 + (h - 21) * 0.001));

  FAH.data = {
    item: {
      name: "Heavy Leather", quality: "common", cls: "Trade Goods \u00b7 Leather", id: 4234, kind: "commodity",
      lowest: 21716, market: 21716, median: 25549, listed: 100, auctions: 5, ch24: -12.0, ch7: -14.7,
      soldDay: 192, supply: "13 h", vendor: 1000, tier: "A", z: -6.95, regime: "flat", trend: "+0.1%/day",
      fv: 25095, cons: 24835, vol: "2.1%", buyLimit: 22075, sellLimit: 25095, avgCost: 18558,
      breakEven: 18287,
    },
    opp: { strategy: "Dip buy", qty: 76, limit: 22075, cost: 1410445, list: 25095, dur: "24 h", exp: 295673, roi: "21.0%",
      cons: 131306, days: "2.8 d", chance: "30.1%", deposit: 45600, ahead: 319, underLimit: 395, conf: 0.72 },
    price, sold, listed, now, heat,
    heatBuy: { d: 5, h: 3, len: 3, label: "Sat 03:00" }, heatSell: { d: 5, h: 21, len: 3, label: "Sat 21:00" },
    trades: [ /* i = hours before now, from the ledger */
      { i: N - 45, type: "buy", qty: 76, each: 18558 }, { i: N - 25, type: "sale", qty: 25, each: 25095 },
      { i: N - 14, type: "sale", qty: 51, each: 25095 }, { i: N - 14.2, type: "buy", qty: 76, each: 18558 },
    ],
    book: [[17373, 30, 1], [18241, 25, 1], [20630, 40, 1], [21716, 300, 1]],
    forecast: [["6 h", 20976, 21711, 22474], ["1 d", 20992, 21720, 22503], ["3 d", 20913, 21753, 22504], ["7 d", 20976, 21720, 22484]],
    houses: [["Alliance", "5%", 21716, 21716, 20631, 100, 192], ["Horde", "5%"], ["Blackwater", "15%"]],
    stats: [["Observed hours", "168", "719"], ["Sold units", "1,344", "5,760", 1], ["Sold per day", "192", "192", 1],
      ["Average sale price", 25060, 25029, 1], ["Sell-through", "100.0%", "100.0%", 1], ["Newly listed units", "1,344", "5,760"]],
    plan: { budget: 20000000, used: 1551845, usedPct: 8, exp: 416527, cons: 231320 },
    buys: [
      { name: "Heavy Leather", quality: "common", strategy: "Dip buy", qty: 76, limit: 22059, cost: 1410445, exp: 294374, cons: 130964, conf: 0.72, seed: 7, tail: 21716, base: 25200 },
      { name: "Strange Dust", quality: "common", strategy: "Vendor flip", qty: 30, limit: 4999, cost: 109000, exp: 41000, cons: 24600, conf: 0.95, seed: 3, base: 5400 },
    ],
    crafts: [{ name: "Heavy Mithril Greatsword", quality: "uncommon", prof: "Blacksmithing", qty: 4, reagents: 32400, list: 29999, exp: 81153, cons: 75756, seed: 5, base: 30000 }],
    sells: [
      { name: "Heavy Leather", quality: "common", held: 51, avg: 18558, advice: "List at fair value", price: 25077, dur: "24 h", exp: 182497, unreal: 105609, seed: 7, base: 25200, tail: 21716 },
      { name: "Iron Ore", quality: "common", held: 60, avg: 8050, advice: "Sell now", price: 8860, dur: "8 h", exp: 21775, unreal: 27150, seed: 9, base: 8800 },
      { name: "Mageweave Cloth", quality: "common", held: 25, avg: 1529, advice: "Sell now", price: 1625, dur: "8 h", exp: 267, unreal: 1153, seed: 13, base: 1750, tail: 1600 },
      { name: "Fadeleaf", quality: "common", held: 30, avg: 11589, advice: "List at fair value", price: 10644, dur: "24 h", exp: -46722, unreal: -46213, flag: "below cost", seed: 17, base: 10600 },
    ],
    profit: { today: 131617, d7: 964634, d30: 4052302, net: 35300000, positions: 5 },
    netWorth: series(31, 30, 31000000, 0.02).map((v, i) => v + i * 150000),
    market: [ /* a few rows for the phone Market card list */
      { name: "Heavy Leather", quality: "common", price: 21716, ch: -12.0, sold: 192, seed: 7, base: 25200, tail: 21716 },
      { name: "Iron Ore", quality: "common", price: 8860, ch: 1.4, sold: 310, seed: 9, base: 8800 },
      { name: "Greater Astral Essence", quality: "uncommon", price: 41250, ch: 3.8, sold: 44, seed: 19, base: 40000 },
      { name: "Elixir of Greater Defense", quality: "common", price: 12999, ch: -2.1, sold: 61, seed: 21, base: 13300 },
      { name: "Shadowfang", quality: "rare", price: 1850000, ch: 0.0, sold: 0.3, seed: 27, base: 1850000 },
    ],
    alerts: [["10:26", "Price", "Heavy Leather fell below 2g 20s on Alliance"], ["09:03", "Plan", "Morning plan ready: 2 buys, 1 craft, 4 to sell"], ["Yesterday", "Sold", "Iron Ore: 40 of your 100 look sold"]],
    spark(o) { return series(o.seed, 42, o.base, 0.05, o.tail ? { len: 3, to: o.tail } : null); },
  };

  /* ---------- svg helpers ---------- */
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
  function cssv(el, name, fb) { const v = getComputedStyle(el).getPropertyValue(name).trim(); return v || fb; }
  function path(pts, mode) {
    if (mode === "step") return pts.map((p, i) => (i ? "H" + p[0].toFixed(1) + "V" + p[1].toFixed(1) : "M" + p[0].toFixed(1) + "," + p[1].toFixed(1))).join("");
    if (mode === "smooth") {
      let d = "M" + pts[0][0].toFixed(1) + "," + pts[0][1].toFixed(1);
      for (let i = 1; i < pts.length; i++) { const [x0, y0] = pts[i - 1], [x1, y1] = pts[i], mx = (x0 + x1) / 2; d += "C" + mx.toFixed(1) + "," + y0.toFixed(1) + " " + mx.toFixed(1) + "," + y1.toFixed(1) + " " + x1.toFixed(1) + "," + y1.toFixed(1); }
      return d;
    }
    return "M" + pts.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join("L");
  }
  function niceTicks(lo, hi, n) {
    const span = hi - lo, raw = span / n, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
    const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v); return out;
  }
  let uid = 0;
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  /* ---------- sparkline: data-spark on any element; colour from CSS (currentColor) ---------- */
  FAH.spark = function (el, vals, o) {
    o = o || {};
    const w = el.clientWidth || 96, h = el.clientHeight || 28, lo = Math.min(...vals), hi = Math.max(...vals), id = "sp" + ++uid;
    const pts = vals.map((v, i) => [1 + (i / (vals.length - 1)) * (w - 4), 2 + (1 - (v - lo) / (hi - lo || 1)) * (h - 4)]);
    const d = path(pts, o.mode || cssv(el, "--spark-mode", "line"));
    const area = cssv(el, "--spark-area", "1") !== "0";
    const last = pts[pts.length - 1];
    el.innerHTML = '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + " " + h + '" aria-hidden="true">' +
      (area ? '<defs><linearGradient id="' + id + '" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="currentColor" stop-opacity=".28"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs><path d="' + d + "L" + last[0] + "," + h + "L1," + h + 'Z" fill="url(#' + id + ')"/>' : "") +
      '<path d="' + d + '" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"/>' +
      '<circle cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="2" fill="currentColor"/></svg>';
  };

  /* ---------- hero price chart ----------
     CSS variables on the element style it: --c-line --c-area --c-band --c-fv --c-buy --c-sell --c-sold
     --c-listed --c-grid --c-axis --c-bg --c-tip-bg --c-tip-fg, --chart-mode (line|smooth|step), --chart-font. */
  FAH.priceChart = function (el, o) {
    o = o || {};
    const D = FAH.data, it = D.item, n = D.price.length;
    const W = el.clientWidth, phone = W < 520, H = o.height || (phone ? 300 : 430);
    const padR = phone ? 52 : 68, padL = 4, top = 14, stripH = phone ? 46 : 64, gap = 22, axisH = 20;
    const ph = H - top - stripH - gap - axisH, pw = W - padL - padR, sy0 = top + ph + gap;
    const C = (k, fb) => cssv(el, "--c-" + k, fb), mode = cssv(el, "--chart-mode", "line"), id = "pc" + ++uid;
    const lo0 = Math.min(...D.price, it.avgCost), hi0 = Math.max(...D.price), padv = (hi0 - lo0) * 0.12, lo = lo0 - padv, hi = hi0 + padv;
    const X = (i) => padL + (i / (n - 1)) * pw, Y = (v) => top + (1 - (v - lo) / (hi - lo)) * ph;
    const pts = D.price.map((v, i) => [X(i), Y(v)]), d = path(pts, mode), last = pts[n - 1];
    let s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Price history, 7 days">';
    s += '<defs><linearGradient id="' + id + '" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="' + C("area", C("line", "#fff")) + '" stop-opacity="' + cssv(el, "--area-opacity", ".30") + '"/><stop offset="1" stop-color="' + C("area", C("line", "#fff")) + '" stop-opacity="0"/></linearGradient>' +
      '<clipPath id="' + id + 'c"><rect x="' + padL + '" y="' + top + '" width="' + pw + '" height="' + ph + '"/></clipPath></defs>';
    /* grid and price axis (right) */
    niceTicks(lo, hi, phone ? 4 : 5).forEach((v) => {
      s += '<line x1="' + padL + '" x2="' + (padL + pw) + '" y1="' + Y(v).toFixed(1) + '" y2="' + Y(v).toFixed(1) + '" stroke="' + C("grid", "#222") + '"/>' +
        '<text x="' + (padL + pw + 8) + '" y="' + (Y(v) + 4).toFixed(1) + '" class="ax">' + FAH.goldText(v, true) + "</text>";
    });
    /* day separators and labels */
    for (let i = 0; i < n; i++) {
      const t = new Date(D.now - (n - 1 - i) * 3600e3);
      if (t.getUTCHours() === 0) {
        s += '<line x1="' + X(i).toFixed(1) + '" x2="' + X(i).toFixed(1) + '" y1="' + top + '" y2="' + (sy0 + stripH) + '" stroke="' + C("grid", "#222") + '"/>' +
          '<text x="' + (X(i) + 6).toFixed(1) + '" y="' + (H - 5) + '" class="ax">' + DAYS[t.getUTCDay()] + " " + t.getUTCDate() + "</text>";
      }
    }
    /* fair value band (conservative .. fair) and line */
    s += '<rect x="' + padL + '" y="' + Y(it.fv).toFixed(1) + '" width="' + pw + '" height="' + (Y(it.cons - 900) - Y(it.fv)).toFixed(1) + '" fill="' + C("band", "#0f0") + '"/>' +
      '<line x1="' + padL + '" x2="' + (padL + pw) + '" y1="' + Y(it.fv).toFixed(1) + '" y2="' + Y(it.fv).toFixed(1) + '" stroke="' + C("fv", "#0f0") + '" stroke-width="1"/>';
    /* price: soft area, then line */
    s += '<g clip-path="url(#' + id + 'c)"><path class="draw-area" d="' + d + "L" + last[0] + "," + (top + ph) + "L" + padL + "," + (top + ph) + 'Z" fill="url(#' + id + ')"/>' +
      '<path class="draw-line" pathLength="1" d="' + d + '" fill="none" stroke="' + C("line", "#fff") + '" stroke-width="' + cssv(el, "--line-width", "1.75") + '" stroke-linejoin="round" stroke-linecap="round"/></g>';
    /* limits: the plan's buy and sell, own average cost */
    const lim = (v, col, label, dash) => {
      const y = Y(v).toFixed(1), tw = label.length * (phone ? 5.6 : 6.2) + 12;
      return '<line x1="' + padL + '" x2="' + (padL + pw) + '" y1="' + y + '" y2="' + y + '" stroke="' + col + '" stroke-dasharray="' + dash + '" stroke-width="1"/>' +
        '<g transform="translate(' + (padL + 6) + "," + (y - 9) + ')"><rect width="' + tw + '" height="18" rx="' + cssv(el, "--pill-radius", "3") + '" fill="' + C("bg", "#000") + '" stroke="' + col + '"/><text x="6" y="12.5" class="lim" fill="' + col + '">' + esc(label) + "</text></g>";
    };
    s += lim(it.sellLimit, C("sell", "#fa0"), "List " + FAH.goldText(it.sellLimit, phone), "5 4");
    s += lim(it.buyLimit, C("buy", "#0af"), "Buy \u2264 " + FAH.goldText(it.buyLimit, phone), "5 4");
    if (!phone) s += lim(it.avgCost, C("axis", "#888"), "Your avg cost " + FAH.goldText(it.avgCost), "2 3");
    /* own trades from the ledger */
    D.trades.forEach((t) => {
      const x = X(t.i), y = Y(t.each), buy = t.type === "buy", col = buy ? C("buy", "#0af") : C("sell", "#fa0");
      s += '<path d="M' + x.toFixed(1) + "," + (y + (buy ? 6 : -6)).toFixed(1) + "l-6," + (buy ? 10 : -10) + 'h12z" fill="' + col + '" stroke="' + C("bg", "#000") + '" stroke-width="1.5"><title>' + (buy ? "Bought " : "Sold ") + t.qty + " at " + FAH.goldText(t.each) + "</title></path>";
    });
    /* last price */
    const lt = FAH.goldText(it.market, true);
    s += '<circle cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="3.5" fill="' + C("line", "#fff") + '" stroke="' + C("bg", "#000") + '" stroke-width="2"/>' +
      '<g transform="translate(' + (padL + pw + 4) + "," + (last[1] - 10).toFixed(1) + ')"><rect width="' + (padR - 6) + '" height="20" rx="' + cssv(el, "--pill-radius", "3") + '" fill="' + C("line", "#fff") + '"/><text x="' + (padR - 6) / 2 + '" y="14" text-anchor="middle" class="lastp" fill="' + C("bg", "#000") + '">' + lt + "</text></g>";
    /* quantity strip: sold bars, listed line (its own scale) */
    const sm = Math.max(...D.sold), lmin = Math.min(...D.listed), lmax = Math.max(...D.listed), bw = Math.max(1, pw / n - 1.2);
    s += '<line x1="' + padL + '" x2="' + (padL + pw) + '" y1="' + (sy0 + stripH) + '" y2="' + (sy0 + stripH) + '" stroke="' + C("grid", "#222") + '"/>';
    D.sold.forEach((v, i) => { const h = (v / sm) * (stripH - 4); s += '<rect x="' + (X(i) - bw / 2).toFixed(1) + '" y="' + (sy0 + stripH - h).toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) + '" fill="' + C("sold", "#555") + '" rx=".5"/>'; });
    s += '<path d="' + path(D.listed.map((v, i) => [X(i), sy0 + 4 + (1 - (v - lmin) / (lmax - lmin)) * (stripH - 10)]), "line") + '" fill="none" stroke="' + C("listed", "#888") + '" stroke-width="1.25"/>';
    s += '<text x="' + (padL + pw + 8) + '" y="' + (sy0 + 10) + '" class="ax">sold/h</text><text x="' + (padL + pw + 8) + '" y="' + (sy0 + 24) + '" class="ax" fill="' + C("listed", "#888") + '" style="fill:' + C("listed", "#888") + '">listed</text>';
    /* crosshair (pinned for the screenshot, follows the pointer) */
    s += '<g class="xh" style="display:none"><line class="xv" y1="' + top + '" y2="' + (sy0 + stripH) + '" stroke="' + C("axis", "#888") + '" stroke-dasharray="3 3"/><circle class="xd" r="4" fill="' + C("bg", "#000") + '" stroke="' + C("line", "#fff") + '" stroke-width="2"/></g></svg><div class="chart-tip" hidden></div>';
    el.style.position = "relative"; el.innerHTML = s;
    const xh = el.querySelector(".xh"), tip = el.querySelector(".chart-tip");
    const show = (i) => {
      i = Math.max(0, Math.min(n - 1, i)); const t = new Date(D.now - (n - 1 - i) * 3600e3);
      xh.style.display = ""; xh.querySelector(".xv").setAttribute("x1", X(i)); xh.querySelector(".xv").setAttribute("x2", X(i));
      xh.querySelector(".xd").setAttribute("cx", X(i)); xh.querySelector(".xd").setAttribute("cy", Y(D.price[i]));
      tip.hidden = false;
      tip.innerHTML = '<div class="tt">' + DAYS[t.getUTCDay()] + " " + t.getUTCDate() + " Dec, " + String(t.getUTCHours()).padStart(2, "0") + ":00</div>" +
        '<div class="tr"><span>Market price</span>' + FAH.gold(D.price[i]) + '</div><div class="tr"><span>vs fair value</span><b>' + (((D.price[i] - it.fv) / it.fv) * 100).toFixed(1) + '%</b></div>' +
        '<div class="tr"><span>Sold <sup>est.</sup></span><b>' + D.sold[i] + '</b></div><div class="tr"><span>Listed</span><b>' + D.listed[i] + "</b></div>";
      const left = X(i) + 14 + 170 > W - padR ? X(i) - 184 : X(i) + 14; tip.style.left = left + "px"; tip.style.top = top + 6 + "px";
    };
    el.onmousemove = (e) => { const r = el.getBoundingClientRect(); show(Math.round(((e.clientX - r.left - padL) / pw) * (n - 1))); };
    if (o.pin != null && !phone) show(o.pin);
  };

  /* ---------- hour-by-weekday heat map: --c-heat-lo --c-heat-hi --c-heat-mid, --c-buy, --c-sell ---------- */
  FAH.heat = function (el) {
    const D = FAH.data, W = el.clientWidth, L = 34, cw = (W - L) / 24, ch = Math.min(26, Math.max(18, cw * 0.8)), H = ch * 7 + 20;
    const lo = cssv(el, "--c-heat-lo", "#39f"), hi = cssv(el, "--c-heat-hi", "#f93"), gapv = parseFloat(cssv(el, "--heat-gap", "2")), rx = cssv(el, "--heat-radius", "2");
    let s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Weekly pattern">';
    const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    for (let d = 0; d < 7; d++) {
      s += '<text x="0" y="' + (d * ch + ch / 2 + 4) + '" class="ax">' + names[d] + "</text>";
      for (let h = 0; h < 24; h++) {
        const v = D.heat[d * 24 + h], a = Math.min(1, Math.abs(v) / 0.021);
        s += '<rect x="' + (L + h * cw).toFixed(1) + '" y="' + (d * ch).toFixed(1) + '" width="' + (cw - gapv).toFixed(1) + '" height="' + (ch - gapv).toFixed(1) + '" rx="' + rx + '" fill="' + (v < 0 ? lo : hi) + '" fill-opacity="' + (0.08 + a * 0.85).toFixed(2) + '"/>';
      }
    }
    [[D.heatBuy, cssv(el, "--c-buy", lo)], [D.heatSell, cssv(el, "--c-sell", hi)]].forEach(([w, col]) => {
      s += '<rect x="' + (L + w.h * cw - 1.5).toFixed(1) + '" y="' + (w.d * ch - 1.5).toFixed(1) + '" width="' + (w.len * cw - gapv + 3).toFixed(1) + '" height="' + (ch - gapv + 3).toFixed(1) + '" rx="' + rx + '" fill="none" stroke="' + col + '" stroke-width="2"/>';
    });
    for (let h = 0; h < 24; h += 3) s += '<text x="' + (L + h * cw).toFixed(1) + '" y="' + (H - 4) + '" class="ax">' + String(h).padStart(2, "0") + "</text>";
    el.innerHTML = s + "</svg>";
  };

  /* ---------- order book depth: --c-depth, --c-buy, --c-axis ---------- */
  FAH.depth = function (el, o) {
    o = o || {};
    const D = FAH.data, W = el.clientWidth, H = o.height || 170, padB = 20, padR = 4, id = "dp" + ++uid;
    const lo = 17000, hi = 22800; let cum = 0; const steps = D.book.map(([p, q]) => [p, (cum += q)]);
    const X = (p) => ((p - lo) / (hi - lo)) * (W - padR), Y = (q) => 8 + (1 - q / (cum * 1.08)) * (H - padB - 8);
    let d = "M" + X(steps[0][0]).toFixed(1) + "," + Y(0).toFixed(1);
    steps.forEach(([p, q]) => (d += "H" + X(p).toFixed(1) + "V" + Y(q).toFixed(1)));
    d += "H" + (W - padR);
    const col = cssv(el, "--c-depth", "#fc0"), buy = cssv(el, "--c-buy", "#0af"), ax = cssv(el, "--c-axis", "#888");
    let s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Order book depth"><defs><linearGradient id="' + id + '" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="' + col + '" stop-opacity=".35"/><stop offset="1" stop-color="' + col + '" stop-opacity=".03"/></linearGradient></defs>';
    s += '<path d="' + d + "V" + Y(0) + 'Z" fill="url(#' + id + ')"/><path d="' + d + '" fill="none" stroke="' + col + '" stroke-width="1.5"/>';
    [[D.item.breakEven, ax, "break-even"], [D.item.buyLimit, buy, "buy limit"]].forEach(([p, c, l]) => {
      s += '<line x1="' + X(p).toFixed(1) + '" x2="' + X(p).toFixed(1) + '" y1="4" y2="' + (H - padB) + '" stroke="' + c + '" stroke-dasharray="4 3"/><text x="' + (X(p) - 5).toFixed(1) + '" y="14" text-anchor="end" class="ax" style="fill:' + c + '">' + l + "</text>";
    });
    [17500, 19000, 20500, 22000].forEach((p) => (s += '<text x="' + X(p).toFixed(1) + '" y="' + (H - 4) + '" text-anchor="middle" class="ax">' + FAH.goldText(p, true) + "</text>"));
    el.innerHTML = s + "</svg>";
  };

  /* ---------- forecast fan: --c-line, --c-fan ---------- */
  FAH.fan = function (el, o) {
    o = o || {};
    const D = FAH.data, W = el.clientWidth, H = o.height || 170, hist = D.price.slice(-60), padR = 4;
    const lo = 20200, hi = 26600, split = W * 0.42, X = (i) => (i / (hist.length - 1)) * split, Y = (v) => 6 + (1 - (v - lo) / (hi - lo)) * (H - 28);
    const col = cssv(el, "--c-line", "#fff"), fan = cssv(el, "--c-fan", "#39f"), ax = cssv(el, "--c-axis", "#888"), mode = cssv(el, "--chart-mode", "line");
    const fx = [0, 6, 24, 72, 168].map((h) => split + (Math.sqrt(h) / Math.sqrt(168)) * (W - padR - split));
    const q = [[21716, 21716, 21716]].concat(D.forecast.map((f) => [f[1], f[2], f[3]]));
    const band = (k) => "M" + q.map((r, i) => fx[i].toFixed(1) + "," + Y(r[2] + (k ? 350 * Math.sqrt(i) : 0)).toFixed(1)).join("L") + "L" + q.map((r, i) => fx[i].toFixed(1) + "," + Y(r[0] - (k ? 350 * Math.sqrt(i) : 0)).toFixed(1)).reverse().join("L") + "Z";
    let s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Forecast">';
    s += '<path d="' + band(1) + '" fill="' + fan + '" fill-opacity=".14"/><path d="' + band(0) + '" fill="' + fan + '" fill-opacity=".26"/>';
    s += '<path d="M' + q.map((r, i) => fx[i].toFixed(1) + "," + Y(r[1]).toFixed(1)).join("L") + '" fill="none" stroke="' + fan + '" stroke-dasharray="4 3" stroke-width="1.5"/>';
    s += '<path d="' + path(hist.map((v, i) => [X(i), Y(v)]), mode) + '" fill="none" stroke="' + col + '" stroke-width="1.5"/>';
    s += '<line x1="' + split + '" x2="' + split + '" y1="4" y2="' + (H - 20) + '" stroke="' + ax + '" stroke-dasharray="2 3"/><text x="' + (split + 5) + '" y="12" class="ax">now</text>';
    ["6 h", "1 d", "3 d", "7 d"].forEach((l, i) => (s += '<text x="' + fx[i + 1].toFixed(1) + '" y="' + (H - 4) + '" text-anchor="' + (i === 3 ? "end" : "middle") + '" class="ax">' + l + "</text>"));
    el.innerHTML = s + "</svg>";
  };

  /* ---------- simple area (net worth): colour = currentColor ---------- */
  FAH.area = function (el, vals, o) {
    o = o || {};
    const W = el.clientWidth, H = o.height || el.clientHeight || 90, lo = Math.min(...vals), hi = Math.max(...vals), id = "ar" + ++uid;
    const pts = vals.map((v, i) => [(i / (vals.length - 1)) * W, 6 + (1 - (v - lo) / (hi - lo)) * (H - 10)]), d = path(pts, cssv(el, "--chart-mode", "smooth"));
    el.innerHTML = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + " " + H + '" aria-hidden="true"><defs><linearGradient id="' + id + '" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="currentColor" stop-opacity=".3"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs><path d="' + d + "L" + W + "," + H + "L0," + H + 'Z" fill="url(#' + id + ')"/><path d="' + d + '" fill="none" stroke="currentColor" stroke-width="1.75"/></svg>';
  };

  /* ---------- mount: fills data-gold, data-spark and the chart hooks; redraws on resize ---------- */
  FAH.mount = function (extra) {
    const run = () => {
      document.querySelectorAll("[data-gold]").forEach((el) => {
        el.innerHTML = FAH.gold(parseInt(el.dataset.gold, 10), { sign: el.hasAttribute("data-sign"), compact: el.hasAttribute("data-compact"), short: el.hasAttribute("data-short") });
      });
      document.querySelectorAll("[data-spark]").forEach((el) => {
        const [seed, base, tail] = el.dataset.spark.split(",").map(Number);
        FAH.spark(el, FAH.data.spark({ seed, base, tail }));
      });
      document.querySelectorAll("[data-chart]").forEach((el) => {
        const k = el.dataset.chart;
        if (k === "price") FAH.priceChart(el, { pin: 96 });
        else if (k === "heat") FAH.heat(el);
        else if (k === "depth") FAH.depth(el);
        else if (k === "fan") FAH.fan(el);
        else if (k === "networth") FAH.area(el, FAH.data.netWorth);
      });
      if (extra) extra();
    };
    const go = () => { run(); let t; window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(run, 80); }); };
    (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(go);
  };
})();
