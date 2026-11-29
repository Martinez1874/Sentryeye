/* SentryEye · gráficas y mapas sin dependencias externas */
(function () {
  "use strict";
  var TE = (window.TE = {});
  var NS = "http://www.w3.org/2000/svg";
  var COLORS = ["var(--s1)", "var(--s2)", "var(--s3)"];

  function svg(tag, attrs, parent) {
    var e = document.createElementNS(NS, tag);
    for (var k in attrs) if (attrs[k] !== undefined && attrs[k] !== null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function div(cls, parent, text) {
    var e = document.createElement("div");
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  }

  // ---------- formatos ----------
  var F = (TE.fmt = {
    num: function (v, d) {
      if (v === null || v === undefined || isNaN(v)) return "—";
      return Number(v).toLocaleString("es-ES", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 });
    },
    date: function (ts) {
      return new Date(ts * 1000).toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });
    },
    dt: function (ts) {
      return new Date(ts * 1000).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    },
    month: function (ts) {
      return new Date(ts * 1000).toLocaleDateString("es-ES", { month: "short", year: "2-digit" });
    },
    day: function (ts) {
      return new Date(ts * 1000).toLocaleDateString("es-ES", { day: "numeric", month: "short" });
    },
    time: function (ts) {
      return new Date(ts * 1000).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
    },
    dur: function (min) {
      if (min === null || min === undefined) return "—";
      min = Math.round(min);
      if (min < 60) return min + " min";
      var h = Math.floor(min / 60), m = min % 60;
      return h + " h " + (m ? m + " min" : "");
    },
  });

  function nice(lo, hi, n) {
    if (lo === hi) { lo -= 1; hi += 1; }
    var span = hi - lo, step = Math.pow(10, Math.floor(Math.log10(span / n)));
    var err = (n * step) / span;
    if (err <= 0.15) step *= 10; else if (err <= 0.35) step *= 5; else if (err <= 0.75) step *= 2;
    var a = Math.floor(lo / step) * step, b = Math.ceil(hi / step) * step, ticks = [];
    for (var v = a; v <= b + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
    return { lo: a, hi: b, ticks: ticks, step: step };
  }

  function tipBox(root) {
    var t = div("te-tip", root);
    t.style.display = "none";
    return t;
  }
  function showTip(tip, root, x, y, rows) {
    tip.textContent = "";
    rows.forEach(function (r, i) {
      var line = div(i === 0 ? "te-tip-h" : "te-tip-r", tip);
      if (r.color) { var sw = div("te-sw", line); sw.style.background = r.color; }
      var v = document.createElement("b"); v.textContent = r.value; line.appendChild(v);
      if (r.label) line.appendChild(document.createTextNode(" " + r.label));
    });
    tip.style.display = "block";
    var w = root.clientWidth, tw = tip.offsetWidth;
    tip.style.left = Math.max(4, Math.min(w - tw - 4, x + 12)) + "px";
    tip.style.top = Math.max(4, y - 10) + "px";
  }

  function responsive(node, draw) {
    var last = 0;
    function go() {
      var w = node.clientWidth;
      if (w && w !== last) { last = w; draw(w); }
    }
    go();
    if (window.ResizeObserver) new ResizeObserver(go).observe(node);
    else window.addEventListener("resize", go);
  }

  // ---------- gráfica de línea (una serie por gráfica: nunca dos ejes) ----------
  TE.line = function (node, o) {
    var H = o.height || 180, pad = { l: 44, r: 10, t: 10, b: 24 };
    var xs = o.x, ys = o.y, color = o.color || COLORS[0];
    var idx = [];
    for (var i = 0; i < xs.length; i++) if (ys[i] !== null && ys[i] !== undefined && !isNaN(ys[i])) idx.push(i);
    node.classList.add("te-chart");
    if (idx.length < 2) { node.textContent = ""; div("te-empty", node, "Sin datos suficientes"); return; }
    responsive(node, function (W) {
      node.textContent = "";
      var x0 = xs[idx[0]], x1 = xs[idx[idx.length - 1]];
      var vals = idx.map(function (i) { return ys[i]; });
      if (o.prev) o.prev.forEach(function (v) { if (v !== null && v !== undefined && !isNaN(v)) vals.push(v); });
      var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
      if (o.zero && lo > 0) lo = 0;
      var sc = nice(lo, hi, 4);
      var s = svg("svg", { width: W, height: H, class: "te-svg", role: "img", "aria-label": o.label || "" }, node);
      var X = function (v) { return pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r); };
      var Y = function (v) { return pad.t + (1 - (v - sc.lo) / (sc.hi - sc.lo || 1)) * (H - pad.t - pad.b); };
      sc.ticks.forEach(function (t) {
        svg("line", { x1: pad.l, x2: W - pad.r, y1: Y(t), y2: Y(t), class: "te-grid" }, s);
        var tx = svg("text", { x: pad.l - 6, y: Y(t) + 4, class: "te-ax", "text-anchor": "end" }, s);
        tx.textContent = F.num(t, sc.step < 1 ? 1 : 0);
      });
      var nx = Math.max(2, Math.min(6, Math.floor(W / 110)));
      for (var k = 0; k <= nx; k++) {
        var xv = x0 + ((x1 - x0) * k) / nx;
        var t = svg("text", { x: X(xv), y: H - 6, class: "te-ax", "text-anchor": k === 0 ? "start" : k === nx ? "end" : "middle" }, s);
        if (o.xlabels) { var bi = Math.round((xv - x0) / ((x1 - x0) || 1) * (xs.length - 1)); t.textContent = o.xlabels[bi] || ""; }
        else t.textContent = o.xfmt === "num" ? F.num(xv, 0) + (o.xunit || "") : (x1 - x0 > 60 * 86400 ? F.month(xv) : x1 - x0 > 2 * 86400 ? F.day(xv) : F.time(xv));
      }
      var d = "", pen = false;
      for (var j = 0; j < xs.length; j++) {
        var v = ys[j];
        if (v === null || v === undefined || isNaN(v)) { pen = false; continue; }
        d += (pen ? "L" : "M") + X(xs[j]).toFixed(1) + " " + Y(v).toFixed(1);
        pen = true;
      }
      if (o.area) {
        var first = idx[0], last = idx[idx.length - 1];
        svg("path", { d: d + "L" + X(xs[last]) + " " + Y(sc.lo) + "L" + X(xs[first]) + " " + Y(sc.lo) + "Z", fill: color, opacity: 0.12 }, s);
      }
      if (o.prev) {
        var dp = "", pp = false;
        for (var jj = 0; jj < xs.length; jj++) {
          var pv = o.prev[jj];
          if (pv === null || pv === undefined || isNaN(pv)) { pp = false; continue; }
          dp += (pp ? "L" : "M") + X(xs[jj]).toFixed(1) + " " + Y(Math.max(sc.lo, Math.min(sc.hi, pv))).toFixed(1);
          pp = true;
        }
        svg("path", { d: dp, class: "te-prev" }, s);
      }
      svg("path", { d: d, fill: "none", stroke: color, "stroke-width": 1.4, "stroke-linejoin": "round", "stroke-linecap": "round" }, s);
      var hair = svg("line", { y1: pad.t, y2: H - pad.b, class: "te-hair", visibility: "hidden" }, s);
      var dot = svg("circle", { r: 4, fill: color, stroke: "var(--panel)", "stroke-width": 2, visibility: "hidden" }, s);
      var tip = tipBox(node);
      function move(ev) {
        var r = s.getBoundingClientRect(), px = ev.clientX - r.left;
        var target = x0 + ((px - pad.l) / (W - pad.l - pad.r)) * (x1 - x0), best = idx[0];
        for (var q = 0; q < idx.length; q++) if (Math.abs(xs[idx[q]] - target) < Math.abs(xs[best] - target)) best = idx[q];
        var cx = X(xs[best]), cy = Y(ys[best]);
        hair.setAttribute("x1", cx); hair.setAttribute("x2", cx); hair.setAttribute("visibility", "visible");
        dot.setAttribute("cx", cx); dot.setAttribute("cy", cy); dot.setAttribute("visibility", "visible");
        var rows = [
          { value: o.xlabels ? o.xlabels[best] : o.xfmt === "num" ? F.num(xs[best], 0) + (o.xunit || "") : F.dt(xs[best]) },
          { value: F.num(ys[best], o.decimals || 0) + " " + (o.unit || ""), label: o.label, color: color },
        ];
        if (o.prev && o.prev[best] !== null && o.prev[best] !== undefined)
          rows.push({ value: F.num(o.prev[best], o.decimals || 0) + " " + (o.unit || ""), label: o.prevLabel || "periodo anterior", color: "#8a93a3" });
        showTip(tip, node, cx, cy, rows);
      }
      function leave() { hair.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); tip.style.display = "none"; }
      var hit = svg("rect", { x: pad.l, y: 0, width: W - pad.l - pad.r, height: H, fill: "transparent" }, s);
      hit.addEventListener("pointermove", move);
      hit.addEventListener("pointerleave", leave);
    });
  };

  // ---------- varias series en el tiempo (como Grafana): eje izquierdo y derecho, leyenda con media, máx. y mín. ----------
  // o = {x:[ts], height, series:[{name, y:[], unit, axis:"l"|"r", color, dec, bool:true (encendido/apagado), area}]}
  TE.multi = function (node, o) {
    var H = o.height || 260, pad = { l: 52, r: 52, t: 10, b: 24 };
    var xs = o.x, SER = (o.series || []).filter(function (sr) {
      return sr.y.some(function (v) { return v !== null && v !== undefined && !isNaN(v); });
    });
    node.classList.add("te-chart", "te-multi");
    if (xs.length < 2 || !SER.length) { node.textContent = ""; div("te-empty", node, "Sin datos de este viaje"); return; }
    var hasR = SER.some(function (sr) { return sr.axis === "r" && !sr.bool; });
    if (!hasR) pad.r = 12;
    function ok(v) { return v !== null && v !== undefined && !isNaN(v); }
    function scale(axis) {
      var vals = [];
      SER.forEach(function (sr) { if ((sr.axis || "l") === axis && !sr.bool) sr.y.forEach(function (v) { if (ok(v)) vals.push(v); }); });
      if (!vals.length) return null;
      var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
      if (lo === hi) { lo -= 1; hi += 1; }
      return nice(lo, hi, 5);
    }
    var x0 = xs[0], x1 = xs[xs.length - 1];
    responsive(node, function (W) {
      node.textContent = "";
      var sl = scale("l"), sr = scale("r") || sl;
      var s = svg("svg", { width: W, height: H, class: "te-svg", role: "img", "aria-label": o.label || "" }, node);
      var X = function (v) { return pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r); };
      function Yf(sc) { return function (v) { return pad.t + (1 - (v - sc.lo) / (sc.hi - sc.lo || 1)) * (H - pad.t - pad.b); }; }
      var YL = sl ? Yf(sl) : null, YR = sr ? Yf(sr) : null;
      if (sl) sl.ticks.forEach(function (t) {
        svg("line", { x1: pad.l, x2: W - pad.r, y1: YL(t), y2: YL(t), class: "te-grid" }, s);
        var tx = svg("text", { x: pad.l - 6, y: YL(t) + 4, class: "te-ax", "text-anchor": "end" }, s);
        tx.textContent = F.num(t, sl.step < 0.1 ? 2 : sl.step < 1 ? 1 : 0) + " " + (o.unitL || "");
      });
      if (hasR && sr) sr.ticks.forEach(function (t) {
        var tx = svg("text", { x: W - pad.r + 6, y: YR(t) + 4, class: "te-ax", "text-anchor": "start" }, s);
        tx.textContent = F.num(t, sr.step < 0.1 ? 2 : sr.step < 1 ? 1 : 0) + " " + (o.unitR || "");
      });
      var nx = Math.max(2, Math.min(8, Math.floor(W / 100)));
      for (var k = 0; k <= nx; k++) {
        var xv = x0 + ((x1 - x0) * k) / nx;
        svg("line", { x1: X(xv), x2: X(xv), y1: pad.t, y2: H - pad.b, class: "te-grid te-vgrid" }, s);
        var t = svg("text", { x: X(xv), y: H - 6, class: "te-ax", "text-anchor": k === 0 ? "start" : k === nx ? "end" : "middle" }, s);
        t.textContent = F.time(xv);
      }
      // encendido/apagado: franjas suaves de fondo
      SER.forEach(function (se) {
        if (!se.bool) return;
        for (var i = 0; i < xs.length - 1; i++) if (se.y[i]) {
          var j = i; while (j < xs.length - 1 && se.y[j]) j++;
          svg("rect", { x: X(xs[i]), y: pad.t, width: Math.max(1, X(xs[j]) - X(xs[i])), height: H - pad.t - pad.b, fill: se.color, opacity: 0.13 }, s);
          i = j;
        }
      });
      SER.forEach(function (se) {
        if (se.bool) return;
        var Y = (se.axis === "r" && hasR) ? YR : YL, sc = (se.axis === "r" && hasR) ? sr : sl;
        var d = "", pen = false, first = null, last = null;
        for (var j = 0; j < xs.length; j++) {
          var v = se.y[j];
          if (!ok(v)) { pen = false; continue; }
          var px = X(xs[j]).toFixed(1), py = Y(v).toFixed(1);
          if (se.step && pen) d += "H" + px;
          d += (pen ? "L" : "M") + px + " " + py;
          pen = true; if (first === null) first = j; last = j;
        }
        if (se.area && first !== null)
          svg("path", { d: d + "L" + X(xs[last]) + " " + Y(sc.lo) + "L" + X(xs[first]) + " " + Y(sc.lo) + "Z", fill: se.color, opacity: 0.1 }, s);
        svg("path", { d: d, fill: "none", stroke: se.color, "stroke-width": se.width || 1.1, "stroke-linejoin": "round", "stroke-linecap": "round" }, s);
      });
      var hair = svg("line", { y1: pad.t, y2: H - pad.b, class: "te-hair", visibility: "hidden" }, s);
      var tip = tipBox(node);
      function at(sr0, i) {
        var v = sr0.y[i];
        if (!ok(v)) { for (var d2 = 1; d2 < 6; d2++) { if (ok(sr0.y[i - d2])) { v = sr0.y[i - d2]; break; } if (ok(sr0.y[i + d2])) { v = sr0.y[i + d2]; break; } } }
        return v;
      }
      function move(ev) {
        var r = s.getBoundingClientRect(), px = ev.clientX - r.left;
        var target = x0 + ((px - pad.l) / (W - pad.l - pad.r)) * (x1 - x0), lo = 0, hi = xs.length - 1;
        while (hi - lo > 1) { var mid = (lo + hi) >> 1; if (xs[mid] < target) lo = mid; else hi = mid; }
        var best = Math.abs(xs[lo] - target) < Math.abs(xs[hi] - target) ? lo : hi, cx = X(xs[best]);
        hair.setAttribute("x1", cx); hair.setAttribute("x2", cx); hair.setAttribute("visibility", "visible");
        var rows = [{ value: F.dt(xs[best]) }];
        SER.forEach(function (se) {
          var v = at(se, best);
          rows.push({ label: se.name, color: se.color,
            value: se.bool ? (v ? "Sí" : "No") : ok(v) ? F.num(v, se.dec || 0) + " " + (se.unit || "") : "—" });
        });
        showTip(tip, node, cx, pad.t + 20, rows);
      }
      function leave() { hair.setAttribute("visibility", "hidden"); tip.style.display = "none"; }
      var hit = svg("rect", { x: pad.l, y: 0, width: W - pad.l - pad.r, height: H, fill: "transparent", style: "cursor:crosshair" }, s);
      hit.addEventListener("pointermove", move);
      hit.addEventListener("pointerleave", leave);
      // el reproductor del viaje marca aquí el momento; un clic en el gráfico lleva el reproductor a ese momento
      var play = svg("line", { y1: pad.t, y2: H - pad.b, stroke: "#ff0000", "stroke-width": 1.2, visibility: "hidden" }, s);
      node._hairAt = function (ts) {
        if (ts === null || ts === undefined) { play.setAttribute("visibility", "hidden"); return; }
        var cx = X(Math.max(x0, Math.min(x1, ts)));
        play.setAttribute("x1", cx); play.setAttribute("x2", cx); play.setAttribute("visibility", "visible");
      };
      hit.addEventListener("click", function (ev) {
        var r = s.getBoundingClientRect(), ts = x0 + ((ev.clientX - r.left - pad.l) / (W - pad.l - pad.r)) * (x1 - x0);
        document.dispatchEvent(new CustomEvent("te:seek", { detail: Math.max(x0, Math.min(x1, ts)) }));
      });
      // leyenda
      var lg = div("te-mleg", node);
      SER.forEach(function (se) {
        var vals = se.y.filter(ok), row = div("", lg);
        var sw = document.createElement("i"); sw.style.background = se.color; row.appendChild(sw);
        var b = document.createElement("b"); b.textContent = se.name; row.appendChild(b);
        var sp = document.createElement("span");
        if (se.bool) {
          var on = vals.filter(function (v) { return v; }).length;
          sp.textContent = on ? "Encendida " + Math.round(on / vals.length * 100) + " % del viaje" : "Apagada";
        } else {
          var mean = vals.reduce(function (a, v) { return a + v; }, 0) / vals.length;
          var u = se.unit ? " " + se.unit : "", dd = se.dec || 0;
          sp.textContent = "Media " + F.num(mean, dd) + u + " · Máx " + F.num(Math.max.apply(null, vals), dd) + u +
            " · Mín " + F.num(Math.min.apply(null, vals), dd) + u;
        }
        row.appendChild(sp);
      });
    });
  };

  // ---------- reproductor del viaje: el coche avanza por el mapa con los datos de cada momento ----------
  TE.player = function (node, o) {
    var I = [];
    for (var i = 0; i < o.t.length; i++) if (o.lat[i] !== null && o.lat[i] !== undefined && o.lon[i] !== null) I.push(i);
    if (I.length < 2) { node.textContent = ""; return; }
    var t0 = o.t[I[0]], t1 = o.t[I[I.length - 1]], T = t0, playing = false, speed = 30, last = 0, raf = 0;
    node.innerHTML =
      '<div class="tp-ctl"><button type="button" class="tp-play" aria-label="Reproducir"></button>' +
      '<input type="range" class="tp-pos" min="0" max="1000" step="1" value="0" aria-label="Momento del viaje">' +
      '<select class="tp-spd" aria-label="Velocidad de reproducción"><option value="5">5×</option><option value="10">10×</option>' +
      '<option value="30" selected>30×</option><option value="60">60×</option><option value="120">120×</option></select></div>' +
      '<div class="tp-time"><b class="tp-now"></b><span class="tp-left"></span></div><div class="tp-data"></div>';
    var btn = node.querySelector(".tp-play"), pos = node.querySelector(".tp-pos"), spd = node.querySelector(".tp-spd");
    var PLAY = '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l13-7.5z" fill="currentColor"/></svg>';
    var PAUSE = '<svg viewBox="0 0 24 24"><path d="M6.5 4.5h4v15h-4zM13.5 4.5h4v15h-4z" fill="currentColor"/></svg>';
    btn.innerHTML = PLAY;
    var FIELDS = [["speed", "Velocidad", "km/h", 0], ["power", "Potencia", "kW", 1], ["soc", "Batería", "%", 0],
      ["range", "Autonomía", "km", 0], ["temp", "Temperatura", "°C", 1], ["elev", "Altitud", "m", 0], ["odo", "Cuentakilómetros", "km", 1]];
    var cells = {};
    FIELDS.forEach(function (f) {
      if (!(o[f[0]] || []).some(function (v) { return v !== null && v !== undefined; })) return;
      var c = div("tp-c", node.querySelector(".tp-data"));
      div("tp-l", c, f[1]); cells[f[0]] = div("tp-v", c, "—");
    });
    function idx(ts) {
      var lo = 0, hi = I.length - 1;
      if (ts <= o.t[I[0]]) return 0;
      while (hi - lo > 1) { var m = (lo + hi) >> 1; if (o.t[I[m]] <= ts) lo = m; else hi = m; }
      return lo;
    }
    function near(arr, i) {
      for (var d = 0; d < 30; d++) {
        if (arr[i - d] !== null && arr[i - d] !== undefined) return arr[i - d];
        if (arr[i + d] !== null && arr[i + d] !== undefined) return arr[i + d];
      }
      return null;
    }
    function heading(a, b) {
      var y = Math.sin((o.lon[b] - o.lon[a]) * Math.PI / 180) * Math.cos(o.lat[b] * Math.PI / 180);
      var x = Math.cos(o.lat[a] * Math.PI / 180) * Math.sin(o.lat[b] * Math.PI / 180) -
        Math.sin(o.lat[a] * Math.PI / 180) * Math.cos(o.lat[b] * Math.PI / 180) * Math.cos((o.lon[b] - o.lon[a]) * Math.PI / 180);
      return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
    }
    var hd = 0;
    function show(ts) {
      T = Math.max(t0, Math.min(t1, ts));
      var k = idx(T), a = I[k], b = I[Math.min(k + 1, I.length - 1)];
      var f = b === a ? 0 : (T - o.t[a]) / ((o.t[b] - o.t[a]) || 1);
      var lat = o.lat[a] + (o.lat[b] - o.lat[a]) * f, lon = o.lon[a] + (o.lon[b] - o.lon[a]) * f;
      if (o.lat[b] !== o.lat[a] || o.lon[b] !== o.lon[a]) hd = heading(a, b);
      var mapEl = document.getElementById(o.map), m = mapEl && mapEl._te;
      if (m) m.update({ markers: (o.markers || []).concat([{ lat: lat, lon: lon, heading: hd, title: "Coche" }]) });
      var i = f < 0.5 ? a : b;
      Object.keys(cells).forEach(function (key) {
        var F2 = FIELDS.filter(function (x) { return x[0] === key; })[0], v = near(o[key], i);
        cells[key].textContent = v === null ? "—" : F.num(v, F2[3]) + " " + F2[2];
      });
      node.querySelector(".tp-now").textContent = new Date(T * 1000).toLocaleTimeString("es-ES");
      var left = Math.round(t1 - T);
      node.querySelector(".tp-left").textContent = "+" + F.dur((T - t0) / 60) + " · quedan " + F.dur(left / 60);
      pos.value = Math.round((T - t0) / ((t1 - t0) || 1) * 1000);
      document.querySelectorAll(".te-multi").forEach(function (n) { if (n._hairAt) n._hairAt(T); });
    }
    function frame(now) {
      if (!playing) return;
      var dt = last ? (now - last) / 1000 : 0; last = now;
      show(T + dt * speed);
      if (T >= t1) { stop(); return; }
      raf = requestAnimationFrame(frame);
    }
    function start() { if (T >= t1) T = t0; playing = true; last = 0; btn.innerHTML = PAUSE; btn.setAttribute("aria-label", "Pausa"); raf = requestAnimationFrame(frame); }
    function stop() { playing = false; cancelAnimationFrame(raf); btn.innerHTML = PLAY; btn.setAttribute("aria-label", "Reproducir"); }
    btn.onclick = function () { if (playing) stop(); else start(); };
    pos.oninput = function () { show(t0 + (t1 - t0) * pos.value / 1000); };
    spd.onchange = function () { speed = +spd.value; };
    document.addEventListener("te:seek", function (e) { if (node.isConnected) show(e.detail); });
    // el mapa se dibuja antes: se espera un momento para poner el coche en la salida
    setTimeout(function () { show(t0); }, 50);
  };

  // ---------- barras (agrupadas o apiladas) ----------
  TE.bars = function (node, o) {
    var H = o.height || 200, pad = { l: 44, r: 8, t: 10, b: 26 };
    var labels = o.labels, series = o.series;
    node.classList.add("te-chart");
    if (!labels.length) { node.textContent = ""; div("te-empty", node, "Sin datos"); return; }
    responsive(node, function (W) {
      node.textContent = "";
      if (series.length > 1) {
        var lg = div("te-legend", node);
        series.forEach(function (se, i) {
          var it = div("te-li", lg); var sw = div("te-sw", it); sw.style.background = se.color || COLORS[i];
          it.appendChild(document.createTextNode(se.name));
        });
      }
      var tot = labels.map(function (_, i) {
        return o.stacked ? series.reduce(function (a, se) { return a + (se.data[i] || 0); }, 0)
          : Math.max.apply(null, series.map(function (se) { return se.data[i] || 0; }));
      });
      var sc = nice(0, Math.max.apply(null, tot.concat([0.001])), 4);
      var s = svg("svg", { width: W, height: H, class: "te-svg" }, node);
      var Y = function (v) { return pad.t + (1 - v / (sc.hi || 1)) * (H - pad.t - pad.b); };
      sc.ticks.forEach(function (t) {
        svg("line", { x1: pad.l, x2: W - pad.r, y1: Y(t), y2: Y(t), class: "te-grid" }, s);
        var tx = svg("text", { x: pad.l - 6, y: Y(t) + 4, class: "te-ax", "text-anchor": "end" }, s);
        tx.textContent = F.num(t, 0);
      });
      var n = labels.length, slot = (W - pad.l - pad.r) / n, gap = 2;
      var bw = Math.max(3, Math.min(42, slot - 2 * gap) / (o.stacked ? 1 : series.length));
      var tip = tipBox(node);
      var every = Math.ceil(n / Math.max(1, Math.floor((W - pad.l) / 56)));
      labels.forEach(function (lab, i) {
        var cx = pad.l + slot * i + slot / 2, base = 0;
        series.forEach(function (se, k) {
          var v = se.data[i] || 0;
          if (v <= 0) return;
          var x = o.stacked ? cx - bw / 2 : cx - (bw * series.length) / 2 + k * bw;
          var y0 = Y(base + (o.stacked ? v : v)), y1 = Y(o.stacked ? base : 0);
          var h = Math.max(1, y1 - y0 - (o.stacked && base > 0 ? gap : 0));
          var r = svg("rect", { x: x + (o.stacked ? 0 : 1), y: y0, width: Math.max(2, bw - (o.stacked ? 0 : 2)), height: h,
            rx: Math.min(4, bw / 2), fill: se.color || COLORS[k], class: "te-bar" }, s);
          var show = function (ev) {
            var rows = [{ value: lab }];
            series.forEach(function (sx, kk) {
              rows.push({ value: F.num(sx.data[i], o.decimals || 0) + " " + (o.unit || ""), label: series.length > 1 ? sx.name : "",
                color: sx.color || COLORS[kk] });
            });
            showTip(tip, node, x, y0, rows);
          };
          r.addEventListener("pointerenter", show);
          r.addEventListener("pointerleave", function () { tip.style.display = "none"; });
          if (o.stacked) base += v;
        });
        if (i % every === 0) {
          var t = svg("text", { x: cx, y: H - 8, class: "te-ax", "text-anchor": "middle" }, s);
          t.textContent = lab;
        }
      });
    });
  };

  // ---------- minigráfica (sparkline) ----------
  TE.spark = function (node, o) {
    var ys = (o.y || []).map(function (v) { return v || 0; });
    responsive(node, function (W) {
      node.textContent = "";
      var H = node.clientHeight || 44;
      if (ys.length < 2) return;
      var lo = Math.min.apply(null, ys), hi = Math.max.apply(null, ys);
      if (hi === lo) { hi += 1; lo -= 1; }
      var s = svg("svg", { width: W, height: H, class: "te-svg", "aria-hidden": "true" }, node);
      var X = function (i) { return 2 + (i / (ys.length - 1)) * (W - 4); };
      var Y = function (v) { return 3 + (1 - (v - lo) / (hi - lo)) * (H - 6); };
      var d = ys.map(function (v, i) { return (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1); }).join("");
      var gid = "g" + Math.random().toString(36).slice(2);
      var defs = svg("defs", {}, s), lg = svg("linearGradient", { id: gid, x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
      svg("stop", { offset: "0", "stop-color": o.color, "stop-opacity": 0.18 }, lg);
      svg("stop", { offset: "1", "stop-color": o.color, "stop-opacity": 0 }, lg);
      svg("path", { d: d + "L" + X(ys.length - 1) + " " + H + "L" + X(0) + " " + H + "Z", fill: "url(#" + gid + ")" }, s);
      svg("path", { d: d, fill: "none", stroke: o.color, "stroke-width": 1.4, "stroke-linejoin": "round", "stroke-linecap": "round" }, s);
    });
  };

  // ---------- mapa de calor (día de la semana × franja de 2 h) ----------
  TE.heat = function (node, o) {
    var days = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"], long = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];
    var m = o.matrix, max = 0;
    m.forEach(function (r) { r.forEach(function (v) { if (v > max) max = v; }); });
    function step(v) { if (!v) return 0; var f = v / (max || 1); return f > .85 ? 6 : f > .65 ? 5 : f > .45 ? 4 : f > .28 ? 3 : f > .12 ? 2 : 1; }
    node.textContent = "";
    var top = div("hm-top", node), tl = div("", top), tr = div("", top);
    var tb = document.createElement("b"); tl.appendChild(tb); var ts = document.createElement("span"); tl.appendChild(ts);
    var best = [0, 0];
    m.forEach(function (r, h) { r.forEach(function (v, d) { if (v > m[best[0]][best[1]]) best = [h, d]; }); });
    function show(h, d) {
      tb.textContent = long[d];
      ts.textContent = m[h][d] + (m[h][d] === 1 ? " carga" : " cargas");
      tr.textContent = (h * 2) + ":00 – " + (h * 2 + 2) + ":00";
    }
    show(best[0], best[1]);
    var g = div("hm", node);
    div("", g);
    days.forEach(function (d) { div("dl", g, d); });
    m.forEach(function (r, h) {
      div("hl", g, (h * 2) + " h");
      r.forEach(function (v, d) {
        var c = div("cell", g);
        c.style.background = "var(--h" + step(v) + ")";
        c.setAttribute("aria-label", long[d] + " " + h * 2 + "-" + (h * 2 + 2) + " h: " + v);
        c.addEventListener("pointerenter", function () { show(h, d); });
      });
    });
    var leg = div("hm-leg", node);
    var labels = ["0", "poco", "", "", "", "", "máx. " + max];
    [0, 1, 2, 3, 4, 5, 6].forEach(function (k) {
      var w = div("", leg); var i = document.createElement("i"); i.style.background = "var(--h" + k + ")"; w.appendChild(i);
      var sp = document.createElement("span"); sp.textContent = labels[k]; w.appendChild(sp);
    });
  };

  // ---------- dispersión con tendencia ----------
  TE.scatter = function (node, o) {
    var H = o.height || 220, pad = { l: 48, r: 10, t: 10, b: 24 };
    var pts = o.points.filter(function (p) { return p.y !== null && !isNaN(p.y); });
    node.classList.add("te-chart");
    if (pts.length < 2) { node.textContent = ""; div("te-empty", node, "Aún no hay cargas suficientes"); return; }
    responsive(node, function (W) {
      node.textContent = "";
      var x0 = pts[0].x, x1 = pts[pts.length - 1].x;
      var ys = pts.map(function (p) { return p.y; });
      var sc = nice(Math.min.apply(null, ys), Math.max.apply(null, ys), 4);
      var s = svg("svg", { width: W, height: H, class: "te-svg" }, node);
      var X = function (v) { return pad.l + ((v - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r); };
      var Y = function (v) { return pad.t + (1 - (v - sc.lo) / (sc.hi - sc.lo || 1)) * (H - pad.t - pad.b); };
      sc.ticks.forEach(function (t) {
        svg("line", { x1: pad.l, x2: W - pad.r, y1: Y(t), y2: Y(t), class: "te-grid" }, s);
        var tx = svg("text", { x: pad.l - 6, y: Y(t) + 4, class: "te-ax", "text-anchor": "end" }, s);
        tx.textContent = F.num(t, 0);
      });
      for (var k = 0; k <= 4; k++) {
        var xv = x0 + ((x1 - x0) * k) / 4;
        var t = svg("text", { x: X(xv), y: H - 6, class: "te-ax", "text-anchor": k === 0 ? "start" : k === 4 ? "end" : "middle" }, s);
        t.textContent = x1 - x0 > 60 * 86400 ? F.month(xv) : F.day(xv);
      }
      var tip = tipBox(node);
      pts.forEach(function (p) {
        var c = svg("circle", { cx: X(p.x), cy: Y(p.y), r: 4, fill: o.color || COLORS[0], stroke: "var(--panel)", "stroke-width": 2 }, s);
        var hit = svg("circle", { cx: X(p.x), cy: Y(p.y), r: 9, fill: "transparent" }, s);
        hit.addEventListener("pointerenter", function () {
          showTip(tip, node, X(p.x), Y(p.y), [{ value: F.date(p.x) }, { value: F.num(p.y, o.decimals || 0) + " " + (o.unit || ""), label: o.label }]);
        });
        hit.addEventListener("pointerleave", function () { tip.style.display = "none"; });
      });
      if (o.trend && pts.length >= 4) {
        var n = pts.length, sx = 0, sy = 0, sxx = 0, sxy = 0;
        pts.forEach(function (p) { var xx = (p.x - x0) / 86400; sx += xx; sy += p.y; sxx += xx * xx; sxy += xx * p.y; });
        var m = (n * sxy - sx * sy) / (n * sxx - sx * sx || 1), b = (sy - m * sx) / n;
        svg("line", { x1: X(x0), y1: Y(b), x2: X(x1), y2: Y(b + (m * (x1 - x0)) / 86400), class: "te-trend" }, s);
      }
    });
  };

  // ---------- línea de tiempo de estados ----------
  TE.timeline = function (node, o) {
    var segs = o.segments, span0 = o.from, span1 = o.to, BH = o.height || 68;
    var lanes = o.lanes || [], LH = 30, LW = 132, axisH = 22;
    node.classList.add("te-chart");
    responsive(node, function (W) {
      node.textContent = "";
      var tip = tipBox(node);
      function bar(s, x0, w0, y, h, g) {
        var x = x0 + ((g.s - span0) / (span1 - span0)) * w0, w = Math.max(1, ((g.e - g.s) / (span1 - span0)) * w0 - 0.5);
        var r = svg("rect", { x: x, y: y, width: w, height: h, rx: 3, fill: o.colors[g.state] || "var(--muted)" }, s);
        r.addEventListener("pointerenter", function () {
          showTip(tip, node, x + w / 2, y, [{ value: o.labels[g.state] || g.state }, { value: F.dt(g.s) + " → " + F.dt(g.e) },
            { value: F.dur((g.e - g.s) / 60) }]);
        });
        r.addEventListener("pointerleave", function () { tip.style.display = "none"; });
      }
      function axis(s, x0, w0, y) {
        var day = span1 - span0 <= 26 * 3600, n = day ? Math.max(4, Math.min(12, Math.floor(w0 / 70))) : 7;
        for (var k = 0; k <= n; k++) {
          var tv = span0 + (span1 - span0) * k / n, x = x0 + w0 * k / n;
          svg("line", { x1: x, x2: x, y1: 0, y2: y, class: "te-grid te-vgrid" }, s);
          if (!day && k === n) continue;
          var t = svg("text", { x: day ? x : x + w0 / n / 2, y: y + 15, class: "te-ax", "text-anchor": day ? (k === 0 ? "start" : k === n ? "end" : "middle") : "middle" }, s);
          t.textContent = day ? F.time(tv) : new Date(tv * 1000).toLocaleDateString("es-ES", { weekday: "short", day: "numeric" });
        }
      }
      // barra grande con todos los estados (y arriba, una marca en cada despertar)
      var MT = (o.marks && o.marks.length) ? 14 : 0;
      var s1 = svg("svg", { width: W, height: MT + BH + 8 + axisH, class: "te-svg" }, node);
      var g1 = svg("g", { transform: "translate(0," + MT + ")" }, s1);
      axis(g1, 0, W, BH + 8);
      segs.forEach(function (g) { bar(g1, 0, W, 4, BH, g); });
      var MC = { se: "#ff0000", drive: "var(--s1)", charge: "var(--s2)", other: "#e8e8ea" };
      (o.marks || []).forEach(function (m) {
        var x = ((m.t - span0) / (span1 - span0)) * W;
        var tri = svg("path", { d: "M" + (x - 6) + " 1L" + (x + 6) + " 1L" + x + " 11Z", fill: MC[m.kind] || "#fff", class: "te-mark" }, s1);
        svg("line", { x1: x, x2: x, y1: MT, y2: MT + BH + 4, stroke: MC[m.kind] || "#fff", "stroke-width": 1, opacity: 0.8 }, s1);
        tri.addEventListener("pointerenter", function () { showTip(tip, node, x, 0, [{ value: "Despertó · " + F.dt(m.t) }, { value: m.label }]); });
        tri.addEventListener("pointerleave", function () { tip.style.display = "none"; });
      });
      if (o.now && o.now < span1) {
        var nx = ((o.now - span0) / (span1 - span0)) * W;
        svg("line", { x1: nx, x2: nx, y1: 0, y2: BH + 8, stroke: "#fff", "stroke-width": 1.5, "stroke-dasharray": "3 3", opacity: 0.7 }, g1);
      }
      if (!lanes.length) return;
      // debajo: una línea de tiempo por cada estado
      var w0 = Math.max(80, W - LW - 70);
      var s2 = svg("svg", { width: W, height: lanes.length * LH + axisH + 6, class: "te-svg te-lanes" }, node);
      lanes.forEach(function (ln, i) {
        var y = i * LH;
        svg("rect", { x: LW, y: y + 6, width: w0, height: LH - 12, rx: 3, fill: "rgba(127,127,127,.10)" }, s2);
        var lab = svg("text", { x: 0, y: y + LH / 2 + 4, class: "te-lane" }, s2); lab.textContent = o.labels[ln] || ln;
        var tot = 0;
        segs.forEach(function (g) { if (g.state === ln) { bar(s2, LW, w0, y + 6, LH - 12, g); tot += g.e - g.s; } });
        var tt = svg("text", { x: W, y: y + LH / 2 + 4, class: "te-ax", "text-anchor": "end" }, s2);
        tt.textContent = tot ? F.dur(tot / 60) : "—";
      });
      axis(s2, LW, w0, lanes.length * LH);
    });
  };

  // ---------- mapa (Google Maps, Google Satélite o Mapas de Apple) ----------
  var TILE = 256;
  var GURL = "https://mt{s}.google.com/vt/lyrs={lyrs}&hl=es&x={x}&y={y}&z={z}&s=Ga";
  var GATTR = "Mapa © Google";
  var LAYERS = { gm: "m", gs: "y" };
  function proj(lat, lon, z) {
    var n = TILE * Math.pow(2, z), s = Math.sin((Math.max(-85, Math.min(85, lat)) * Math.PI) / 180);
    return [((lon + 180) / 360) * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n];
  }
  var BOLT = "M13 2 4 14h7l-1 8 9-12h-7l1-8z";

  // Mapas de Apple (MapKit JS): necesita un token de Apple Developer guardado en Ajustes
  var MK = { state: 0, cbs: [] };
  function mapkitReady(cb) {
    var tok = document.body && document.body.getAttribute("data-mk");
    if (!tok) return cb(new Error("notoken"));
    if (MK.state === 2) return cb(null);
    if (MK.state === 3) return cb(new Error("load"));
    MK.cbs.push(cb);
    if (MK.state === 1) return;
    MK.state = 1;
    var sc = document.createElement("script");
    sc.src = "https://cdn.apple-mapkit.com/mk/5.x.x/mapkit.js";
    sc.crossOrigin = "anonymous";
    sc.onload = function () {
      try {
        window.mapkit.init({ authorizationCallback: function (done) { done(tok); }, language: "es" });
        MK.state = 2;
      } catch (e) { MK.state = 3; }
      MK.cbs.splice(0).forEach(function (f) { f(MK.state === 2 ? null : new Error("init")); });
    };
    sc.onerror = function () { MK.state = 3; MK.cbs.splice(0).forEach(function (f) { f(new Error("load")); }); };
    document.head.appendChild(sc);
  }

  TE.map = function (node, o) {
    node.classList.add("te-map");
    node.textContent = "";
    var layer = o.layer || "gm";
    if (o.tileUrl) layer = "url";                       // LIVE: plantilla propia (con tráfico)
    var tiles = div("te-tiles", node), over = svg("svg", { class: "te-over" }, node);
    var ctr = div("te-zoom", node);
    var plus = document.createElement("button"); plus.textContent = "+"; plus.setAttribute("aria-label", "Acercar"); plus.type = "button";
    var minus = document.createElement("button"); minus.textContent = "−"; minus.setAttribute("aria-label", "Alejar"); minus.type = "button";
    ctr.appendChild(plus); ctr.appendChild(minus);
    var attr = div("te-attr", node);
    var note = div("te-mnote", node); note.hidden = true;
    var apple = null, appleDiv = null;
    var pts = [], placed = {}, userMoved = 0, back = null, backTimer = null;
    function tileUrl(z, x, y) {
      var t = layer === "url" ? o.tileUrl : GURL.replace("{lyrs}", LAYERS[layer] || "m");
      return t.replace("{s}", (x + y) % 4).replace("{x}", x).replace("{y}", y).replace("{z}", z);
    }
    function setAttr() { attr.innerHTML = layer === "url" ? (o.attr || GATTR) : GATTR; }
    setAttr();
    function collect() {
      pts = [];
      (o.routes || (o.route ? [o.route] : [])).forEach(function (r) { r.forEach(function (p) { pts.push(p); }); });
      (o.markers || []).forEach(function (m) { pts.push([m.lat, m.lon]); });
    }
    collect();
    if (!pts.length && !o.live) { div("te-empty", node, "Sin posición"); return; }
    var st = { z: 13, cx: 0, cy: 0 };
    var maxZ = o.maxZ || 20;

    function fit() {
      if (!pts.length) { var c = proj(40.4, -3.7, 6); st = { z: 6, cx: c[0], cy: c[1] }; return; }
      var W = node.clientWidth || 300, H = node.clientHeight || 260;
      var lats = pts.map(function (p) { return p[0]; }), lons = pts.map(function (p) { return p[1]; });
      var z = 17;
      for (; z > 2; z--) {
        var a = proj(Math.max.apply(null, lats), Math.min.apply(null, lons), z), b = proj(Math.min.apply(null, lats), Math.max.apply(null, lons), z);
        if (b[0] - a[0] < W - 60 && b[1] - a[1] < H - 60) break;
      }
      if (o.maxZoom && z > o.maxZoom) z = o.maxZoom;
      var p1 = proj(Math.max.apply(null, lats), Math.min.apply(null, lons), z), p2 = proj(Math.min.apply(null, lats), Math.max.apply(null, lons), z);
      st = { z: z, cx: (p1[0] + p2[0]) / 2, cy: (p1[1] + p2[1]) / 2 };
    }

    function dropBack() {
      clearTimeout(backTimer);
      if (back) { back.remove(); back = null; }
    }
    function checkLoaded() {
      if (!back) return;
      for (var k in placed) if (!placed[k]._ok) return;
      dropBack();
    }
    function freeImg(img) { img.onload = img.onerror = null; img.removeAttribute("src"); img.remove(); }

    function render() {
      if (layer === "apple") return;
      var W = node.clientWidth, H = node.clientHeight;
      if (!W || !H) return;
      var left = st.cx - W / 2, top = st.cy - H / 2, z = st.z, n = Math.pow(2, z);
      // Reutiliza las teselas ya cargadas (sin parpadeos al actualizar en directo)
      var need = {};
      for (var tx = Math.floor(left / TILE); tx <= Math.floor((left + W) / TILE); tx++) {
        for (var ty = Math.floor(top / TILE); ty <= Math.floor((top + H) / TILE); ty++) {
          if (ty < 0 || ty >= n) continue;
          var key = z + "/" + tx + "/" + ty, img = placed[key];
          if (!img) {
            img = document.createElement("img");
            var wx = ((tx % n) + n) % n;
            img.alt = "";
            img.decoding = "async";
            img.draggable = false;
            img.onload = function () { this._ok = true; this.style.opacity = 1; checkLoaded(); };
            img.onerror = function () { this._ok = true; this.style.visibility = "hidden"; checkLoaded(); };
            img.src = tileUrl(z, wx, ty);
            tiles.appendChild(img);
            placed[key] = img;
          }
          img.style.left = tx * TILE - left + "px";
          img.style.top = ty * TILE - top + "px";
          need[key] = 1;
        }
      }
      for (var k in placed) if (!need[k]) { freeImg(placed[k]); delete placed[k]; }
      checkLoaded();
      drawOver(W, H, left, top, z);
    }

    function drawOver(W, H, left, top, z) {
      over.setAttribute("width", W); over.setAttribute("height", H);
      over.textContent = "";
      (o.routes || (o.route ? [o.route] : [])).forEach(function (route) {
        if (route.length < 2) return;
        var d = route.map(function (p, i) { var q = proj(p[0], p[1], z); return (i ? "L" : "M") + (q[0] - left).toFixed(1) + " " + (q[1] - top).toFixed(1); }).join("");
        svg("path", { d: d, class: "te-route-halo" }, over);
        svg("path", { d: d, class: "te-route", style: o.routeColor ? "stroke:" + o.routeColor : null, opacity: o.routes ? 0.55 : 1 }, over);
      });
      (o.markers || []).forEach(function (m) {
        var q = proj(m.lat, m.lon, z), g = svg("g", { class: "te-mk te-mk-" + (m.kind || "pin") }, over);
        var x = q[0] - left, y = q[1] - top;
        if (x < -40 || y < -40 || x > W + 40 || y > H + 40) { g.remove(); return; }
        if (m.heading !== undefined && m.heading !== null) {
          svg("circle", { cx: x, cy: y, r: 16, class: "te-mk-halo" }, g);
          var tr = "translate(" + x + " " + y + ") rotate(" + m.heading + ") scale(" + (o.arrowScale || 1) + ")";
          svg("path", { d: "M0 -13 L-10 11 L0 5.5 Z", transform: tr, class: "te-mk-arrow a1" }, g);
          svg("path", { d: "M0 -13 L10 11 L0 5.5 Z", transform: tr, class: "te-mk-arrow a2" }, g);
          svg("path", { d: "M0 -13 L10 11 L0 5.5 L-10 11 Z", transform: tr, class: "te-mk-arrow ol" }, g);
          return;
        }
        if (m.pin) {
          var wd = Math.max(34, m.pclass ? 34 : 30 + String(m.pin).length * 7), hw = wd / 2, sg = hw - 16;
          svg("path", { d: "M" + x + " " + y + "l-5-7h" + (-sg) + "a11 11 0 0 1 0-22h" + (wd - 22) + "a11 11 0 0 1 0 22h" + (-sg) + "z",
            class: "te-pinp " + (m.pclass || "") }, g);
          if (m.pclass === "x") {
            svg("circle", { cx: x, cy: y - 18, r: 6, class: "te-pinb" }, g);
            svg("path", { d: "M" + (x - 4.2) + " " + (y - 22.2) + "l8.4 8.4", class: "te-pinb" }, g);
          } else if (m.pclass === "dest") {
            var tx0 = svg("text", { x: x, y: y - 13.5, class: "te-pint" }, g); tx0.textContent = "P";
          } else {
            svg("path", { d: "M" + (x - hw + 13) + " " + (y - 25) + "l-4.5 6.5h3.2l-1 5.5 4.6-6.6h-3.2l.9-5.4z", class: "te-pinbolt" }, g);
            var tx = svg("text", { x: x + 5, y: y - 13.5, class: "te-pint" }, g); tx.textContent = m.pin;
          }
          if (m.title) { var t0 = svg("title", {}, g); t0.textContent = m.title; }
          return;
        }
        if (m.bolt) {
          // Supercharger / Tesla: rayo rojo
          svg("circle", { cx: x, cy: y, r: m.r || 11, class: "te-mk-bolt" }, g);
          svg("path", { d: BOLT, transform: "translate(" + (x - 7.2) + " " + (y - 7.2) + ") scale(.6)", class: "te-mk-boltp" }, g);
        } else {
          svg("circle", { cx: x, cy: y, r: m.r || 7, style: m.color ? "fill:" + m.color : null }, g);
        }
        if (m.title) { var t = svg("title", {}, g); t.textContent = m.title; }
      });
    }

    function zoom(dz, px, py) {
      if (layer === "apple") return;
      var W = node.clientWidth, H = node.clientHeight, nz = Math.max(2, Math.min(maxZ, st.z + dz));
      if (nz === st.z) return;
      px = px === undefined ? W / 2 : px; py = py === undefined ? H / 2 : py;
      var wx = st.cx - W / 2 + px, wy = st.cy - H / 2 + py, f = Math.pow(2, nz - st.z);
      // Las teselas de antes se quedan detrás, escaladas, hasta que cargan las nuevas: el mapa nunca se queda en blanco
      dropBack();
      back = tiles;
      back.classList.add("back");
      back.style.transformOrigin = px + "px " + py + "px";
      back.style.transform = "scale(" + f + ")";
      for (var k in placed) if (!placed[k]._ok) freeImg(placed[k]);   // cancela lo que aún no había llegado
      tiles = div("te-tiles", null);
      node.insertBefore(tiles, over);
      placed = {};
      backTimer = setTimeout(dropBack, 2500);
      st.cx = wx * f - px + W / 2; st.cy = wy * f - py + H / 2; st.z = nz;
      render();
    }
    plus.onclick = function () { zoom(1); };
    minus.onclick = function () { zoom(-1); };
    // rueda o panel táctil: como mucho un nivel cada 250 ms (antes cada golpe de rueda pedía decenas de teselas)
    var wheelAcc = 0, wheelAt = 0;
    node.addEventListener("wheel", function (e) {
      if (layer === "apple") return;
      e.preventDefault();
      var dy = e.deltaMode === 1 ? e.deltaY * 40 : e.deltaY;
      wheelAcc += dy;
      var now = Date.now();
      if (now - wheelAt < 250 || Math.abs(wheelAcc) < 40) return;
      var r = node.getBoundingClientRect();
      zoom(wheelAcc < 0 ? 1 : -1, e.clientX - r.left, e.clientY - r.top);
      wheelAcc = 0; wheelAt = now;
    }, { passive: false });
    var drag = null, pinch = null, pointers = {}, raf = 0;
    function frame() { raf = 0; render(); }
    node.addEventListener("pointerdown", function (e) {
      if (layer === "apple") return;
      if (e.target.closest && e.target.closest("button,a,select,.te-mapsel")) return;
      pointers[e.pointerId] = [e.clientX, e.clientY];
      node.setPointerCapture(e.pointerId);
      var ids = Object.keys(pointers);
      if (ids.length === 2) {
        var a = pointers[ids[0]], b = pointers[ids[1]];
        pinch = Math.hypot(a[0] - b[0], a[1] - b[1]); drag = null;
      } else drag = { x: e.clientX, y: e.clientY, cx: st.cx, cy: st.cy };
    });
    node.addEventListener("pointermove", function (e) {
      if (!(e.pointerId in pointers)) return;
      pointers[e.pointerId] = [e.clientX, e.clientY];
      var ids = Object.keys(pointers);
      if (pinch && ids.length === 2) {
        var a = pointers[ids[0]], b = pointers[ids[1]], d = Math.hypot(a[0] - b[0], a[1] - b[1]);
        var r = node.getBoundingClientRect(), mx = (a[0] + b[0]) / 2 - r.left, my = (a[1] + b[1]) / 2 - r.top;
        if (d / pinch > 1.6) { zoom(1, mx, my); pinch = d; } else if (pinch / d > 1.6) { zoom(-1, mx, my); pinch = d; }
      } else if (drag) {
        userMoved = Date.now();
        if (back) dropBack();
        st.cx = drag.cx - (e.clientX - drag.x); st.cy = drag.cy - (e.clientY - drag.y);
        if (!raf) raf = requestAnimationFrame(frame);   // un dibujo por fotograma
      }
    });
    function up(e) { delete pointers[e.pointerId]; if (Object.keys(pointers).length < 2) pinch = null; drag = null; }
    node.addEventListener("pointerup", up);
    node.addEventListener("pointercancel", up);
    node.addEventListener("dblclick", function (e) { var r = node.getBoundingClientRect(); zoom(1, e.clientX - r.left, e.clientY - r.top); });

    // ---- Mapas de Apple ----
    function showNote(t) { note.textContent = t; note.hidden = !t; }
    function appleOn() {
      mapkitReady(function (err) {
        if (layer !== "apple") return;
        if (err) {
          showNote(err.message === "notoken" ? "Para usar Mapas de Apple, pega tu token de MapKit JS en Ajustes. Se muestra Google Maps." :
            "No se pudo cargar Mapas de Apple (revisa el token en Ajustes). Se muestra Google Maps.");
          layer = "gm"; setAttr(); node.classList.remove("apple"); render(); return;
        }
        var mk = window.mapkit;
        appleDiv = div("te-apple", node);
        node.classList.add("apple");
        apple = new mk.Map(appleDiv, { showsZoomControl: true, showsMapTypeControl: false, colorScheme: mk.Map.ColorSchemes.Dark,
          showsPointsOfInterest: true });
        var items = [];
        (o.routes || (o.route ? [o.route] : [])).forEach(function (r) {
          if (r.length < 2) return;
          items.push(new mk.PolylineOverlay(r.map(function (p) { return new mk.Coordinate(p[0], p[1]); }),
            { style: new mk.Style({ strokeColor: o.routeColor || "#ff0000", lineWidth: 3, strokeOpacity: o.routes ? 0.6 : 1 }) }));
        });
        (o.markers || []).forEach(function (m) {
          if (m.heading !== undefined && m.heading !== null) return;
          items.push(new mk.MarkerAnnotation(new mk.Coordinate(m.lat, m.lon), {
            title: m.title || "", color: m.bolt ? "#b8262c" : m.color || "#6b7280", glyphText: m.bolt ? "⚡" : "" }));
        });
        var ov = items.filter(function (i) { return i instanceof mk.Overlay; }), an = items.filter(function (i) { return !(i instanceof mk.Overlay); });
        if (ov.length) apple.addOverlays(ov);
        if (an.length) apple.addAnnotations(an);
        if (items.length) apple.showItems(items, { animate: false, padding: new mk.Padding(40, 40, 40, 40) });
        attr.innerHTML = "Mapas de Apple";
      });
    }
    function appleOff() {
      if (apple) { try { apple.destroy(); } catch (e) {} apple = null; }
      if (appleDiv) { appleDiv.remove(); appleDiv = null; }
      node.classList.remove("apple");
    }
    function setLayer(l) {
      if (l === layer) return;
      showNote("");
      appleOff();
      layer = l;
      if (l === "apple") { appleOn(); return; }
      dropBack();
      for (var k in placed) freeImg(placed[k]);
      placed = {};
      setAttr();
      render();
    }

    fit();
    if (layer === "apple") { layer = "gm"; setLayer("apple"); } else render();
    var lw = node.clientWidth, lh = node.clientHeight;
    if (window.ResizeObserver) new ResizeObserver(function () {
      if (node.clientWidth !== lw || node.clientHeight !== lh) { lw = node.clientWidth; lh = node.clientHeight; if (!o.live) fit(); render(); }
    }).observe(node);
    // API para el modo en directo y el selector de mapas
    var api = {
      update: function (no, opt) {
        for (var k in no) o[k] = no[k];
        collect();
        var first = opt && opt.refit;
        if (first) fit();
        else if (opt && opt.follow && (opt.force || Date.now() - userMoved > 30000)) {
          if (opt.force) userMoved = Date.now();
          var c = proj(opt.follow[0], opt.follow[1], st.z); st.cx = c[0]; st.cy = c[1];
        }
        render();
      },
      zoomTo: function (z) { st.z = z; },
      zoomBy: function (dz) { zoom(dz); },
      recenter: function () { userMoved = 0; },
      setTiles: function (url, attrHtml) { o.tileUrl = url; o.attr = attrHtml || o.attr; layer = "url"; setAttr(); dropBack();
        for (var k in placed) freeImg(placed[k]); placed = {}; render(); },
      setLayer: setLayer,
      layer: function () { return layer; },
      moved: function () { return Date.now() - userMoved < 30000; },
    };
    node._te = api;
    return api;
  };

  // Selector de mapa de cada página (Google Maps, Google Satélite, Mapas de Apple) y botón de guardar
  TE.mapsel = function () {
    document.querySelectorAll(".te-mapsel").forEach(function (box) {
      var sel = box.querySelector("select"), save = box.querySelector("button"), target = document.getElementById(box.getAttribute("data-map"));
      if (!sel || !target) return;
      var saved = sel.value;
      function dirty() { box.classList.toggle("dirty", sel.value !== saved); }
      sel.onchange = function () { if (target._te) target._te.setLayer(sel.value); dirty(); };
      save.onclick = function () {
        save.disabled = true;
        fetch("/log/prefs", { method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CentryEye": "1" },
          body: JSON.stringify({ key: box.getAttribute("data-key"), value: sel.value }) })
          .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Error"); }); })
          .then(function () { saved = sel.value; dirty(); (window.TE_toast || alert)("Mapa guardado: se abrirá así la próxima vez.", "ok"); })
          .catch(function (e) { (window.TE_toast || alert)("No se pudo guardar: " + e.message); })
          .then(function () { save.disabled = false; });
      };
    });
  };

  // Inicializa todos los elementos con data-te="tipo" y datos JSON en data-cfg
  TE.auto = function (root) {
    (root || document).querySelectorAll("[data-te]").forEach(function (n) {
      try { TE[n.getAttribute("data-te")](n, JSON.parse(n.getAttribute("data-cfg"))); }
      catch (e) { n.textContent = "Error al dibujar: " + e.message; }
    });
  };
  document.addEventListener("DOMContentLoaded", function () { TE.auto(); TE.mapsel(); });
})();

/* SentryEye · marco común: menú en el móvil, app de Android y funcionamiento sin conexión */
(function () {
  "use strict";
  var IN_APP = /(Centry|Tesla)Eye-Android/.test(navigator.userAgent); // app SentryEye (y la 4.4.0)
  var BELL = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.9 1.9 0 0 0 3.4 0"/></svg>';
  var GEAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/></svg>';

  function toast(msg, cls) {
    var t = document.querySelector(".te-toast") || document.body.appendChild(document.createElement("div"));
    t.className = "te-toast" + (cls ? " " + cls : ""); t.textContent = msg; t.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(function () { t.hidden = true; }, 4500);
  }
  window.TE_toast = toast;

  // misma escala del menú que en LIVE
  function fit() {
    if (!document.body || !document.body.classList.contains("tdoc")) return;
    var W = window.innerWidth, H = window.innerHeight, k;
    if (W <= 900) k = Math.max(1, Math.min(1.25, W / 380));
    else k = Math.max(1, Math.min(1.9, Math.min(W / 1440, H / 880) * 1.02));
    document.documentElement.style.setProperty("--s", k.toFixed(3));
  }
  window.addEventListener("resize", fit);

  document.addEventListener("DOMContentLoaded", function () {
    var body = document.body, mb = document.getElementById("mb");
    fit();
    // móvil: la flecha abre el menú (como volver al menú en LIVE)
    if (mb) mb.onclick = function () { body.classList.add("menu"); };
    document.querySelectorAll(".tdoc .t-side a").forEach(function (a) {
      a.addEventListener("click", function () { if (a.classList.contains("on")) { body.classList.remove("menu"); } });
    });
    // dentro de la app de Android: accesos a sus pantallas propias
    var menu = document.querySelector(".tdoc .t-menu");
    if (IN_APP && menu && !menu.querySelector('[href="/log/screen#avisos"]')) {
      var grp = menu.querySelector(".t-grp");
      [["/log/screen#app", GEAR, "Ajustes de la app", "Servidor, avisos y batería"], ["/log/screen#avisos", BELL, "Avisos", "Historial de avisos del Centinela"]]
        .forEach(function (r) {
          var a = document.createElement("a"); a.className = "t-row"; a.href = r[0];
          a.innerHTML = "<i>" + r[1] + "</i><div><b></b><span></span></div>";
          a.querySelector("b").textContent = r[2]; a.querySelector("span").textContent = r[3];
          menu.appendChild(a);
        });
    }
    // Diario: se despliega o se recoge al pulsarlo (se recuerda en este dispositivo)
    document.querySelectorAll(".t-row[data-grp]").forEach(function (row) {
      var grp = row.nextElementSibling;
      if (!grp || !grp.classList.contains("t-grp")) return;
      var open = false;
      try { open = localStorage.getItem("te_diary") === "1"; } catch (e) {}
      if (grp.querySelector(".t-sr.on")) open = true; // en el diario se ve dónde estás
      function set(o) { open = o; grp.classList.toggle("open", o); row.classList.toggle("open", o); row.setAttribute("aria-expanded", o ? "true" : "false"); }
      set(open);
      row.addEventListener("click", function (ev) {
        ev.preventDefault(); set(!open);
        try { localStorage.setItem("te_diary", open ? "1" : "0"); } catch (e) {}
      });
    });
    // sin conexión: los formularios no pueden enviarse
    document.addEventListener("submit", function (ev) {
      if (window.TE_OFFLINE || navigator.onLine === false) {
        ev.preventDefault(); toast("Sin conexión con el servidor: no se puede guardar ahora.");
      }
    }, true);
    registerSW();
  });

  // ---- service worker: guarda una copia para abrir LIVE, el diario y el panel sin conexión ----
  function registerSW() {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    if (IN_APP) {
      // en la app de Android la copia sin conexión la guarda la propia app (con la web dentro del APK)
      navigator.serviceWorker.getRegistrations().then(function (rs) { rs.forEach(function (r) { r.unregister(); }); }).catch(function () {});
      return;
    }
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(function () {
      return navigator.serviceWorker.ready;
    }).then(function (reg) {
      if (window.TE_OFFLINE || !reg.active) return;
      var last = 0;
      try { last = +localStorage.getItem("te_warm") || 0; } catch (e) {}
      if (Date.now() - last < 20 * 60 * 1000) return;
      try { localStorage.setItem("te_warm", String(Date.now())); } catch (e) {}
      var urls = ["/log/screen", "/log/live.json", "/log/commands.json", "/log", "/log/places", "/log/drives",
        "/log/charges", "/log/battery", "/log/stats", "/log/vampire", "/log/states", "/log/updates", "/log/query", "/log/maint"];
      if (document.querySelector('a[href="/admin"]')) urls.push("/log/settings", "/admin");
      reg.active.postMessage({ warm: urls });
    }).catch(function () {});
  }
})();

/* SentryEye · avisos en la pantalla del ordenador con sonido de campana (todas las páginas, cualquier aviso) */
(function () {
  "use strict";
  // En la app de Android también sale el aviso en pantalla con la campana (la app deja sonar sin tocar: 4.12+)
  var APPMODE = /(Centry|Tesla)Eye-Android/.test(navigator.userAgent);
  var LAST = null, AC = null, unlocked = false, box = null, hint = null;
  function ctx() {
    if (!AC) { try { AC = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { AC = null; } }
    return AC;
  }
  // Campana en archivo de audio: en iPhone, un <audio> que ha sonado una vez al tocar la pantalla
  // puede volver a sonar más tarde sin tocar nada (el sonido sintetizado no siempre).
  // Un solo <audio>: en iPhone se «bendice» al tocar la pantalla (suena un instante de silencio de verdad, sin silenciar)
  // y desde entonces ese mismo elemento puede sonar la campana más tarde sin tocar nada.
  var AUD = null, AUD_OK = false;
  function aud() {
    if (AUD === null) {
      try { AUD = new Audio(); AUD.preload = "auto"; AUD.setAttribute("playsinline", ""); AUD.setAttribute("webkit-playsinline", ""); }
      catch (e) { AUD = false; }
    }
    return AUD;
  }
  function unlockAudio() {
    var a = aud();
    if (!a || AUD_OK) return;
    try {
      a.muted = false; a.volume = 1;
      a.src = "/static/silence.wav?v=1";
      var p = a.play();
      if (p && p.then) p.then(function () { AUD_OK = true; }).catch(function () {}); else AUD_OK = true;
    } catch (e) {}
  }
  function unlock() {
    unlockAudio();
    var c = ctx();
    if (!c) return;
    try {
      // iPhone/iPad: el sonido solo se desbloquea tocando algo y reproduciendo de verdad (un instante en silencio)
      if (c.state !== "running") c.resume();
      if (!unlocked) {
        var b = c.createBuffer(1, 1, 22050), src = c.createBufferSource();
        src.buffer = b; src.connect(c.destination); src.start(0);
      }
    } catch (e) {}
    unlocked = true;
    if (hint) { hint.remove(); hint = null; }
  }
  ["pointerdown", "pointerup", "touchend", "click", "keydown"].forEach(function (t) {
    document.addEventListener(t, unlock, { once: false, passive: true });
  });
  // iPhone: que la campana suene aunque el interruptor de silencio esté puesto (iOS 17 o posterior)
  try { if (navigator.audioSession) navigator.audioSession.type = "playback"; } catch (e) {}
  // campana sintetizada: varios parciales que se apagan poco a poco
  function bell(times) {
    try { if (navigator.vibrate) navigator.vibrate(times > 1 ? [200, 120, 200, 120, 200] : 200); } catch (e) {}
    var a = aud();
    if (a) {
      try {
        a.muted = false; a.volume = 1;
        a.src = "/static/" + (times > 1 ? "bell3" : "bell") + ".wav?v=1";
        var p = a.play();
        if (p && p.catch) p.catch(function () { synth(times); showHint(); });
        return;
      } catch (e) { /* sigue con el sonido sintetizado */ }
    }
    synth(times);
  }
  function showHint() {
    if (unlocked || hint || !document.body || APPMODE) return;
    hint = el("button", "ce-hint", undefined, document.body);
    hint.type = "button";
    hint.innerHTML = "<b>\ud83d\udd14 Activar el sonido de los avisos</b><span>" +
      (("ontouchstart" in window) ? "Toca aquí una vez" : "Pulsa aquí una vez") + ": " +
      (IOS ? "el iPhone no deja sonar nada hasta que tocas la pantalla." : "el navegador no deja sonar nada hasta entonces.") + "</span>";
    hint.onclick = function () { unlock(); bell(1); };
  }
  var IOS = /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  function synth(times) {
    var c = ctx();
    if (!c) return;
    if (c.state !== "running") { try { c.resume(); } catch (e) {} }
    var t0 = c.currentTime + 0.02;
    for (var k = 0; k < (times || 1); k++) {
      var t = t0 + k * 0.9;
      [[880, 0.5, 2.6], [1760, 0.22, 1.6], [2640, 0.12, 1.1], [3520, 0.06, 0.7], [1318.5, 0.18, 2.0]].forEach(function (p) {
        var o = c.createOscillator(), g = c.createGain();
        o.type = "sine"; o.frequency.value = p[0];
        g.gain.setValueAtTime(0.0001, t);
        g.gain.exponentialRampToValueAtTime(p[1] * 0.5, t + 0.012);
        g.gain.exponentialRampToValueAtTime(0.0001, t + p[2]);
        o.connect(g); g.connect(c.destination);
        o.start(t); o.stop(t + p[2] + 0.05);
      });
    }
  }
  function el(tag, cls, text, parent) {
    var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text;
    if (parent) parent.appendChild(n); return n;
  }
  function show(ev) {
    if (!box) box = el("div", "ce-alerts", undefined, document.body);
    var a = el("div", "ce-alert s" + Math.min(2, ev.severity || 0), undefined, box);
    a.setAttribute("role", "alert");
    el("i", "ce-bell", "🔔", a);
    var tx = el("div", "tx", undefined, a);
    el("b", "", ev.title || "Aviso", tx);
    var z = [ev.zone, ev.detail].filter(function (x) { return x; }).join(" · ");
    if (z) el("span", "", z, tx);
    el("small", "", new Date(ev.ts * 1000).toLocaleString("es-ES", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }), tx);
    var x = el("button", "ce-x", "×", a); x.type = "button"; x.setAttribute("aria-label", "Cerrar aviso");
    x.onclick = function () { a.remove(); };
    a.onclick = function (e) {
      if (e.target !== x) location.href = ev.type === "MAINTENANCE" ? "/log/maint" : ev.type === "PAIR_REQUEST" ? "/admin#moviles" :
        "/log/screen#seguridad";
    };
    setTimeout(function () { if (a.parentNode) a.classList.add("old"); }, 60000);
    while (box.children.length > 4) box.removeChild(box.firstChild);
  }
  // globo rojo en «Servidor» con los móviles que piden conectarse (y en el icono de la web app del iPhone)
  function badge(n) {
    n = +n || 0;
    document.querySelectorAll('.t-menu a[href="/admin"] > i').forEach(function (i) {
      var b = i.querySelector(".ce-badge");
      if (!n) { if (b) b.remove(); return; }
      if (!b) { b = document.createElement("em"); b.className = "ce-badge"; b.title = "Móviles que piden conectarse"; i.appendChild(b); }
      b.textContent = n;
    });
    try { if (navigator.setAppBadge) { if (n) navigator.setAppBadge(n); else navigator.clearAppBadge(); } } catch (e) {}
  }
  // Servidor → Móviles: actualizar solo esa parte (botón, avisos nuevos y botones de la lista)
  var MV_BUSY = false;
  function mvSet(j) {
    var sec = document.getElementById("moviles");
    if (!sec || !j || j.html === undefined) return;
    sec.innerHTML = j.html;
    sec.setAttribute("data-v", j.v);
    if (j.pairs !== undefined) badge(j.pairs);
    sec.classList.remove("mv-flash"); void sec.offsetWidth; sec.classList.add("mv-flash");
  }
  function mvRefresh() {
    var sec = document.getElementById("moviles");
    if (!sec || MV_BUSY) return;
    MV_BUSY = true; sec.classList.add("mv-busy");
    fetch("/admin/moviles.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; })
      .then(mvSet).catch(function () {}).then(function () { MV_BUSY = false; sec.classList.remove("mv-busy"); });
  }
  function mvMsg(t) {
    var sec = document.getElementById("moviles");
    if (!sec || !t) return;
    var m = el("div", "mv-msg", t, null);
    sec.insertBefore(m, sec.children[2] || null);
    setTimeout(function () { m.remove(); }, 6000);
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest && ev.target.closest("#moviles .mv-ref");
    if (b) { ev.preventDefault(); mvRefresh(); }
  });
  document.addEventListener("submit", function (ev) {
    var f = ev.target;
    if (!f.closest || !f.closest("#moviles") || !window.fetch || !window.URLSearchParams) return;
    ev.preventDefault();
    var sub = ev.submitter, data = new URLSearchParams(new FormData(f));
    if (sub && sub.name) data.set(sub.name, sub.value);
    var act = (sub && sub.getAttribute("formaction")) || f.getAttribute("action");
    if (sub && sub.classList.contains("mv-del") && !confirm("¿Borrar este móvil de la lista?")) return;
    fetch(act, { method: "POST", credentials: "same-origin", headers: { "X-CentryEye": "1",
      "Content-Type": "application/x-www-form-urlencoded" }, body: data.toString() })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { if (j) { mvSet(j); mvMsg(j.msg); } else location.reload(); })
      .catch(function () { location.reload(); });
  });
  // globo con los avisos sin ver en «Seguridad» (en LIVE lo lleva screen.js; se quitan al abrir «Ver historial»)
  var SEC_N = 0, CAM_N = 0;
  function camCount(j, first) {
    var seen = 0;
    try { seen = +localStorage.getItem("ce_cam_seen") || 0; if (!seen) { seen = Date.now(); localStorage.setItem("ce_cam_seen", String(seen)); } } catch (e) {}
    var evs = (j.events || []).filter(function (e) { return e.clip || e.recording === true; });
    CAM_N = first ? evs.filter(function (e) { return e.ts * 1000 > seen; }).length : CAM_N + evs.length;
    document.querySelectorAll('.t-menu a[href="/log/screen#camaras"] > i').forEach(function (i) {
      var b = i.querySelector(".ce-badge");
      if (!CAM_N) { if (b) b.remove(); return; }
      if (!b) { b = el("em", "ce-badge", "", i); b.title = "Grabaciones sin ver"; }
      b.textContent = CAM_N > 99 ? "99+" : CAM_N;
    });
  }
  function secCount(j, first) {
    var seen = 0;
    try { seen = +localStorage.getItem("ce_ev_seen") || 0; if (!seen) { seen = Date.now(); localStorage.setItem("ce_ev_seen", String(seen)); } } catch (e) {}
    var evs = (j.events || []).filter(function (e) { return e.notify !== false; });
    SEC_N = first ? evs.filter(function (e) { return e.ts * 1000 > seen; }).length : SEC_N + evs.length;
    document.querySelectorAll('.t-menu a[href="/log/screen#seguridad"] > i').forEach(function (i) {
      var b = i.querySelector(".ce-badge");
      if (!SEC_N) { if (b) b.remove(); return; }
      if (!b) { b = el("em", "ce-badge", "", i); b.title = "Avisos sin ver"; }
      b.textContent = SEC_N > 99 ? "99+" : SEC_N;
    });
  }
  function poll() {
    var url = "/log/events.json" + (LAST === null ? "" : "?after=" + LAST);
    fetch(url, { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
      if (!j) return;
      if (j.pairs !== undefined) badge(j.pairs);
      var mv = document.getElementById("moviles");
      if (mv && j.pv !== undefined && String(j.pv) !== mv.getAttribute("data-v")) mvRefresh();
      if (!document.getElementById("v-seguridad")) { secCount(j, LAST === null); camCount(j, LAST === null); }
      // solo los avisos marcados para la app (Ajustes -> Alertas -> columna «App»)
      function want(e) { return e.notify !== false; }
      if (LAST === null) {
        // primera vez en esta página: se enseñan los de los últimos 2 min que no se vieron en este navegador
        // (p. ej. el aviso de prueba de Ajustes -> Alertas, que se crea justo antes de recargar la página)
        var raw = null;
        try { raw = localStorage.getItem("ce_last_ev"); } catch (e) {}
        var seen = raw === null ? null : (+raw || 0);
        LAST = j.last || 0;
        var fresh = (j.events || []).filter(function (e) {
          return want(e) && (seen === null ? false : e.id > seen) && Date.now() / 1000 - e.ts < 120;
        });
        if (fresh.length) { fresh.reverse().forEach(show); bell(1); }
      } else if (j.events && j.events.length) {
        var nw = j.events.filter(want);
        if (nw.length) {
          nw.forEach(show);
          var sev = Math.max.apply(null, nw.map(function (e) { return e.severity || 0; }));
          bell(sev >= 2 ? 3 : 1);
          if (!unlocked) showHint();
        }
        LAST = j.last;
      }
      try { localStorage.setItem("ce_last_ev", String(LAST)); } catch (e) {}
    }).catch(function () {});
  }
  // pie del menú: el usuario con el que has entrado (también en copias guardadas de la app)
  var OUT_IC = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" ' +
    'stroke-linejoin="round"><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3"/><path d="M10 16l-4-4 4-4"/><path d="M6 12h10"/></svg>';
  function who() {
    var acc = document.querySelectorAll(".t-acct");
    if (!acc.length || window.TE_OFFLINE) return;
    fetch("/log/me.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        if (!j || j.user === undefined) return;
        acc.forEach(function (a) {
          if ((a.getAttribute("data-user") || "") === (j.user || "")) return;
          a.setAttribute("data-user", j.user || "");
          a.innerHTML = "";
          if (!j.user) {
            var i = el("a", "t-in", "Entrar con tu usuario", a); i.href = "/login";
            el("small", "", "para ver Ajustes, Servidor y Usuarios", a);
            return;
          }
          var w = el("div", "t-who", undefined, a);
          el("b", "", j.user, w); el("small", "", j.role === "admin" ? "Administrador" : "Usuario", w);
          var o = el("a", "t-out", undefined, a); o.href = "/logout"; o.title = "Salir"; o.innerHTML = OUT_IC + "<span>Salir</span>";
          var p = el("a", "t-pw", "Cambiar contraseña", a); p.href = "/password";
        });
      }).catch(function () {});
  }
  // Servidor → E-mail: al elegir la cuenta (Google, Outlook…) se rellenan el servidor, el puerto y la ayuda
  function mailForm() {
    document.querySelectorAll("form.mailf").forEach(function (f) {
      var P = {}; try { P = JSON.parse(f.getAttribute("data-presets") || "{}"); } catch (e) {}
      var sel = f.querySelector("select[name=provider]");
      if (!sel) return;
      sel.onchange = function () {
        var p = P[sel.value]; if (!p) return;
        f.querySelector("input[name=host]").value = p.host || "";
        f.querySelector("input[name=port]").value = p.port || "";
        f.querySelector("select[name=security]").value = p.security || "starttls";
        var hp = f.querySelector(".mail-help"); if (hp) hp.textContent = p.help || "";
        var adv = f.querySelector("details"); if (adv) adv.open = sel.value === "other";
        var pw = f.querySelector("input[name=password]");
        if (pw) { pw.value = ""; pw.placeholder = sel.value === "brevo" ? "clave API de Brevo (empieza por xkeysib-)" : "contraseña de aplicación"; }
        var pl = f.querySelector("label input[name=password]"); if (pl && pl.parentNode.firstChild.nodeType === 3) pl.parentNode.firstChild.nodeValue = sel.value === "brevo" ? "Clave API" : "Contraseña";
      };
      // el cifrado va con el puerto: 465 = SSL, 587 = STARTTLS
      var port = f.querySelector("input[name=port]"), sec = f.querySelector("select[name=security]");
      if (port && sec) port.addEventListener("input", function () {
        if (port.value.trim() === "465") sec.value = "ssl";
        else if (port.value.trim() === "587") sec.value = "starttls";
      });
    });
  }
  // Servidor → E-mail: Guardar, Enviar correo de prueba y Diagnosticar sin recargar la página
  // (así no se pierde lo escrito y el resultado sale justo debajo de los botones)
  document.addEventListener("submit", function (ev) {
    var f = ev.target;
    if (!f.classList || !f.classList.contains("mailf") || !window.fetch) return;
    ev.preventDefault();
    var sub = ev.submitter, act = (sub && sub.getAttribute("formaction")) || f.getAttribute("action");
    var data = new URLSearchParams(new FormData(f));
    var res = f.querySelector(".mail-res"), btns = f.querySelectorAll("button");
    var label = /diag/.test(act) ? "Diagnosticando la conexión (puede tardar unos segundos)…" : /test/.test(act) ?
      "Enviando el correo de prueba…" : /clear/.test(act) ? "Quitando la cuenta…" : "Guardando…";
    if (res) { res.className = "mail-res busy"; res.textContent = label; }
    btns.forEach(function (b) { b.disabled = true; });
    fetch(act, { method: "POST", credentials: "same-origin", headers: { "X-CentryEye": "1",
      "Content-Type": "application/x-www-form-urlencoded" }, body: data.toString() })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        var sec = document.getElementById("email");
        if (j.ok && j.html && sec) {
          sec.innerHTML = j.html; mailForm();
          var r2 = sec.querySelector(".mail-res"); if (r2) { r2.className = "mail-res ok"; r2.textContent = j.msg || "Hecho."; }
          return;
        }
        if (j.html && sec) {
          // error: se conserva lo escrito y solo se actualizan el estado y el diagnóstico
          var tmp = document.createElement("div"); tmp.innerHTML = j.html;
          ["mail-st", "mail-diag"].forEach(function (c) {
            var nw = tmp.querySelector("." + c), old = sec.querySelector("." + c);
            if (nw && old) old.replaceWith(nw); else if (nw && c === "mail-diag") f.appendChild(nw);
          });
        }
        if (res) { res.className = "mail-res " + (j.ok ? "ok" : "err"); res.textContent = j.msg || (j.ok ? "Hecho." : "No se pudo."); }
      })
      .catch(function (e) { if (res) { res.className = "mail-res err"; res.textContent = "Sin respuesta del servidor: " + e.message; } })
      .then(function () { btns.forEach(function (b) { b.disabled = false; }); });
  });
  // Ajustes -> Alertas: notificaciones del sistema (Windows / macOS) en este ordenador, también con la página cerrada
  function pushHere() {
    var box = document.getElementById("push-here");
    if (!box) return;
    var st = box.querySelector(".ph-s"), bt = box.querySelector(".ph-b");
    function set(msg, btn, ok) {
      st.textContent = msg; box.classList.toggle("ok", !!ok);
      bt.hidden = !btn; if (btn) bt.textContent = btn;
    }
    if (APPMODE) return set("En la app de Android los avisos llegan como notificaciones del móvil.", null, true);
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window))
      return set("Este navegador no admite notificaciones. Los avisos saldrán solo con la página abierta.", null);
    var vk = box.getAttribute("data-vk"), reg = null;
    function b64(s) {
      s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "=";
      var r = atob(s), o = new Uint8Array(r.length); for (var i = 0; i < r.length; i++) o[i] = r.charCodeAt(i); return o;
    }
    function post(url, body) {
      return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CentryEye": "1" },
        body: JSON.stringify(body) }).then(function (r) { return r.json(); });
    }
    function refresh() {
      reg.pushManager.getSubscription().then(function (sub) {
        if (sub && Notification.permission === "granted") {
          post("/log/push/subscribe", { subscription: sub.toJSON(), label: navigator.userAgent }).catch(function () {});
          set("✓ Notificaciones activadas en este ordenador: llegan aunque cierres la página.", null, true);
        } else if (Notification.permission === "denied") {
          set("Notificaciones bloqueadas para esta web: actívalas en el candado de la barra de direcciones y recarga.", null);
        } else set("Este ordenador aún no recibe notificaciones del sistema (solo con la página abierta).", "Activar en este ordenador");
      });
    }
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(function (r) { reg = r; refresh(); })
      .catch(function () { set("No se pudo preparar (la web debe ir por https).", null); });
    bt.onclick = function () {
      if (!reg) return;
      Notification.requestPermission().then(function (perm) {
        if (perm !== "granted") throw new Error("permiso no concedido");
        return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(vk) });
      }).then(function (sub) { return post("/log/push/subscribe", { subscription: sub.toJSON(), label: navigator.userAgent }); })
        .then(refresh).catch(function (e) { set("No se pudieron activar: " + e.message, "Activar en este ordenador"); });
    };
  }
  // páginas cargadas sin recargar (navegación del menú): preparar sus formularios
  document.addEventListener("ce:doc", function () { mailForm(); pushHere(); });
  document.addEventListener("DOMContentLoaded", function () {
    mailForm();
    pushHere();
    if (document.querySelector("form[action='/login']")) return;
    who();
    // iPhone/iPad: cada vez que se abre la web app hay que tocar una vez para que pueda sonar
    if (IOS && !APPMODE) setTimeout(showHint, 1500);
    poll();
    setInterval(function () { if (!window.TE_OFFLINE && !document.hidden) poll(); }, 8000);
    // al volver a la web app (iPhone) o a la pestaña: comprobar enseguida
    document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
    // un aviso push recibido con la web app abierta: mostrarlo ya con la campana
    if (navigator.serviceWorker) navigator.serviceWorker.addEventListener("message", function (m) {
      if (m.data && m.data.type === "ce-push") poll();
    });
  });
  window.CE_bell = bell;   // para «Probar sonido»
  window.CE_unlock = unlock;
  window.CE_poll = poll;
})();

/* SentryEye · el menú de la izquierda se queda donde estaba al pulsar cualquier botón (aunque se cargue otra página).
   Se guarda el botón pulsado y a qué altura estaba; en la página nueva ese mismo botón vuelve a quedar a la misma altura
   (el script en línea de justo después del menú lo hace antes de pintar; aquí solo se corrige si cambia algo al cargar). */
(function () {
  "use strict";
  var K = "ce_side";
  function side() { return document.querySelector(".t-side"); }
  function save(a) {
    var s = side();
    if (!s) return;
    var v = { h: a ? a.getAttribute("href") : "", o: 0, y: s.scrollTop, t: Date.now() };
    if (a) v.o = a.getBoundingClientRect().top - s.getBoundingClientRect().top;
    try { sessionStorage.setItem(K, JSON.stringify(v)); } catch (e) {}
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest(".t-side a[href]");
    if (a) save(a);
  }, true);
  window.addEventListener("pagehide", function () {
    var v = null;
    try { v = JSON.parse(sessionStorage.getItem(K) || "null"); } catch (e) {}
    if (!v || Date.now() - v.t > 3000) save(null);      // se sale sin pulsar el menú: se guarda solo la posición
  });
  var touched = false;
  function mark() { touched = true; }
  function again() { if (!touched && window.__ceSide) window.__ceSide(); }
  function init() {
    var s = side();
    if (!s) return;
    ["wheel", "touchstart", "mousedown", "keydown"].forEach(function (ev) { s.addEventListener(ev, mark, { passive: true }); });
    again();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(again);
    window.addEventListener("load", again);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();


/* SentryEye · navegación sin recargar la página.
   El menú de la izquierda se carga una sola vez (con la pantalla principal) y al pulsar cualquier botón solo se cambia
   la parte de la derecha con lo que manda el servidor: el menú no se vuelve a dibujar y no da saltos.
   Funciona igual en el navegador, en la web app del iPhone/iPad y en la app de Android. */
(function () {
  "use strict";
  if (!window.fetch || !window.DOMParser || !(window.history && history.pushState)) return;
  var SKIP = /^\/(logout|login|password)(\/|$)|^\/log\/(simple|export|cams\/|push\/)|^\/admin\/connect|\.(json|csv|gpx|zip|mp4|png|jpg|webp|wav)$/;
  function shell() { return document.getElementById("v-simple") && document.querySelector("main.t-main"); }
  // Al pulsar con el ratón un botón del menú el navegador lo enfoca y desplaza el menú para «enseñarlo»: ese era el
  // salto. Con el ratón no se enfoca (con el teclado, sí).
  document.addEventListener("mousedown", function (e) {
    var a = e.target.closest && e.target.closest(".t-side a[href], .t-side button");
    if (a && e.button === 0) e.preventDefault();
  }, true);
  function inShellDoc() { return shell() && document.body.classList.contains("ce-docmode"); }
  function sameOrigin(u) { return u.origin === location.origin; }
  function docPath(u) { return (u.pathname === "/log" || u.pathname.indexOf("/log/") === 0 || u.pathname === "/admin" || u.pathname === "/admin/") && u.pathname !== "/log/screen"; }
  function screenView(u) { return u.pathname === "/log/screen"; }

  var seq = 0;
  function load(url, opt) {
    opt = opt || {};
    var my = ++seq;
    document.documentElement.classList.add("ce-nav");
    var init = { credentials: "same-origin", method: opt.method || "GET", headers: { "X-CE-Pjax": "1", "Accept": "text/html" }, redirect: "follow" };
    if (opt.body !== undefined) init.body = opt.body;
    if (typeof opt.body === "string") init.headers["Content-Type"] = "application/x-www-form-urlencoded";
    return fetch(url, init).then(function (r) {
      var ct = r.headers.get("Content-Type") || "";
      if (ct.indexOf("text/html") < 0) throw new Error("no es una página");
      var fin = r.url || url;
      return r.text().then(function (html) { return { html: html, url: fin }; });
    }).then(function (res) {
      if (my !== seq) return;
      var d = new DOMParser().parseFromString(res.html, "text/html");
      var main = d.querySelector("main.t-doc");
      var u = new URL(res.url, location.href);
      if (!main || screenView(u) || d.body.getAttribute("data-boot")) throw new Error("no es una página del panel");
      apply(d, main, u, opt);
    }).catch(function (e) {
      if (my !== seq) return;
      document.documentElement.classList.remove("ce-nav");
      if (opt.form) { opt.form.setAttribute("data-ce-full", "1"); HTMLFormElement.prototype.submit.call(opt.form); }
      else location.href = url;
    });
  }

  function markMenu(u) {
    var path = u.pathname.replace(/\/$/, "") || "/";
    document.querySelectorAll(".t-side a[href]").forEach(function (a) {
      var h = a.getAttribute("href");
      if (h.charAt(0) === "#") { if (a.hasAttribute("data-v")) a.classList.remove("on"); return; }
      var hu = new URL(h, location.href);
      if (!sameOrigin(hu) || hu.hash) return;
      var hp = hu.pathname.replace(/\/$/, "") || "/";
      a.classList.toggle("on", hp === path || (hp !== "/log" && hp !== "/admin" && path.indexOf(hp + "/") === 0));
    });
  }

  function apply(d, main, u, opt) {
    var b = document.body, node = document.adoptNode(main);
    if (d.body.getAttribute("data-mk")) b.setAttribute("data-mk", d.body.getAttribute("data-mk"));
    if (shell()) {
      var wrap = document.querySelector(".ce-docwrap");
      if (!wrap) {
        wrap = document.createElement("div"); wrap.className = "tdoc ce-docwrap";
        document.querySelector("main.t-main").insertAdjacentElement("afterend", wrap);
      }
      wrap.textContent = "";
      wrap.appendChild(node);
      b.classList.add("ce-docmode");
      b.classList.add("detail");                    // en el móvil: se ve la página (el menú, con la flecha)
      var mb = node.querySelector("#mb");
      if (mb) mb.onclick = function () { b.classList.remove("detail"); };
      markMenu(u);
    } else {
      // página del panel suelta (sin la pantalla principal): se cambia solo la parte derecha y se marca el menú
      var old = document.querySelector("main.t-doc");
      old.replaceWith(node);
      var ns = d.querySelector(".t-side");
      if (ns) {
        var cur = document.querySelectorAll(".t-side a[href]"), neu = ns.querySelectorAll("a[href]");
        if (cur.length === neu.length) for (var i = 0; i < cur.length; i++) cur[i].className = neu[i].className;
        else markMenu(u);
      }
      var mb2 = node.querySelector("#mb");
      if (mb2) mb2.onclick = function () { b.classList.add("menu"); };
      b.classList.remove("menu");
    }
    document.title = d.title || document.title;
    var url = u.pathname + u.search + u.hash;
    if (opt.replace) history.replaceState({ ce: 1 }, "", url);
    else if (opt.push !== false) history.pushState({ ce: 1 }, "", url);
    node.scrollTop = 0;
    if (window.TE && TE.auto) { TE.auto(node); if (TE.mapsel) TE.mapsel(); }
    document.dispatchEvent(new CustomEvent("ce:doc", { detail: node }));
    b.classList.remove("ce-boot");
    document.documentElement.classList.remove("ce-nav");
    if (u.hash) { var t = document.getElementById(u.hash.slice(1)); if (t) t.scrollIntoView(); }
  }

  function toView(hash, push) {
    // de una página del panel a una pantalla de la principal (Controles, Seguridad, Cámaras…)
    var b = document.body;
    b.classList.remove("ce-docmode");
    var wrap = document.querySelector(".ce-docwrap");
    if (wrap) wrap.textContent = "";
    document.title = "SentryEye";
    if (push !== false) history.pushState({ ce: 1 }, "", "/log/screen" + (hash || ""));
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    b.classList.add("detail");
  }

  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target || a.hasAttribute("download") || a.hasAttribute("data-no-ajax")) return;
    var raw = a.getAttribute("href");
    if (!raw || raw.indexOf("javascript:") === 0) return;
    var u = new URL(raw, location.href);
    if (!sameOrigin(u) || SKIP.test(u.pathname)) return;
    if (raw.charAt(0) === "#") {
      if (inShellDoc() && a.closest(".t-side")) { e.preventDefault(); toView(raw); }
      return;                                         // en la pantalla principal lo lleva screen.js
    }
    if (screenView(u)) {
      if (shell()) { e.preventDefault(); toView(u.hash); }
      return;                                         // desde una página suelta: se abre la principal
    }
    if (!docPath(u)) return;
    if (a.classList.contains("on") && a.closest(".t-side") && inShellDoc() && u.pathname === location.pathname && u.search === location.search) {
      e.preventDefault(); document.body.classList.add("detail"); return;
    }
    e.preventDefault();
    load(u.href);
  });

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (e.defaultPrevented || !f || f.hasAttribute("data-ce-full") || f.target) return;
    if (!f.closest("main.t-doc")) return;
    var u = new URL(f.getAttribute("action") || location.href, location.href);
    if (!sameOrigin(u) || SKIP.test(u.pathname) || !docPath(u)) return;
    var sub = e.submitter, fd;
    try { fd = new FormData(f, sub); } catch (x) { fd = new FormData(f); if (sub && sub.name) fd.append(sub.name, sub.value); }
    var method = (f.getAttribute("method") || "get").toUpperCase();
    e.preventDefault();
    if (method === "GET") {
      u.search = new URLSearchParams(fd).toString();
      load(u.href, { form: f });
      return;
    }
    var multi = (f.getAttribute("enctype") || "").indexOf("multipart") >= 0;
    var body = multi ? fd : new URLSearchParams(fd).toString();
    load(u.href, { method: "POST", body: body, form: f });
  });

  window.addEventListener("popstate", function () {
    var u = new URL(location.href);
    if (shell()) {
      if (screenView(u)) toView(u.hash, false);
      else if (docPath(u)) load(u.href, { push: false });
    } else if (docPath(u) && document.querySelector("main.t-doc")) load(u.href, { push: false });
  });

  function boot() {
    var b = document.body, p = b && b.getAttribute("data-boot");
    if (p && shell()) load(p, { replace: true });
    else if (b) b.classList.remove("ce-boot");
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})();

// Botones «Copiar» (Servidor → Datos para hacerlo a mano): copian solo su línea
(function () {
  function fallback(t) {
    var a = document.createElement("textarea"); a.value = t; a.setAttribute("readonly", "");
    a.style.position = "fixed"; a.style.opacity = "0"; document.body.appendChild(a); a.select();
    try { document.execCommand("copy"); } catch (e) {} a.remove();
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target && ev.target.closest ? ev.target.closest("[data-copy]") : null;
    if (!b) return;
    ev.preventDefault();
    var t = b.getAttribute("data-copy") || "";
    var done = function () { var o = b.textContent; b.textContent = "Copiado ✓"; b.classList.add("ok"); setTimeout(function () { b.textContent = o; b.classList.remove("ok"); }, 1500); };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(t).then(done, function () { fallback(t); done(); });
    else { fallback(t); done(); }
  });
})();
