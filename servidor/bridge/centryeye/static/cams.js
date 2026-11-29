/* SentryEye · Cámaras: grabaciones de la Raspberry Pi Box Car SentryEye (Centinela y dashcam), directo y configuración
   (con el mismo menú que TeslaBox: General · Dashcam · Centinela, más Destinos y Raspberry Pi Box Car SentryEye) y Lectura USB. */
(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function h(tag, cls, text, p) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; if (p) p.appendChild(e); return e; }
  var ANG = ["front", "back", "left_repeater", "right_repeater", "left_pillar", "right_pillar"];
  var LBL = { mosaic: "Mosaico", front: "Delantera", back: "Trasera", left_repeater: "Lateral izq.", right_repeater: "Lateral der.",
    left_pillar: "Pilar izq.", right_pillar: "Pilar der." };
  var ICO = {
    play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6.5 4.5h4v15h-4zM13.5 4.5h4v15h-4z"/></svg>',
    dl: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 19.5h14"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 6.5h16M9.5 6.5V4.8c0-.6.5-1 1-1h3c.6 0 1 .4 1 1v1.7M6.2 6.5l.9 12.6c.1 1 .9 1.8 1.9 1.8h6c1 0 1.8-.8 1.9-1.8l.9-12.6"/></svg>',
    full: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>',
    gear: '<svg viewBox="0 0 24 24" fill="currentColor"><path fill-rule="evenodd" d="M10.3 2.5h3.4l.5 2.6 1.8.8 2.2-1.5 2.4 2.4-1.5 2.2.8 1.8 2.6.5v3.4l-2.6.5-.8 1.8 1.5 2.2-2.4 2.4-2.2-1.5-1.8.8-.5 2.6h-3.4l-.5-2.6-1.8-.8-2.2 1.5-2.4-2.4 1.5-2.2-.8-1.8-2.6-.5v-3.4l2.6-.5.8-1.8-1.5-2.2 2.4-2.4 2.2 1.5 1.8-.8zM12 8.6a3.4 3.4 0 1 0 0 6.8 3.4 3.4 0 0 0 0-6.8z"/></svg>',
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>',
    usb: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v14M12 3l-2.5 3M12 3l2.5 3M12 12l-4-2v-2.5M12 14l4-2V9.5"/><circle cx="12" cy="19" r="2"/><rect x="6.6" y="5.6" width="2.8" height="2" rx=".4"/><circle cx="16" cy="8.5" r="1"/></svg>',
    cam: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="7" width="13" height="10" rx="2"/><path d="M16 10.5l5-3v9l-5-3"/></svg>',
  };
  var S = { list: [], cur: null, sel: ["mosaic"], admin: false, box: {}, stream: {}, streamOn: false, tab: "ev", timer: null, cfg: null,
    usb: null, drive: "", ucur: null, useg: 0 };
  var vids = [];

  function postJSON(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CentryEye": "1" },
      body: JSON.stringify(body || {}) }).then(function (r) { return r.json().then(function (j) {
        if (!r.ok || j.ok === false) throw new Error(j.error || j.msg || "Error"); return j; }); });
  }
  function note(msg, err) {
    var t = $("toast"); if (!t) return alert(msg);
    t.className = "t-toast " + (err ? "err" : "ok"); t.textContent = msg; t.hidden = false;
    clearTimeout(note._t); note._t = setTimeout(function () { t.hidden = true; }, 4500);
  }
  function fmtDate(ts) {
    var d = new Date(ts * 1000);
    return d.toLocaleDateString("es-ES", { weekday: "short", day: "numeric", month: "short" }) + " · " +
      d.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  }
  function mb(n) { return n > 1e9 ? (n / 1e9).toFixed(1).replace(".", ",") + " GB" : Math.max(0.1, n / 1e6).toFixed(1).replace(".", ",") + " MB"; }
  function ago(ts) {
    var s = Date.now() / 1000 - ts;
    return s < 90 ? "hace un momento" : s < 3600 ? "hace " + Math.round(s / 60) + " min" : s < 86400 ? "hace " + Math.round(s / 3600) + " h" : fmtDate(ts);
  }

  // ---------- datos ----------
  function load(cb) {
    fetch("/log/cams.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      S.list = j.events || []; S.admin = !!j.admin; S.box = j.box || {}; S.stream = j.stream || {}; S.streamOn = !!j.stream_on;
      if (cb) cb();
    }).catch(function () { if (cb) cb(); });
  }

  // ---------- vista ----------
  function show() {
    var root = $("cam-root"); if (!root) return;
    load(function () {
      renderTop();
      if (S.tab === "cfg") return;
      if (S.tab === "usb") renderUsb(); else renderEvents();
    });
    clearInterval(S.timer);
    S.timer = setInterval(function () {
      if (!$("v-camaras") || !$("v-camaras").classList.contains("on")) { clearInterval(S.timer); return; }
      if (S.tab === "cfg") return;
      var n = S.list.length, top = S.list[0] && S.list[0].id, live = JSON.stringify(S.stream);
      load(function () {
        renderTop();
        if (S.tab === "ev" && (S.list.length !== n || (S.list[0] && S.list[0].id) !== top)) renderList();
        if (S.tab === "usb" && S.usb && S.usb.job && S.usb.job.running) usbLoad(function () { renderTop(); });
      });
    }, 15000);
  }

  function renderTop() {
    var bar = $("cam-top"); bar.textContent = "";
    // el directo está desactivado: los Model S no pueden emitir en directo
    [["ev", "Eventos de la Box Car"]].concat(S.tab === "usb" ? [["usb", "Lectura USB"]] : []).forEach(function (t) {
      var b = h("button", "cam-tab" + (S.tab === t[0] ? " on" : ""), t[1], bar); b.type = "button";
      b.onclick = function () { S.tab = t[0]; $("cam-cfg").hidden = true; $("cam-body").hidden = false; show(); };
    });
    var st = h("span", "cam-box" + (S.box.online ? " on" : ""), undefined, bar);
    h("i", "", undefined, st);
    h("span", "", S.box.seen ? (S.box.online ? "Box Car conectada" : "Box Car sin conexión · " + ago(S.box.seen)) : "Box Car sin instalar", st);
    if (S.box.usb_total) h("em", "", " · USB " + mb(S.box.usb_free) + " libres", st);
    var cb = $("cam-cfgb"); cb.hidden = !S.admin;
    $("cam-fab").hidden = false;
    var ub = $("cam-usbb"); ub.hidden = !S.admin; ub.classList.toggle("on", S.tab === "usb");
    var sb = $("cam-savb"), U = S.usb || {}, job = U.job || {};
    var drv = (U.drives || []).filter(function (d) { return d.id === U.drive; })[0];
    sb.hidden = !(S.admin && S.tab === "usb" && ((drv && drv.usb && drv.teslacam) || job.running));
    sb.disabled = !!job.running;
    sb.textContent = job.running ? "Guardando " + (job.done || 0) + "/" + (job.total || "…") + "…" : "Guardar en la NAS";
  }

  // ---------- eventos ----------
  function renderEvents() {
    $("cam-body").innerHTML =
      '<div class="cam-wrap"><div class="cam-main"><div class="cam-chips" id="cam-chips"></div><div class="cam-grid" id="cam-grid"></div>' +
      '<div class="cam-ctl" id="cam-ctl" hidden><button type="button" class="cam-pp" id="cam-pp" aria-label="Reproducir">' + ICO.play + '</button>' +
      '<span class="cam-t" id="cam-t">0:00</span><input type="range" id="cam-seek" min="0" max="1000" value="0" aria-label="Posición">' +
      '<span class="cam-t" id="cam-d">0:00</span><select id="cam-rate" aria-label="Velocidad"><option value="0.5">0,5×</option>' +
      '<option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select>' +
      '<button type="button" id="cam-fs" title="Pantalla completa">' + ICO.full + '</button>' +
      '<a id="cam-dl" title="Descargar" download>' + ICO.dl + '</a>' +
      '<button type="button" id="cam-del" title="Borrar" hidden>' + ICO.trash + '</button></div>' +
      '<div class="cam-info" id="cam-info"></div></div><aside class="cam-list" id="cam-list"></aside></div>';
    renderList();
    if (!S.cur && S.list.length) open(S.list[0]); else if (S.cur) open(S.list.filter(function (e) { return e.id === S.cur.id; })[0] || S.list[0]);
    else renderPlayer();
    wireCtl();
  }

  function renderList() {
    var box = $("cam-list"); if (!box) return;
    box.textContent = "";
    h("h3", "cam-lh", "Eventos (" + S.list.length + ")", box);
    if (!S.list.length) {
      var em = h("div", "cam-empty", undefined, box);
      h("b", "", "Aún no hay grabaciones", em);
      h("span", "", "Cuando el coche guarde un evento del Centinela o pulses el botón de grabar de la dashcam, la Raspberry Pi Box Car SentryEye lo enviará y saldrá aquí." +
        (S.admin ? " Instálala desde Configuración → Raspberry Pi Box Car SentryEye." : ""), em);
      return;
    }
    var seen = 0;
    try { seen = +localStorage.getItem("ce_cam_open") || 0; } catch (e) {}
    S.list.forEach(function (ev) {
      var it = h("button", "cam-it" + (S.cur && S.cur.id === ev.id ? " on" : ""), undefined, box);
      it.type = "button";
      var th = h("span", "cam-th", undefined, it);
      if (ev.files.indexOf("thumb.jpg") >= 0) { var im = h("img", "", undefined, th); im.loading = "lazy"; im.alt = ""; im.src = "/log/cams/" + ev.id + "/thumb.jpg"; }
      else th.innerHTML = ICO.cam;
      var tx = h("span", "cam-tx", undefined, it);
      var top = h("span", "cam-tt", undefined, tx);
      h("em", "cam-k " + ev.kind, ev.kind === "sentry" ? "Centinela" : "Dashcam", top);
      if (ev.ts * 1000 > seen) h("i", "cam-new", undefined, top);
      h("b", "", fmtDate(ev.ts), tx);
      h("span", "", ev.reason_text + (ev.city ? " · " + ev.city : ""), tx);
      if (ev.status !== "listo") h("span", "cam-wait", "Recibiendo vídeos…", tx);
      it.onclick = function () { open(ev); };
    });
  }

  function open(ev) {
    if (!ev) return renderPlayer();
    S.cur = ev;
    try { localStorage.setItem("ce_cam_open", String(Math.max(+localStorage.getItem("ce_cam_open") || 0, ev.ts * 1000))); } catch (e) {}
    var has = function (n) { return ev.files.indexOf(n + ".mp4") >= 0; };
    S.sel = S.sel.filter(function (a) { return has(a); });
    if (!S.sel.length) S.sel = [has("mosaic") ? "mosaic" : (ev.angles.filter(has)[0] || "early")];
    document.querySelectorAll("#cam-list .cam-it").forEach(function (n, i) { n.classList.toggle("on", S.list[i] && S.list[i].id === ev.id); });
    renderPlayer();
  }

  function renderPlayer() {
    var chips = $("cam-chips"), grid = $("cam-grid"), ev = S.cur;
    if (!chips) return;
    chips.textContent = ""; grid.textContent = ""; vids = [];
    $("cam-ctl").hidden = !ev;
    if (!ev) { h("div", "cam-ph", "Elige un evento de la lista", grid); $("cam-info").textContent = ""; return; }
    var avail = ["mosaic"].concat(ANG).filter(function (a) { return ev.files.indexOf(a + ".mp4") >= 0; });
    if (!avail.length && ev.files.indexOf("early.mp4") >= 0) avail = ["early"];
    avail.forEach(function (a) {
      var c = h("button", "cam-chip" + (S.sel.indexOf(a) >= 0 ? " on" : ""), a === "early" ? "Aviso rápido" : LBL[a], chips);
      c.type = "button";
      c.onclick = function () {
        if (a === "mosaic" || a === "early") S.sel = [a];
        else {
          S.sel = S.sel.filter(function (x) { return x !== "mosaic" && x !== "early"; });
          var i = S.sel.indexOf(a);
          if (i >= 0) { if (S.sel.length > 1) S.sel.splice(i, 1); } else S.sel.push(a);
        }
        var t = vids[0] ? vids[0].currentTime : 0, play = vids[0] && !vids[0].paused;
        renderPlayer();
        vids.forEach(function (v) { v.addEventListener("loadedmetadata", function () { v.currentTime = t; if (play) v.play().catch(function () {}); }, { once: true }); });
      };
    });
    var n = S.sel.length;
    grid.className = "cam-grid n" + Math.min(n, 6);
    S.sel.forEach(function (a) {
      var cell = h("div", "cam-cell", undefined, grid);
      var v = h("video", "", undefined, cell);
      v.src = "/log/cams/" + ev.id + "/" + a + ".mp4";
      v.preload = "metadata"; v.playsInline = true; v.muted = true;
      v.setAttribute("playsinline", "");
      if (n > 1) h("span", "cam-lbl", LBL[a] || a, cell);
      v.onclick = function () { toggle(); };
      vids.push(v);
    });
    var m = vids[0];
    m.addEventListener("timeupdate", tick);
    m.addEventListener("loadedmetadata", tick);
    m.addEventListener("play", function () { $("cam-pp").innerHTML = ICO.pause; });
    m.addEventListener("pause", function () { $("cam-pp").innerHTML = ICO.play; });
    m.addEventListener("ended", function () { vids.forEach(function (v) { v.pause(); }); });
    var dl = $("cam-dl"); dl.href = "/log/cams/" + ev.id + "/" + S.sel[0] + ".mp4?dl=1";
    $("cam-del").hidden = !S.admin;
    $("cam-rate").value = "1";
    info(ev);
  }

  function info(ev) {
    var box = $("cam-info"); box.textContent = "";
    var g = h("div", "cam-ig with-map", undefined, box);
    var mp = h("div", "cam-mapc", undefined, g);
    function row(k, v) { var r = h("div", "", undefined, g); h("span", "", k, r); h("b", "", v, r); return r; }
    row("Fecha", fmtDate(ev.ts));
    row("Motivo", ev.reason_text || (ev.kind === "sentry" ? "Centinela" : "Dashcam"));
    row("Lugar", ev.city || "—");
    row("Tamaño", mb(ev.size || 0));
    camMap(mp, ev.t0 || ev.ts - 30, ev.t1 || ev.ts, ev, function () { return (ev.t0 || ev.ts - 30); });
  }

  // ---------- mapa del vídeo: recorrido del coche durante la grabación y su posición en cada segundo ----------
  function interp(pts, t) {
    if (!pts.length) return null;
    if (t <= pts[0][0]) return pts[0];
    for (var i = 1; i < pts.length; i++) {
      if (pts[i][0] >= t) {
        var a = pts[i - 1], b = pts[i], f = (t - a[0]) / Math.max(0.001, b[0] - a[0]);
        return [t, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, b[3]];
      }
    }
    return pts[pts.length - 1];
  }
  function bearing(a, b) {
    var y = Math.sin((b[2] - a[2]) * Math.PI / 180) * Math.cos(b[1] * Math.PI / 180);
    var x = Math.cos(a[1] * Math.PI / 180) * Math.sin(b[1] * Math.PI / 180) -
      Math.sin(a[1] * Math.PI / 180) * Math.cos(b[1] * Math.PI / 180) * Math.cos((b[2] - a[2]) * Math.PI / 180);
    return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
  }
  function camMap(holder, t0, t1, ev, base) {
    S.mapSync = null;
    var node = h("div", "cam-mapn", undefined, holder);
    var cap = h("div", "cam-mapcap", "Buscando la posición…", holder);
    var key = (ev && ev.id) || "";
    S.mapKey = key;
    fetch("/log/cams/track.json?from=" + Math.floor(t0) + "&to=" + Math.ceil(t1), { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.json(); }).then(function (j) {
        if (S.mapKey !== key || !window.TE || !TE.map) return;
        var pts = j.points || [];
        var tiles = (document.body.getAttribute("data-tiles") || "").replace("{lyrs}", "m");
        var opt = tiles ? { tileUrl: tiles, maxZ: 20 } : {};
        if (pts.length >= 2) {
          opt.route = pts.map(function (p) { return [p[1], p[2]]; });
          opt.markers = [{ lat: pts[0][1], lon: pts[0][2], r: 5, color: "#9aa0a6", title: "Inicio" }];
          var m = TE.map(node, opt);
          cap.textContent = "Recorrido durante el vídeo";
          var car = null;
          S.mapSync = function (sec) {
            var t = base() + sec, p = interp(pts, t);
            if (!p || !m) return;
            var q = interp(pts, t + 2) || p;
            var hd = (q[1] !== p[1] || q[2] !== p[2]) ? bearing(p, q) : (car ? car.heading : 0);
            car = { lat: p[1], lon: p[2], heading: hd };
            m.update({ markers: opt.markers.concat([car]) });
            cap.textContent = new Date(t * 1000).toLocaleTimeString("es-ES") + (p[3] !== null && p[3] !== undefined ? " · " + Math.round(p[3]) + " km/h" : "");
          };
          S.mapSync(0);
          return;
        }
        var spot = pts.length ? { lat: pts[0][1], lon: pts[0][2] } : j.parked ? { lat: j.parked.lat, lon: j.parked.lon } :
          (ev && ev.lat !== null && ev.lat !== undefined) ? { lat: ev.lat, lon: ev.lon } : null;
        if (!spot) { node.remove(); cap.textContent = "Sin posición del coche para esta grabación."; cap.className = "cam-mapcap empty"; return; }
        opt.markers = [{ lat: spot.lat, lon: spot.lon, r: 9, color: "#e31937", title: "Coche" }];
        opt.maxZoom = 17;
        TE.map(node, opt);
        cap.textContent = pts.length ? "Posición durante el vídeo" : "Coche aparcado aquí";
      }).catch(function () { cap.textContent = "No se pudo cargar el mapa."; });
  }

  function fmt(t) { t = Math.max(0, Math.floor(t || 0)); return Math.floor(t / 60) + ":" + ("0" + t % 60).slice(-2); }
  function tick() {
    var m = vids[0]; if (!m) return;
    var d = m.duration || 0;
    $("cam-t").textContent = fmt(m.currentTime); $("cam-d").textContent = fmt(d);
    if (S.mapSync) S.mapSync(m.currentTime);
    if (!tick.drag) $("cam-seek").value = d ? Math.round(m.currentTime / d * 1000) : 0;
    for (var i = 1; i < vids.length; i++) {         // todas las cámaras a la vez, sincronizadas con la primera
      var v = vids[i];
      if (Math.abs(v.currentTime - m.currentTime) > 0.35 && v.readyState > 0) v.currentTime = m.currentTime;
      if (m.paused !== v.paused) { if (m.paused) v.pause(); else v.play().catch(function () {}); }
    }
  }
  function toggle() {
    if (!vids.length) return;
    var play = vids[0].paused;
    vids.forEach(function (v) { if (play) v.play().catch(function () {}); else v.pause(); });
  }
  function wireCtl() {
    $("cam-pp").onclick = toggle;
    var sk = $("cam-seek");
    sk.oninput = function () {
      tick.drag = true;
      var m = vids[0]; if (!m || !m.duration) return;
      var t = sk.value / 1000 * m.duration;
      vids.forEach(function (v) { v.currentTime = t; });
    };
    sk.onchange = function () { tick.drag = false; };
    $("cam-rate").onchange = function () { var r = +this.value; vids.forEach(function (v) { v.playbackRate = r; }); };
    $("cam-fs").onclick = function () {
      var g = $("cam-grid");
      if (vids.length === 1 && vids[0].webkitEnterFullscreen && !g.requestFullscreen) return vids[0].webkitEnterFullscreen();
      (g.requestFullscreen || g.webkitRequestFullscreen || function () {}).call(g);
    };
    $("cam-del").onclick = function () {
      if (!S.cur || !confirm("¿Borrar esta grabación del servidor? (no se borra de Telegram ni de Dropbox)")) return;
      postJSON("/log/cams/" + S.cur.id + "/delete").then(function () {
        S.cur = null; note("Grabación borrada"); show();
      }).catch(function (e) { note(e.message, true); });
    };
    document.addEventListener("keydown", function (e) {
      if (!$("v-camaras") || !$("v-camaras").classList.contains("on") || (S.tab !== "ev" && S.tab !== "usb")) return;
      if (e.target && /INPUT|SELECT|TEXTAREA/.test(e.target.tagName)) return;
      if (e.key === " ") { e.preventDefault(); toggle(); }
    });
  }

  // ---------- Lectura USB: vídeos de la carpeta TeslaCam de un USB del Synology, sin descargarlos ----------
  function usbLoad(cb) {
    fetch("/log/cams/usb.json?drive=" + encodeURIComponent(S.drive || ""), { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { return r.json(); }).then(function (j) {
        var wasRunning = S.usb && S.usb.job && S.usb.job.running;
        S.usb = j; S.drive = j.drive || "";
        if (wasRunning && j.job && !j.job.running) {
          note(j.job.error ? "Error: " + j.job.error : "Guardado en la NAS: " + j.job.copied + " copiados, " + j.job.skipped +
            " ya estaban, " + j.job.renamed + " con nombre numerado.", !!j.job.error);
        }
        if (cb) cb();
      }).catch(function () { S.usb = { error: "No se pudo leer." }; if (cb) cb(); });
  }
  function openUsb() {
    S.tab = "usb"; S.ucur = null;
    $("cam-cfg").hidden = true; $("cam-body").hidden = false;
    $("cam-body").innerHTML = '<div class="t-empty">Buscando la carpeta TeslaCam en los USB…</div>';
    show();
  }
  function renderUsb() {
    usbLoad(function () {
      renderTop();
      var U = S.usb || {}, body = $("cam-body");
      if (U.error || !U.drives || !U.drives.length) {
        body.textContent = "";
        var em = h("div", "cam-empty big", undefined, body);
        h("b", "", U.error ? U.error : !U.available ? "El servidor no ve los discos USB" : "No hay ningún USB conectado", em);
        h("span", "", !U.available && !U.error ? "Añade en docker-compose.yml (servicio bridge → volumes) la línea «- /:/hostfs:ro» " +
          "y en environment «HOSTFS: /hostfs», y pulsa Construir en Container Manager." :
          "Conecta al Synology el USB del coche (con la carpeta TeslaCam) y pulsa «Detectar USB».", em);
        if (U.available) rescanBtn(em);
        return;
      }
      body.innerHTML =
        '<div class="cam-wrap"><div class="cam-main"><div class="cam-chips" id="cam-chips"></div><div class="cam-segs" id="cam-segs"></div>' +
        '<div class="cam-grid" id="cam-grid"></div>' +
        '<div class="cam-ctl" id="cam-ctl" hidden><button type="button" class="cam-pp" id="cam-pp" aria-label="Reproducir">' + ICO.play + '</button>' +
        '<span class="cam-t" id="cam-t">0:00</span><input type="range" id="cam-seek" min="0" max="1000" value="0" aria-label="Posición">' +
        '<span class="cam-t" id="cam-d">0:00</span><select id="cam-rate" aria-label="Velocidad"><option value="0.5">0,5×</option>' +
        '<option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select>' +
        '<button type="button" id="cam-fs" title="Pantalla completa">' + ICO.full + '</button>' +
        '<a id="cam-dl" title="Descargar" download>' + ICO.dl + '</a>' +
        '<button type="button" id="cam-del" hidden>' + ICO.trash + '</button></div>' +
        '<div class="cam-info" id="cam-info"></div></div><aside class="cam-list" id="cam-list"></aside></div>';
      usbList();
      var evs = U.events || [];
      usbOpen(S.ucur && evs.filter(function (e) { return e.id === S.ucur.id; })[0] || evs[0] || null);
      wireCtl();
    });
  }
  // el servidor solo ve los USB que estaban conectados al arrancar: «Detectar USB» lo reinicia (unos 20 s)
  function rescanBtn(p) {
    var b = h("button", "cfg-btn pri cam-rescan", "Detectar USB", p); b.type = "button";
    b.title = "Reinicia el servidor para que vea los USB conectados ahora (unos 20 segundos)";
    b.onclick = function () {
      b.disabled = true; b.textContent = "Reiniciando el servidor…";
      postJSON("/log/cams/usb/rescan").then(function (j) {
        note(j.msg);
        var tries = 0;
        setTimeout(function wait() {
          fetch("/health", { cache: "no-store" }).then(function (r) { if (!r.ok) throw 0; S.ucur = null; renderUsb(); })
            .catch(function () { if (++tries < 60) setTimeout(wait, 2000); else { b.disabled = false; b.textContent = "Detectar USB"; } });
        }, 4000);
      }).catch(function (e) { b.disabled = false; b.textContent = "Detectar USB"; note(e.message, true); });
    };
    return b;
  }
  function usbList() {
    var U = S.usb, box = $("cam-list"); box.textContent = "";
    var sel = h("select", "cam-drv", undefined, box); sel.setAttribute("aria-label", "Disco");
    U.drives.forEach(function (d) {
      var o = h("option", "", d.label + (d.path ? " (" + d.path + ")" : "") + (d.teslacam ? "" : " · sin TeslaCam"), sel); o.value = d.id;
    });
    sel.value = U.drive;
    sel.onchange = function () { S.drive = sel.value; S.ucur = null; renderUsb(); };
    var rs = rescanBtn(box); rs.textContent = "Detectar otro USB"; rs.className = "cfg-btn cam-rescan";
    var evs = U.events || [];
    h("h3", "cam-lh", "Vídeos del " + (U.drive === "nas" ? "USB guardados" : "USB") + " (" + evs.length + ")", box);
    if (!evs.length) {
      var em = h("div", "cam-empty", undefined, box);
      h("b", "", "Sin vídeos", em);
      h("span", "", "En este disco no hay carpeta TeslaCam con vídeos (SentryClips, SavedClips o RecentClips).", em);
      return;
    }
    evs.forEach(function (ev) {
      var it = h("button", "cam-it" + (S.ucur && S.ucur.id === ev.id ? " on" : ""), undefined, box); it.type = "button";
      var th = h("span", "cam-th", undefined, it);
      if (ev.thumb) { var im = h("img", "", undefined, th); im.loading = "lazy"; im.alt = ""; im.src = "/log/cams/usb/f?p=" + ev.thumb; }
      else th.innerHTML = ICO.cam;
      var tx = h("span", "cam-tx", undefined, it);
      var top = h("span", "cam-tt", undefined, tx);
      h("em", "cam-k " + (ev.kind === "sentry" ? "sentry" : "dashcam"), ev.kind_text, top);
      h("b", "", fmtDate(ev.ts), tx);
      h("span", "", ev.reason_text + (ev.city ? " · " + ev.city : ""), tx);
      it.dataset.id = ev.id;
      it.onclick = function () { usbOpen(ev); };
    });
  }
  function usbOpen(ev) {
    S.ucur = ev; S.useg = 0;
    document.querySelectorAll("#cam-list .cam-it").forEach(function (n) { n.classList.toggle("on", !!ev && n.dataset.id === ev.id); });
    if (ev) {
      var a0 = ev.angles.indexOf("front") >= 0 ? "front" : ev.angles[0];
      S.usel = (S.usel || []).filter(function (a) { return ev.angles.indexOf(a) >= 0; });
      if (!S.usel.length) S.usel = [a0];
    }
    usbPlayer(false);
  }
  function usbPlayer(autoplay, at) {
    var chips = $("cam-chips"), grid = $("cam-grid"), segs = $("cam-segs"), ev = S.ucur;
    if (!chips) return;
    chips.textContent = ""; grid.textContent = ""; segs.textContent = ""; vids = [];
    $("cam-ctl").hidden = !ev;
    if (!ev) { h("div", "cam-ph", "Elige un vídeo de la lista", grid); $("cam-info").textContent = ""; return; }
    var seg = ev.segments[S.useg] || ev.segments[0];
    // «Todas» y cada cámara (varias a la vez, sincronizadas)
    var all = h("button", "cam-chip" + (S.usel.length === ev.angles.length && ev.angles.length > 1 ? " on" : ""), "Todas", chips);
    all.type = "button";
    all.onclick = function () { S.usel = ev.angles.slice(); usbPlayer(vids[0] && !vids[0].paused, vids[0] ? vids[0].currentTime : 0); };
    ev.angles.forEach(function (a) {
      var c = h("button", "cam-chip" + (S.usel.indexOf(a) >= 0 ? " on" : ""), LBL[a], chips); c.type = "button";
      c.onclick = function () {
        var i = S.usel.indexOf(a);
        if (i >= 0) { if (S.usel.length > 1) S.usel.splice(i, 1); } else S.usel.push(a);
        usbPlayer(vids[0] && !vids[0].paused, vids[0] ? vids[0].currentTime : 0);
      };
    });
    if (ev.segments.length > 1) {
      ev.segments.forEach(function (sg, i) {
        var b = h("button", "cam-seg" + (i === S.useg ? " on" : ""), new Date(sg.t * 1000).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" }), segs);
        b.type = "button"; b.title = "Minuto " + (i + 1) + " de " + ev.segments.length;
        b.onclick = function () { S.useg = i; usbPlayer(true, 0); };
      });
    }
    var show = S.usel.filter(function (a) { return seg.files[a]; });
    if (!show.length) show = Object.keys(seg.files).slice(0, 1);
    grid.className = "cam-grid n" + Math.min(show.length, 6);
    show.forEach(function (a) {
      var cell = h("div", "cam-cell", undefined, grid);
      var v = h("video", "", undefined, cell);
      v.src = "/log/cams/usb/f?p=" + seg.files[a];
      v.preload = "metadata"; v.playsInline = true; v.muted = true; v.setAttribute("playsinline", "");
      if (show.length > 1) h("span", "cam-lbl", LBL[a] || a, cell);
      v.onclick = function () { toggle(); };
      vids.push(v);
    });
    var m = vids[0];
    m.addEventListener("timeupdate", tick);
    m.addEventListener("loadedmetadata", tick);
    m.addEventListener("play", function () { $("cam-pp").innerHTML = ICO.pause; });
    m.addEventListener("pause", function () { $("cam-pp").innerHTML = ICO.play; });
    m.addEventListener("ended", function () {     // sigue con el minuto siguiente
      if (S.useg < ev.segments.length - 1) { S.useg++; usbPlayer(true, 0); } else vids.forEach(function (v) { v.pause(); });
    });
    vids.forEach(function (v) {
      v.addEventListener("loadedmetadata", function () {
        if (at) v.currentTime = at;
        if (autoplay) v.play().catch(function () {});
      }, { once: true });
    });
    $("cam-dl").href = "/log/cams/usb/f?p=" + seg.files[show[0]] + "&dl=1";
    $("cam-del").style.display = "none";      // los vídeos del USB no se borran desde aquí
    $("cam-rate").value = "1";
    var box = $("cam-info");
    if (box.dataset.ev !== ev.id) {     // el mapa se hace una vez por evento (al cambiar de minuto solo se mueve el coche)
      box.textContent = ""; box.dataset.ev = ev.id;
      var g = h("div", "cam-ig with-map", undefined, box);
      var mp = h("div", "cam-mapc", undefined, g);
      var row = function (k, v) { var r = h("div", "", undefined, g); h("span", "", k, r); h("b", "", v, r); return r; };
      row("Fecha", fmtDate(ev.ts));
      row("Motivo", ev.reason_text || ev.kind_text);
      row("Lugar", ev.city || "—");
      row("Duración", ev.segments.length + (ev.segments.length === 1 ? " minuto" : " minutos"));
      row("Tamaño", mb(ev.size || 0));
      row("Origen", S.usb.drive === "nas" ? "Guardado en la NAS" : "USB (sin descargar)");
      var last = ev.segments[ev.segments.length - 1];
      camMap(mp, ev.segments[0].t, last.t + 60, ev, function () { return (S.ucur.segments[S.useg] || S.ucur.segments[0]).t; });
    } else if (S.mapSync) S.mapSync(at || 0);
  }
  function usbSave() {
    var U = S.usb || {};
    if (!confirm("¿Guardar en la NAS todos los vídeos de la carpeta TeslaCam de este USB? No se sobrescribe nada: " +
      "si ya hay un vídeo con el mismo nombre, el nuevo se guarda numerado (nombre_1, nombre_2…).")) return;
    postJSON("/log/cams/usb/import", { drive: U.drive }).then(function (j) {
      note(j.msg); S.usb.job = j.job; renderTop();
      var t = setInterval(function () {
        usbLoad(function () { renderTop(); if (!S.usb.job || !S.usb.job.running) { clearInterval(t); if (S.tab === "usb") usbList(); } });
      }, 2000);
    }).catch(function (e) { note(e.message, true); });
  }

  // ---------- directo (desactivado) ----------
  function renderLive() {
    var body = $("cam-body"); body.textContent = "";
    var angles = ANG.filter(function (a) { return S.stream[a]; });
    if (!S.streamOn || !angles.length) {
      var em = h("div", "cam-empty big", undefined, body);
      h("b", "", S.streamOn ? "Esperando el directo" : "El directo está desactivado", em);
      h("span", "", S.streamOn ? "Mientras el coche circula, la Box Car envía cada minuto el último trozo grabado de las cámaras elegidas." :
        "Actívalo en Configuración → Directo. Gasta datos móviles: cada minuto se envía el último trozo grabado.", em);
      return;
    }
    var grid = h("div", "cam-grid live n" + Math.min(angles.length, 6), undefined, body);
    angles.forEach(function (a) {
      var cell = h("div", "cam-cell", undefined, grid);
      var v = h("video", "", undefined, cell);
      v.src = "/log/cams/live/" + a + ".mp4?t=" + Math.round(S.stream[a]);
      v.muted = true; v.autoplay = true; v.loop = true; v.playsInline = true; v.setAttribute("playsinline", "");
      h("span", "cam-lbl", LBL[a] + " · " + ago(S.stream[a]), cell);
    });
  }

  // ---------- configuración (como TeslaBox) ----------
  function openCfg() {
    S.tab = "cfg";
    $("cam-body").hidden = true;
    $("cam-cfgb").hidden = true;
    $("cam-fab").hidden = true;
    var box = $("cam-cfg"); box.hidden = false; box.innerHTML = '<div class="t-empty">Cargando…</div>';
    document.querySelectorAll(".cam-tab").forEach(function (t) { t.classList.remove("on"); });
    fetch("/log/cams/config.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); }).then(function (c) {
      S.cfg = c; renderCfg();
    }).catch(function (e) { if (window.console) console.error("Configuración de cámaras:", e && (e.stack || e)); box.innerHTML = '<div class="t-empty">No se pudo cargar.</div>'; });
  }

  function renderCfg() {
    var c = S.cfg, box = $("cam-cfg");
    c.alerts = c.alert_routes || {};
    box.textContent = "";
    var hd = h("div", "cfg-hd", undefined, box);
    var bk = h("button", "cfg-back", undefined, hd); bk.type = "button"; bk.innerHTML = ICO.back + "<span>Volver</span>";
    bk.onclick = function () { S.tab = "ev"; box.hidden = true; $("cam-body").hidden = false; show(); };
    h("h3", "", "Configuración de cámaras", hd);
    var f = h("form", "cfg", undefined, box);
    f.onsubmit = function (e) { e.preventDefault(); save(); };

    function sec(title, sub) { var s = h("section", "cfg-sec", undefined, f); h("h4", "", title, s); if (sub) h("p", "cfg-sub", sub, s); return s; }
    function chk(p, path, label, help) {
      var l = h("label", "cfg-chk", undefined, p); var i = h("input", "", undefined, l); i.type = "checkbox";
      i.checked = !!get(path); i.dataset.p = path; h("span", "", label, l); if (help) h("em", "", help, l); return i;
    }
    function inp(p, path, label, type, help, attrs) {
      var l = h("label", "cfg-f", undefined, p); h("span", "", label, l);
      var i = h("input", "", undefined, l); i.type = type || "text"; i.value = get(path) === undefined ? "" : get(path); i.dataset.p = path;
      i.autocomplete = "off"; for (var k in (attrs || {})) i.setAttribute(k, attrs[k]);
      if (help) h("em", "", help, l); return i;
    }
    function sel(p, path, label, opts, help) {
      var l = h("label", "cfg-f", undefined, p); h("span", "", label, l);
      var s = h("select", "", undefined, l); s.dataset.p = path;
      opts.forEach(function (o) { var op = h("option", "", o[1], s); op.value = o[0]; });
      s.value = get(path); if (help) h("em", "", help, l); return s;
    }
    function angles(p, path, label) {
      var l = h("div", "cfg-f", undefined, p); h("span", "", label, l);
      var w = h("div", "cfg-angs", undefined, l); var cur = get(path) || [];
      ANG.forEach(function (a) {
        var lb = h("label", "cfg-ang", undefined, w); var i = h("input", "", undefined, lb); i.type = "checkbox"; i.value = a;
        i.checked = cur.indexOf(a) >= 0; i.dataset.list = path; h("span", "", LBL[a], lb);
      });
    }
    function btn(p, text, fn, pri) { var b = h("button", "cfg-btn" + (pri ? " pri" : ""), text, p); b.type = "button"; b.onclick = fn; return b; }
    var Q = [["alta", "Alta"], ["media", "Media"], ["baja", "Baja (menos datos)"]];

    var g = sec("General");
    inp(g, "general.car_name", "Nombre del coche", "text", "Sale en los avisos y en Telegram.");
    sel(g, "general.log_level", "Nivel de registro", [["info", "Normal"], ["debug", "Detallado (para buscar fallos)"]]);
    h("span", "cfg-lab", "Grabaciones por Telegram", g);
    inp(g, "general.temp_max", "Temperatura máxima de la Box Car (°C)", "number", "Por encima, aviso de temperatura.", { min: 50, max: 90 });
    inp(g, "general.offline_min", "Aviso de Box Car sin conexión (minutos)", "number", "Tiempo sin señales antes de avisar.", { min: 3, max: 240 });
    chk(g, "general.notify.early_warning", "Aviso rápido", "Mensaje con el lugar en cuanto el coche guarda el evento.");
    chk(g, "general.notify.early_video", "Vídeo de aviso rápido", "Un vídeo corto de la cámara que lo detectó, antes que el resto.");
    chk(g, "general.notify.full_video", "Vídeo completo", "El mosaico de todas las cámaras cuando está listo.");

    var d = sec("Dashcam", "Cuando pulsas el botón de grabar de la dashcam en el coche.");
    chk(d, "dashcam.enabled", "Crear clips de la dashcam");
    sel(d, "dashcam.quality", "Calidad", Q);
    inp(d, "dashcam.duration", "Duración (segundos)", "number", "Segundos antes de pulsar el botón (10 a 180).", { min: 10, max: 180 });

    var s = sec("Centinela", "Cuando el Centinela detecta algo cerca del coche.");
    chk(s, "sentry.enabled", "Crear clips del Centinela");
    chk(s, "sentry.cinematic", "Modo cinematográfico", "La cámara que detectó el movimiento en grande y el resto debajo.");
    sel(s, "sentry.quality", "Calidad", Q);
    inp(s, "sentry.duration", "Duración (segundos)", "number", "El clip acaba 10 s después del aviso.", { min: 10, max: 180 });
    angles(s, "sentry.ignore_angles", "Ignorar cámaras");


    var ds = sec("Destinos", "Dónde se envían las grabaciones (puedes usar 2 o los 3). La Box Car las sube una sola vez al servidor y él las reparte.");
    var t = h("div", "cfg-dest", undefined, ds); h("h5", "", "Telegram", t);
    chk(t, "telegram.enabled", "Enviar a Telegram");
    var tok = inp(t, "telegram.token", "Token del bot", "text", "Créalo con @BotFather en Telegram (/newbot).");
    var rec = inp(t, "telegram.recipients", "Destinatarios (chat id)", "text", "Separados por comas. Tu chat id te lo da @userinfobot. Antes, escribe /start a tu bot.");
    btn(t, "Probar Telegram", function () {
      postJSON("/log/cams/test/telegram", { token: tok.value, recipients: rec.value }).then(function (j) { note(j.msg); }).catch(function (e) { note(e.message, true); });
    });

    var n = h("div", "cfg-dest", undefined, ds); h("h5", "", "NAS (Synology)", n);
    chk(n, "nas.enabled", "Guardar en la NAS", "Si lo desactivas, solo se guardan 2 días (para verlos en la app).");
    var fl = h("div", "cfg-f", undefined, n); h("span", "", "Carpeta", fl);
    var fin = h("input", "", undefined, fl); fin.type = "hidden"; fin.dataset.p = "nas.folder"; fin.value = c.nas.folder || "";
    var cur = h("div", "cfg-fold", undefined, fl);
    var shown = h("code", "", c.nas.folder ? c.nas.folder : "Carpeta del servidor (" +
      (/^\/data\//.test(c.folder || "") ? "docker/centryeye-server" + c.folder : (c.folder || "")) + ")", cur);
    if (c.fallback) h("em", "cfg-warn", "⚠️ El disco no está conectado: ahora se guarda en la carpeta del servidor y se moverá allí cuando vuelva.", fl);
    var pick = h("button", "cfg-btn", "Elegir carpeta", cur); pick.type = "button";
    if (c.nas.folder) {
      var rs = h("button", "cfg-btn", "Usar la del servidor", cur); rs.type = "button";
      rs.onclick = function () { fin.value = ""; shown.textContent = "Carpeta del servidor (se aplica al guardar)"; };
    }
    // escribir la ruta a mano, tal cual sale en File Station → Propiedades (p. ej. un disco USB)
    var man = h("div", "cfg-row", undefined, fl);
    var mi = h("input", "cfg-code", undefined, man); mi.placeholder = "/volume1/Grabaciones Tesla"; mi.autocomplete = "off";
    mi.value = c.nas.folder || "";
    var useBtn = h("button", "cfg-btn", "Usar esta ruta", man); useBtn.type = "button";
    useBtn.onclick = function () {
      var v = mi.value.trim();
      if (v && !/^\/volume(USB)?\d+(\/|$)/.test(v)) { note("La ruta empieza por /volume1… o /volumeUSB1/usbshare… (como en File Station → Propiedades).", true); return; }
      fin.value = v; shown.textContent = (v || "Carpeta del servidor") + " (se aplica al guardar; si no existe, se crea)";
    };
    if (c.moving) h("em", "", "Moviendo las grabaciones a la carpeta nueva…", fl);
    h("em", "", "Escribe la ruta del Synology tal como sale en File Station → Propiedades, o elígela. Al guardar con otra carpeta, las grabaciones que ya hay se mueven allí.", fl);
    var br = h("div", "cfg-browse", undefined, fl); br.hidden = true;
    pick.onclick = function () { br.hidden = false; browse(fin.value ? fin.value.split("/").slice(0, -1).join("/") : ""); };
    function browse(path) {
      br.innerHTML = '<div class="t-empty">Cargando…</div>';
      fetch("/log/cams/folders.json?path=" + encodeURIComponent(path || ""), { credentials: "same-origin", cache: "no-store" })
        .then(function (r) { return r.json(); }).then(function (j) {
          br.textContent = "";
          if (j.error) {
            h("p", "cfg-warn", j.error, br);
            var bk = h("button", "cfg-btn", "Volver al principio", br); bk.type = "button"; bk.onclick = function () { browse(""); };
            return;
          }
          if (!j.available) {
            h("p", "cfg-warn", "El servidor todavía no ve las carpetas del Synology. Añade estas líneas en docker-compose.yml " +
              "(servicio bridge) y en Container Manager pulsa Construir:", br);
            h("pre", "cfg-cmd", "    environment:\n      NAS_ROOT: /nas\n    volumes:\n      - /volume1:/nas/volume1", br);
            return;
          }
          var bc = h("div", "cfg-crumb", undefined, br);
          var parts = j.path ? j.path.split("/").filter(Boolean) : [];
          var root = h("button", "", "Synology", bc); root.type = "button"; root.onclick = function () { browse(""); };
          parts.forEach(function (p, i) {
            h("span", "", "/", bc);
            var b = h("button", "", p, bc); b.type = "button"; b.onclick = function () { browse("/" + parts.slice(0, i + 1).join("/")); };
          });
          var list = h("div", "cfg-dirs", undefined, br);
          if (j.parent !== null && j.parent !== undefined) {
            var up = h("button", "cfg-dir up", "⬑ Subir", list); up.type = "button"; up.onclick = function () { browse(j.parent); };
          }
          j.dirs.forEach(function (d) {
            var b = h("button", "cfg-dir", (/^volume/.test(d) && !j.path ? "💽 " : "📁 ") + d, list); b.type = "button";
            b.onclick = function () { browse((j.path || "") + "/" + d); };
          });
          if (!j.dirs.length) h("p", "cfg-sub", "Sin subcarpetas.", list);
          var act = h("div", "cfg-row", undefined, br);
          var ok = j.path && j.path.split("/").filter(Boolean).length >= (/^\/volumeUSB/.test(j.path) ? 3 : 2);
          var use = h("button", "cfg-btn pri", ok ? "Usar " + j.path : "Entra en una carpeta", act); use.type = "button";
          use.disabled = !ok;
          use.onclick = function () { fin.value = j.path; mi.value = j.path; shown.textContent = j.path + " (se aplica al guardar)"; br.hidden = true; };
          if (j.path) {
            var nm = h("input", "cfg-code", undefined, act); nm.placeholder = "Nueva carpeta aquí"; nm.autocomplete = "off";
            var mk = h("button", "cfg-btn", "Crear", act); mk.type = "button";
            mk.onclick = function () {
              postJSON("/log/cams/mkdir", { path: j.path, name: nm.value }).then(function () { browse(j.path + "/" + nm.value.trim()); })
                .catch(function (e) { note(e.message, true); });
            };
          }
          var cl = h("button", "cfg-btn", "Cancelar", act); cl.type = "button"; cl.onclick = function () { br.hidden = true; };
        }).catch(function () { br.innerHTML = '<p class="cfg-sub">No se pudo leer.</p>'; });
    }
    inp(n, "nas.keep_days", "Días que se guardan", "number", "0 = siempre.", { min: 0 });
    inp(n, "nas.max_gb", "Espacio máximo (GB)", "number", "Al llegar, se borran las más antiguas. 0 = sin límite.", { min: 0 });

    var x = h("div", "cfg-dest", undefined, ds); h("h5", "", "Dropbox", x);
    chk(x, "dropbox.enabled", "Subir a Dropbox");
    var key = inp(x, "dropbox.app_key", "Clave de la app (App key)", "text", "Crea una app en dropbox.com/developers (acceso «App folder», permiso files.content.write).");
    var sec2 = inp(x, "dropbox.app_secret", "Secreto de la app (App secret)", "text");
    var con = h("p", "cfg-sub", c.dropbox.refresh_token_set ? "✓ Cuenta conectada." : "Cuenta sin conectar.", x);
    var row = h("div", "cfg-row", undefined, x);
    btn(row, "1. Abrir Dropbox para autorizar", function () {
      postJSON("/log/cams/dropbox/url", { app_key: key.value }).then(function (j) { window.open(j.url, "_blank", "noopener"); }).catch(function (e) { note(e.message, true); });
    });
    var code = h("input", "cfg-code", undefined, row); code.placeholder = "2. Pega aquí el código"; code.autocomplete = "off";
    btn(row, "3. Conectar", function () {
      postJSON("/log/cams/dropbox/connect", { app_key: key.value, app_secret: sec2.value, code: code.value }).then(function (j) {
        note(j.msg); con.textContent = "✓ Cuenta conectada."; code.value = "";
      }).catch(function (e) { note(e.message, true); });
    });
    inp(x, "dropbox.folder", "Carpeta en Dropbox", "text");
    btn(x, "Probar Dropbox", function () { postJSON("/log/cams/test/dropbox").then(function (j) { note(j.msg); }).catch(function (e) { note(e.message, true); }); });

    // ----- WhatsApp (Meta) -----
    var W = c.whatsapp || {};
    var wa = h("div", "cfg-dest", undefined, ds); h("h5", "", "WhatsApp (Meta)", wa);
    chk(wa, "whatsapp.enabled", "Enviar por WhatsApp", "Bot oficial con la API de WhatsApp Cloud de Meta.");
    inp(wa, "whatsapp.token", "Token de acceso permanente", "text", "Meta Business → Usuarios del sistema → Generar token (permisos whatsapp_business_messaging y whatsapp_business_management).");
    inp(wa, "whatsapp.phone_id", "Identificador del número (Phone number ID)", "text", "developers.facebook.com → tu app → WhatsApp → Configuración de la API.");
    inp(wa, "whatsapp.waba_id", "Identificador de la cuenta (WABA ID)", "text");
    inp(wa, "whatsapp.app_secret", "Clave secreta de la app (App secret)", "text", "Configuración de la app → Básica. Sirve para comprobar que los mensajes vienen de Meta.");
    inp(wa, "whatsapp.recipients", "Números autorizados", "text", "Con prefijo de país y sin +, separados por comas (ej. 34600111222). Solo estos reciben avisos y pueden hacer consultas.");
    inp(wa, "whatsapp.template", "Plantilla para avisos fuera de 24 h", "text", "Nombre de la plantilla aprobada (categoría Utilidad) con un parámetro {{1}}. Ej. centryeye_alerta.");
    inp(wa, "whatsapp.template_lang", "Idioma de la plantilla", "text", "es, es_ES…");
    chk(wa, "whatsapp.videos", "Enviar los vídeos", "Hasta 16 MB (límite de WhatsApp); si pasa, aviso con enlace a la app.");
    chk(wa, "whatsapp.commands", "Consultas desde WhatsApp", "Escribe «ayuda» al bot: estado, ubicación, vídeo, caja… (no envía órdenes al coche).");
    var wh = h("div", "cfg-f", undefined, wa); h("span", "", "Webhook (pégalo en Meta → WhatsApp → Configuración)", wh);
    h("pre", "cfg-cmd", "URL de devolución de llamada:\n" + (W.webhook || "") + "\n\nToken de verificación:\n" + (W.verify_token || ""), wh);
    h("p", "cfg-sub", "Meta no acepta puertos en esta URL: para recibir tus mensajes al bot (consultas y el permiso de llamadas) redirige en el " +
      "router el puerto 443 al 6333 del servidor. Los avisos, vídeos y llamadas que envía SentryEye funcionan sin eso.", wh);
    h("em", "", "Suscríbete a los campos «messages» y «calls».", wh);
    if (W.numbers && W.numbers.length) {
      var nl = h("div", "cfg-f", undefined, wa); h("span", "", "Estado por número", nl);
      W.numbers.forEach(function (x) {
        h("em", "", x.number + " · ventana 24 h " + (x.window ? "abierta ✓" : "cerrada (se usa la plantilla)") + " · llamadas: " +
          ({ granted: "permitidas ✓", denied: "rechazadas", no_permission: "sin permiso", "sin pedir": "sin pedir" }[x.call_permission] || x.call_permission), nl);
      });
    }
    btn(wa, "Probar WhatsApp", function () {
      postJSON("/log/cams/wa/test", { whatsapp: collect().whatsapp }).then(function (j) { note(j.msg); }).catch(function (e) { note(e.message, true); });
    });

    // ----- Llamadas -----
    var ll = sec("Llamadas automáticas (WhatsApp)", "El bot te llama por WhatsApp cuando hay una alerta marcada en «Llamada»; al contestar cuelga y te manda el aviso por escrito. Función de Meta en despliegue: tu número de empresa debe tener las llamadas activadas.");
    var CW = W.calls || {};
    chk(ll, "whatsapp.calls.enabled", "Llamarme en las alertas");
    sel(ll, "whatsapp.calls.frequency", "Frecuencia", (W.frequencies || [["all", "Todas"]]));
    inp(ll, "whatsapp.calls.ring", "Segundos sonando", "number", "Después cuelga solo (10 a 60).", { min: 10, max: 60 });
    inp(ll, "whatsapp.calls.max_day", "Máximo de llamadas al día", "number", "Meta permite 100 llamadas conectadas al día por número.", { min: 1, max: 100 });
    inp(ll, "whatsapp.calls.perm_template", "Plantilla de permiso (opcional)", "text", "Para pedir permiso fuera de la ventana de 24 h. Si no, escribe «hola» al bot y luego «llamadas».");
    h("em", "cfg-sub", "Llamadas hoy: " + (W.calls_today || 0) + ". Meta pide tu permiso antes (1 vez al día, 2 por semana). Con 3 llamadas seguidas sin contestar se pausan hasta que escribas al bot (Meta retira el permiso a las 4).", ll);
    (W.numbers || []).forEach(function (x) {
      var r = h("div", "cfg-row", undefined, ll);
      h("span", "cfg-lab", x.number, r);
      btn(r, "Pedir permiso", function () { postJSON("/log/cams/wa/permission", { number: x.number }).then(function (j) { note(j.msg); }).catch(function (e) { note(e.message, true); }); });
      btn(r, "Llamada de prueba", function () { postJSON("/log/cams/wa/call", { number: x.number }).then(function (j) { note(j.msg); }).catch(function (e) { note(e.message, true); }); });
    });

    // ----- Alertas de cámaras: canal por tipo -----
    var al = sec("Alertas", "Por dónde llega cada aviso de las cámaras. Las del coche están en Ajustes → Alertas (es la misma configuración).");
    var tw = h("div", "atw", undefined, al), tb = h("table", "alerts-tbl", undefined, tw);
    var trh = h("tr", "", undefined, h("thead", "", undefined, tb)); h("th", "", "Aviso", trh);
    (c.alert_channels || []).forEach(function (ch) { h("th", "ac", ch.label, trh); });
    var tbody = h("tbody", "", undefined, tb);
    (c.alert_types || []).filter(function (t) { return t.group === "Cámaras"; }).forEach(function (t) {
      var tr = h("tr", "", undefined, tbody); h("td", "", t.label, tr);
      (c.alert_channels || []).forEach(function (ch) {
        var td = h("td", "ac", undefined, tr), i = h("input", "", undefined, td); i.type = "checkbox";
        i.checked = !!((c.alerts[t.key] || {})[ch.key]); i.dataset.p = "alerts." + t.key + "." + ch.key;
        i.setAttribute("aria-label", t.label + " por " + ch.label);
      });
    });
    var al2 = h("p", "cfg-sub", undefined, al); al2.innerHTML = 'Todas las alertas del coche: <a href="/log/settings">Ajustes → Alertas</a>.';

    var bx = sec("Raspberry Pi Box Car SentryEye", "La Raspberry Pi 4 que va en el USB del coche, con un módem 4G/5G (dongle).");
    var b = c.box || {};
    var ig = h("div", "cam-ig", undefined, bx);
    function r(k, v) { var d = h("div", "", undefined, ig); h("span", "", k, d); h("b", "", v, d); }
    r("Estado", b.seen ? (b.online ? "Conectada · " + ago(b.seen) : "Sin conexión · " + ago(b.seen)) : "Aún no se ha conectado");
    if (b.version) r("Versión", b.version + (b.latest && b.latest !== b.version ? " (se actualizará a " + b.latest + ")" : ""));
    if (b.usb_total) r("Memoria USB del coche", mb(b.usb_free) + " libres de " + mb(b.usb_total));
    if (b.disk_total) r("Tarjeta de la Box Car", mb(b.disk_free) + " libres");
    if (b.temp) r("Temperatura", Math.round(b.temp) + " °C");
    if (b.net) r("Red", b.net + (b.ip ? " · " + b.ip : ""));
    if (b.car_connected !== undefined) r("Coche", b.car_connected ? "La está usando como memoria USB" : "No la está usando (¿coche dormido o cable?)");
    if (b.queue) r("Pendientes de enviar", String(b.queue));
    var tk = inp(bx, "_token", "Token de la Box Car", "text", "La Box Car lo usa para enviar las grabaciones. No lo compartas.", { readonly: "readonly" });
    tk.value = c.token || "";
    btn(bx, "Generar otro token", function () {
      if (!confirm("La Box Car dejará de poder enviar hasta que le pongas el token nuevo. ¿Seguir?")) return;
      postJSON("/log/cams/token").then(function (j) { note(j.msg); S.cfg.token = j.token; renderCfg(); }).catch(function (e) { note(e.message, true); });
    });
    h("span", "cfg-lab", "Instalación (en la Raspberry Pi, por SSH)", bx);
    var srv = c.server || location.origin;
    // -k solo para esta descarga: si el servidor aún usa su certificado autofirmado; la Box Car lo fija después (primer uso)
    var cmd = 'curl -sfLk "' + srv + '/api/v1/box/package" -H "Authorization: Bearer ' + (c.token || "") + '" -o box.zip && ' +
      'mkdir -p sentryeye-box && cd sentryeye-box && unzip -o ../box.zip && sudo bash setup.sh --server ' + srv + ' --token ' + (c.token || "");
    var pre = h("pre", "cfg-cmd", cmd, bx);
    btn(bx, "Copiar el comando", function () {
      (navigator.clipboard ? navigator.clipboard.writeText(cmd) : Promise.reject()).then(function () { note("Comando copiado"); })
        .catch(function () { var rg = document.createRange(); rg.selectNodeContents(pre); var s2 = getSelection(); s2.removeAllRanges(); s2.addRange(rg); });
    });
    h("p", "cfg-sub", "Requisitos: Raspberry Pi 4 con Raspberry Pi OS Lite (64 bits), tarjeta de 128 GB o más, módem 4G/5G USB (tipo HiLink) " +
      "y cable USB-C a USB-A conectado al USB de la guantera. La Box Car se actualiza sola cuando actualizas el servidor. " +
      "Si el módem no es HiLink, añade al comando --apn y el APN de tu operador. También puedes instalarla sin servidor ni token " +
      "y configurarla después desde su propia wifi (SentryEye-XXXX → http://192.168.50.1) o con «sudo sentryeye».", bx);

    var sv = h("div", "cfg-save", undefined, f);
    var sb = h("button", "cfg-btn pri", "Guardar", sv); sb.type = "submit";

    function get(path) { return path.split(".").reduce(function (o, k) { return o === undefined || o === null ? undefined : o[k]; }, c); }
  }

  function collect() {
    var out = {};
    function put(path, v) { var ks = path.split("."), o = out; for (var i = 0; i < ks.length - 1; i++) o = o[ks[i]] = o[ks[i]] || {}; o[ks[ks.length - 1]] = v; }
    document.querySelectorAll("#cam-cfg [data-p]").forEach(function (i) {
      if (i.dataset.p.charAt(0) === "_") return;
      put(i.dataset.p, i.type === "checkbox" ? i.checked : i.value);
    });
    var lists = {};
    document.querySelectorAll("#cam-cfg [data-list]").forEach(function (i) { lists[i.dataset.list] = lists[i.dataset.list] || []; if (i.checked) lists[i.dataset.list].push(i.value); });
    for (var k in lists) put(k, lists[k]);
    return out;
  }
  function save() {
    var out = collect();
    postJSON("/log/cams/config", out).then(function (j) { note(j.msg); openCfg(); }).catch(function (e) { note(e.message, true); });
  }

  function init() {
    var cb = $("cam-cfgb");
    if (cb) { cb.innerHTML = ICO.gear + "<span>Configuración</span>"; cb.onclick = openCfg; }
    var ub = $("cam-usbb");
    if (ub) { ub.innerHTML = ICO.usb + "<span>Lectura USB</span>"; ub.onclick = openUsb; }
    var sb = $("cam-savb");
    if (sb) sb.onclick = usbSave;
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  window.CE_cams = { show: show };
})();
