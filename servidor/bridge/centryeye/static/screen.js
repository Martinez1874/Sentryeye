/* SentryEye · LIVE — estado en directo (solo lectura), con el aspecto de la app de Tesla */
(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function h(tag, cls, text, p) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; if (p) p.appendChild(e); return e; }
  function has(v) { return v !== null && v !== undefined && !(typeof v === "number" && isNaN(v)); }
  function num(v, d) {
    if (!has(v)) return "—";
    return Number(v).toLocaleString("es-ES", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 });
  }
  // escala de textos e iconos según el tamaño de la pantalla (móvil, tableta, portátil, monitor grande)
  function fit() {
    var W = window.innerWidth, H = window.innerHeight, k;
    if (W <= 900) k = Math.max(1, Math.min(1.25, W / 380));
    else k = Math.max(1, Math.min(1.9, Math.min(W / 1440, H / 880) * 1.02));
    document.documentElement.style.setProperty("--s", k.toFixed(3));
  }
  fit();
  window.addEventListener("resize", fit);
  function txt(id, v) { var n = $(id); if (n && n.textContent !== v) n.textContent = v; }

  // ---------- iconos (rellenos, estilo pantalla del coche; dibujo propio) ----------
  var S = 'fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"';
  var F = 'fill="currentColor"';
  var BG = 'style="fill:var(--t-bg)"';
  var CARFRONT = '<path ' + F + ' d="M6.2 11.3l1.3-3.6C7.9 6.7 8.8 6 9.9 6h4.2c1.1 0 2 .7 2.4 1.7l1.3 3.6c1.1.4 1.8 1.4 1.8 2.6v4.6c0 .6-.5 1-1 1h-1.5c-.6 0-1-.4-1-1v-1H6.9v1c0 .6-.4 1-1 1H4.4c-.6 0-1-.4-1-1v-4.6c0-1.2.7-2.2 1.8-2.6z"/>' +
    '<path ' + BG + ' d="M8 11l1-2.8c.2-.4.5-.7 1-.7h4c.5 0 .8.3 1 .7l1 2.8z"/><circle ' + BG + ' cx="6.8" cy="14" r="1.1"/><circle ' + BG + ' cx="17.2" cy="14" r="1.1"/>';
  function rot(a, inner) { return '<g transform="rotate(' + a + ' 12 12)">' + inner + "</g>"; }
  var BLADE = '<path ' + F + ' d="M12.6 11.2c-.3-3.2.7-6.7 3.4-7.2 2.2-.4 3.4 1.6 2.3 3.6-1.1 2-3.4 3.2-5.7 3.6z"/>';
  var IC = {
    lock: '<path ' + F + ' d="M6.5 10.5h11c.8 0 1.5.7 1.5 1.5v7.5c0 .8-.7 1.5-1.5 1.5h-11c-.8 0-1.5-.7-1.5-1.5V12c0-.8.7-1.5 1.5-1.5z"/><path ' + S + ' stroke-width="2.1" d="M8.3 10.5V8a3.7 3.7 0 0 1 7.4 0v2.5"/>',
    unlock: '<path ' + F + ' d="M6.5 10.5h11c.8 0 1.5.7 1.5 1.5v7.5c0 .8-.7 1.5-1.5 1.5h-11c-.8 0-1.5-.7-1.5-1.5V12c0-.8.7-1.5 1.5-1.5z"/><path ' + S + ' stroke-width="2.1" d="M8.3 10.5V8a3.7 3.7 0 0 1 7.1-1.5"/>',
    bolt: '<path ' + F + ' d="M13.6 2 5.2 13.4h6.1L10.4 22l8.4-11.4h-6.1z"/>',
    lights: '<path ' + F + ' d="M13.4 5.5c4.3 0 7.4 2.9 7.4 6.5s-3.1 6.5-7.4 6.5c-.9 0-1.4-.4-1.6-1.2-.4-1.6-.6-3.4-.6-5.3s.2-3.7.6-5.3c.2-.8.7-1.2 1.6-1.2z"/><path ' + S + ' stroke-width="1.8" d="M3.4 7.6h5.4M3.4 10.5h5.4M3.4 13.5h5.4M3.4 16.4h5.4"/>',
    horn: '<path ' + F + ' d="M2.8 6.3c0-.6.6-1 1.2-.7l9.3 4.6v3.6L4 18.4c-.6.3-1.2-.1-1.2-.7z"/><path ' + S + ' stroke-width="2" d="M13.3 12h3.4"/><circle ' + S + ' stroke-width="2" cx="18.9" cy="12" r="2.4"/>',
    fob: '<rect ' + F + ' x="8.4" y="9" width="7.2" height="13" rx="3.6"/><circle ' + BG + ' cx="12" cy="13.2" r="1.1"/><path ' + S + ' stroke-width="1.7" d="M9.6 6.3a3.8 3.8 0 0 1 4.8 0M7.7 3.9a6.9 6.9 0 0 1 8.6 0"/>',
    window: '<path ' + S + ' stroke-width="2" d="M4.5 18.5v-7.4c0-.5.2-1 .6-1.4l3.8-3.6c.4-.4.9-.6 1.4-.6h7.7c.8 0 1.5.7 1.5 1.5v11.5z"/><path ' + S + ' stroke-width="2" d="M4.5 13.2h15"/>',
    fart: '<path ' + S + ' stroke-width="1.9" d="M8.2 12.5a4.2 4.2 0 1 1 4.6-6.2 3.4 3.4 0 0 1 4.9 4.1 3.3 3.3 0 0 1-1.6 6.3H11.6"/><path ' + S + ' stroke-width="1.9" d="M9.5 16.7c-1.6 0-2.8-1.1-2.8-2.5M5.8 9.2H3.2M5 13.4H2.8M6.6 17.3l-2 1.6"/>',
    carside: '<path ' + F + ' d="M2.5 15.8v-2.3c0-.9.6-1.6 1.4-1.8l3-.7 2.6-2.9c.5-.5 1.1-.8 1.8-.8h3.6c.8 0 1.5.4 1.9 1l1.9 2.6 1.8.5c1 .3 1.6 1.2 1.6 2.2v2.2c0 .5-.4.9-.9.9h-1.4a2.4 2.4 0 0 0-4.6 0H9.4a2.4 2.4 0 0 0-4.6 0H3.4c-.5 0-.9-.4-.9-.9z"/><circle ' + F + ' cx="7.1" cy="16.4" r="1.6"/><circle ' + F + ' cx="16.9" cy="16.4" r="1.6"/><path ' + BG + ' d="M9 11.2l1.6-1.9c.3-.3.7-.5 1.1-.5h1.2v2.4zM14.1 8.8h.5c.5 0 1 .3 1.3.7l1.1 1.7h-2.9z"/>',
    fan: rot(0, BLADE) + rot(90, BLADE) + rot(180, BLADE) + rot(270, BLADE) + '<circle ' + F + ' cx="12" cy="12" r="1.6"/>',
    bio: '<g ' + S + ' stroke-width="1.7"><circle cx="12" cy="8.3" r="3.6"/><circle cx="8.8" cy="13.9" r="3.6"/><circle cx="15.2" cy="13.9" r="3.6"/><circle cx="12" cy="12" r="1.5"/>' +
      '<path d="M7 5.4a8 8 0 0 0-2.2 4.2M17 5.4a8 8 0 0 1 2.2 4.2M9 19.7a8 8 0 0 0 6 0"/></g>',
    defrostcar: '<g transform="translate(0 3)">' + CARFRONT + '</g><path ' + S + ' stroke-width="1.5" d="M9.3 6.8c-.8-.8.8-1.6 0-2.4s.8-1.6 0-2.4M12 6.8c-.8-.8.8-1.6 0-2.4s.8-1.6 0-2.4M14.7 6.8c-.8-.8.8-1.6 0-2.4s.8-1.6 0-2.4"/>',
    carfront: CARFRONT,
    sentry: '<circle ' + S + ' stroke-width="2" cx="12" cy="12" r="8.6"/><circle ' + F + ' cx="12" cy="12" r="5.6"/>',
    sunroof: '<path ' + S + ' stroke-width="1.9" d="M4 10.5h16v7.5c0 .8-.7 1.5-1.5 1.5h-13c-.8 0-1.5-.7-1.5-1.5z"/><path ' + S + ' stroke-width="1.9" d="M9.5 7.6c1.6-1.4 3.4-1.4 5 0M12 6.1V4.4"/>',
    garage: '<path ' + F + ' d="M12 3.3 2.8 8.8v12h3.7v-8.6h11v8.6h3.7v-12z"/><path ' + S + ' stroke-width="1.5" d="M8.6 15h6.8M8.6 17.6h6.8M8.6 20.2h6.8"/>',
    power: '<path ' + S + ' stroke-width="2" d="M12 3.5v8"/><path ' + S + ' stroke-width="2" d="M6.6 6.8a7.6 7.6 0 1 0 10.8 0"/>',
    shield: '<path ' + F + ' d="M12 2.4 4.6 5.3v5.6c0 4.8 3.2 9.1 7.4 10.6 4.2-1.5 7.4-5.8 7.4-10.6V5.3z"/><path stroke-width="2.1" fill="none" stroke-linecap="round" stroke-linejoin="round" style="stroke:var(--t-bg)" d="M8.6 12.1l2.4 2.4 4.4-4.6"/>',
    navarrow: '<path ' + F + ' d="M12 2.6 19.6 21 12 17.1 4.4 21z"/>',
    stats: '<rect ' + F + ' x="4" y="4" width="16" height="16" rx="2.6"/><path stroke-width="2" fill="none" stroke-linecap="round" style="stroke:var(--t-bg)" d="M8.5 16.2v-4M12 16.2V7.8M15.5 16.2v-6"/>',
    battery: '<rect ' + S + ' stroke-width="1.8" x="2.5" y="7" width="17" height="10" rx="2.5"/><path ' + S + ' stroke-width="2" d="M21.5 10.3v3.4"/><rect ' + F + ' x="4.6" y="9.1" width="9" height="5.8" rx="1"/>',
    gear: '<path ' + F + ' fill-rule="evenodd" d="M10.3 2.5h3.4l.5 2.6 1.8.8 2.2-1.5 2.4 2.4-1.5 2.2.8 1.8 2.6.5v3.4l-2.6.5-.8 1.8 1.5 2.2-2.4 2.4-2.2-1.5-1.8.8-.5 2.6h-3.4l-.5-2.6-1.8-.8-2.2 1.5-2.4-2.4 1.5-2.2-.8-1.8-2.6-.5v-3.4l2.6-.5.8-1.8-1.5-2.2 2.4-2.4 2.2 1.5 1.8-.8zM12 8.6a3.4 3.4 0 1 0 0 6.8 3.4 3.4 0 0 0 0-6.8z"/>',
    server: '<rect ' + F + ' x="3.5" y="4" width="17" height="7" rx="1.6"/><rect ' + F + ' x="3.5" y="13" width="17" height="7" rx="1.6"/><circle ' + BG + ' cx="7" cy="7.5" r="1"/><circle ' + BG + ' cx="7" cy="16.5" r="1"/>',
    tent: '<path ' + F + ' d="M11.1 3.6c.4-.7 1.4-.7 1.8 0L21.6 20H14.3L12 15.6 9.7 20H2.4z"/>',
    paw: '<g ' + F + '><ellipse cx="7" cy="9.6" rx="1.9" ry="2.4"/><ellipse cx="10.6" cy="6.4" rx="1.9" ry="2.5"/><ellipse cx="14.6" cy="6.4" rx="1.9" ry="2.5"/><ellipse cx="18" cy="9.8" rx="1.9" ry="2.4"/>' +
      '<path d="M12.6 11.2c2.4 0 5 3.4 5 5.8 0 1.6-1.2 2.6-2.7 2.6-1 0-1.6-.6-2.3-.6s-1.4.6-2.4.6c-1.5 0-2.7-1-2.7-2.6 0-2.4 2.7-5.8 5.1-5.8z"/></g>',
    wheel: '<circle ' + S + ' stroke-width="2" cx="12" cy="12" r="8.6"/><path ' + F + ' d="M3.6 11.2c2.6-.8 5.4-1.2 8.4-1.2s5.8.4 8.4 1.2l-.1 1.6c-1.7-.2-3.2.3-4.4 1.4L13.6 16v4.5h-3.2V16l-2.3-1.8c-1.2-1.1-2.7-1.6-4.4-1.4z"/>',
    keep: '<path ' + F + ' d="M14 14.6V5.5a2 2 0 0 0-4 0v9.1a4 4 0 1 0 4 0z"/>',
    trash: '<path ' + S + ' stroke-width="1.8" d="M4 6.5h16M9.5 6.5V4.8c0-.6.5-1 1-1h3c.6 0 1 .4 1 1v1.7M6.2 6.5l.9 12.6c.1 1 .9 1.8 1.9 1.8h6c1 0 1.8-.8 1.9-1.8l.9-12.6M10 10.5v6.5M14 10.5v6.5"/>',
    chevd: '<path ' + S + ' stroke-width="2" d="M5.5 9 12 15.5 18.5 9"/>',
    chevl: '<path ' + S + ' stroke-width="2" d="M15 4.5 7.5 12l7.5 7.5"/>',
    chevr: '<path ' + S + ' stroke-width="2" d="M9 4.5 16.5 12 9 19.5"/>',
    close: '<path ' + S + ' stroke-width="2" d="M5.5 5.5l13 13M18.5 5.5l-13 13"/>',
    simple: '<rect ' + S + ' stroke-width="1.9" x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path ' + S + ' stroke-width="1.9" d="M7.5 9h9M7.5 12.5h5.5M7.5 16h7"/>',
    palette: '<path ' + F + ' fill-rule="evenodd" d="M12 3a9 9 0 0 0 0 18c1.3 0 2-.8 2-1.8 0-.6-.3-1-.6-1.4-.3-.4-.5-.8-.5-1.3 0-1 .8-1.7 1.8-1.7h2.1c2.4 0 4.2-1.8 4.2-4.1C21 6.4 17 3 12 3zM7 12.6a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm3-4a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm4.5 0a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zm3 3.4a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3z"/>',
    globe: '<circle ' + F + ' cx="12" cy="12" r="9"/><path stroke-width="1.6" fill="none" style="stroke:var(--t-bg)" d="M3 12h18M12 3c2.6 2.6 3.8 5.6 3.8 9s-1.2 6.4-3.8 9c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"/>',
    bell: '<path ' + F + ' d="M12 3a6 6 0 0 0-6 6v4l-1.7 3.2c-.3.5.1 1.1.7 1.1h14c.6 0 1-.6.7-1.1L18 13V9a6 6 0 0 0-6-6z"/><path ' + S + ' stroke-width="1.8" d="M9.8 19.6a2.4 2.4 0 0 0 4.4 0"/>',
    ban: '<circle ' + S + ' stroke-width="2.4" cx="12" cy="12" r="8"/><path ' + S + ' stroke-width="2.4" d="M6.5 6.5l11 11"/>',
    camera: '<path fill="currentColor" fill-rule="evenodd" d="M8.6 5.5 9.8 3.8h4.4l1.2 1.7H19a2.5 2.5 0 0 1 2.5 2.5v9a2.5 2.5 0 0 1-2.5 2.5H5A2.5 2.5 0 0 1 2.5 17V8A2.5 2.5 0 0 1 5 5.5zM12 8.3a4.2 4.2 0 1 0 0 8.4 4.2 4.2 0 0 0 0-8.4z"/><circle fill="currentColor" cx="12" cy="12.5" r="2.3"/><circle fill="currentColor" cx="18.2" cy="8.4" r="0.9"/>',
    plug: '<path ' + F + ' d="M8.5 3h1.6v4h3.8V3h1.6v4H17v4.2a5 5 0 0 1-4.2 4.9V21h-1.6v-4.9A5 5 0 0 1 7 11.2V7h1.5z"/>',
  };
  // Iconos recortados de las capturas de la app de Tesla (blanco con transparencia) y coloreados con el color del texto
  var PNG = { lights: 1, horn: 1, fob: 1, window: 1, bio: 1, fan: 1, defrostcar: 1, fart: 1, wheel: 1, sunroof: 1,
    carside: 1, navarrow: 1, bolt: 1, shield: 1, clock: 1, person: 1 };
  var MID = 0;
  function mlayer(file, cls) {
    var id = "tem" + (++MID);
    return '<mask id="' + id + '" maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24"><image href="/static/ic-' + file +
      '.png?v=1" width="24" height="24"/></mask><rect width="24" height="24" fill="currentColor"' + (cls ? ' class="' + cls + '"' : "") +
      ' mask="url(#' + id + ')"/>';
  }
  function icon(n) {
    var inner = n === "sentry" ? mlayer("sentry_ring") + mlayer("sentry_dot", "dot") : PNG[n] ? mlayer(n) : (IC[n] || "");
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + inner + "</svg>";
  }
  var ARROW = '<svg viewBox="0 0 40 40" aria-hidden="true"><path d="M20 3 34 35 20 27.5z" fill="#b8141a"/><path d="M20 3 6 35 20 27.5z" fill="#ff3d42"/>' +
    '<path d="M20 3 34 35 20 27.5 6 35z" fill="none" stroke="#fff" stroke-width="2.4" stroke-linejoin="round"/></svg>';

  // ---------- estado ----------
  var D = null, CAT = {}, PIN = null, pinAt = 0, LOCAL = {};
  function climateOn(d) { var hv = (d.climate || {}).hvac; return hv === "on" || hv === "precondition"; }
  function sentryOn(d) { return ["armed", "aware", "panic", "quiet"].indexOf(d.sentry) >= 0; }
  function anyWin(d) { var w = d.windows || {}; return Object.keys(w).some(function (k) { return w[k] === "open" || w[k] === "partial"; }); }
  function defrostOn(d) { var df = (d.climate || {}).defrost; return df === "normal" || df === "max"; }
  function st(key, real) { return has(real) ? !!real : !!LOCAL[key]; }   // estado real si llega por telemetría; si no, el último enviado

  // ---------- vistas ----------
  var VIEW = "simple";
  var ALHIDE = null;
  function show(v, push) {
    if (!$("v-" + v)) v = "simple";
    VIEW = v;
    document.querySelectorAll(".t-view").forEach(function (n) { n.classList.toggle("on", n.id === "v-" + v); });
    document.querySelectorAll(".t-row[data-v]").forEach(function (n) { n.classList.toggle("on", n.getAttribute("data-v") === v); });
    document.querySelector(".t-main").classList.toggle("map", v === "ubicacion");
    if (push !== false) document.body.classList.add("detail");
    if (v === "ubicacion") initMap();
    if (v === "camaras") camShow();
    if (v === "simple") scrLoad();
    if (v === "avisos") { secSeen(); $("av-evl").innerHTML = '<div class="t-empty">Cargando…</div>'; evRefresh(); }
    if (v === "app") appSettings();
    if (D) render(D);
  }
  function fromHash() {
    var v = (location.hash || "").replace("#", "");
    if (v) show(v); else { document.body.classList.remove("detail"); show(VIEW, false); }
  }

  // ---------- pintar ----------
  function ago(s) { return s < 60 ? s + " s" : s < 3600 ? Math.round(s / 60) + " m" : s < 172800 ? Math.round(s / 3600) + " h" : Math.round(s / 86400) + " d"; }
  function stateText(d) {
    if (d.driving) return "Conduciendo · " + num(d.speed || 0, 0) + " km/h";
    if (d.charging) return "Cargando";
    if (d.tele_silent) return "Despierto";
    return d.online === false ? "Durmiendo" : "Estacionado";
  }

  function moving(d) {
    if (!d || !d.driving) return false;
    var g = String(d.gear || "").replace(/^ShiftState/i, "").toUpperCase();
    return g === "R" || g === "N" || g === "D" || (d.speed || 0) > 1;
  }
  function render(d) {
    D = d;
    document.body.classList.toggle("ce-moving", moving(d));
    var soc = has(d.soc) ? Math.max(0, Math.min(100, d.soc)) : null;
    // cabecera del menú
    txt("name", d.name || "Mi Tesla");
    var f = $("batfill");
    f.style.width = "calc(" + (soc || 0) + "% - 4px)";
    f.className = d.charging ? "chg" : soc !== null && soc < 20 ? "low" : "";
    txt("rng", has(d.range) ? num(d.range, 0) : "—");
    txt("socl", soc === null ? "" : "· " + num(soc, 0) + " %");
    txt("state", stateText(d));
    // submenús
    var doors = d.doors || {}, open = [];
    if (["DriverFront", "PassengerFront", "DriverRear", "PassengerRear"].some(function (k) { return doors[k]; })) open.push("puerta");
    if (doors.TrunkFront) open.push("maletero delantero");
    if (doors.TrunkRear) open.push("maletero");
    if (anyWin(d)) open.push("ventanillas");
    txt("m-ctl", "Ruta, carga y estado" + (open.length ? " · " + open.join(", ") + " abierto" : ""));
    txt("m-cli", (has(d.inside) ? "Interior " + num(d.inside, 0) + "°C" : "Interior —") + (climateOn(d) ? " · encendida" : ""));
    txt("m-loc", d.place || (has(d.lat) ? num(d.lat, 5) + ", " + num(d.lon, 5) : "—"));
    var c = d.charge;
    txt("m-chg", d.charging && c ? "Cargando · " + num(c.power, c.power < 20 ? 1 : 0) + " kW" : (has(d.range) ? num(d.range, 0) + " km" : "") +
      (has(d.limit) ? (has(d.range) ? " · " : "") + "límite " + num(d.limit, 0) + " %" : ""));
    txt("m-sec", "Avisos · Centinela " + (d.sentry_label || "—").toLowerCase());
    $("m-sec").classList.toggle("dot", sentryOn(d));
    // pie
    txt("model", (d.model || "Model S").toUpperCase());
    txt("trim", d.trim || " ");
    txt("odo", has(d.odometer) ? num(d.odometer, 0) + " km" : "—");
    txt("vin", d.vin || "—");
    txt("sw", d.version || "—");
    pill();
    // aviso
    var al = $("alert");
    // el aviso flotante solo en Controles y Ubicación (en el resto tapaba los botones, p. ej. «Tu servidor» en el móvil);
    // al tocarlo se oculta hasta que llegue otro aviso
    var hideAl = !d.alert || (VIEW !== "simple" && VIEW !== "ubicacion") || (d.alert && ALHIDE === d.alert.ts);
    al.hidden = hideAl;
    al.onclick = function () {
      if (D && D.alert && D.alert.link) { location.href = D.alert.link; return; }   // mantenimiento: abre la página
      if (D && D.alert) { ALHIDE = D.alert.ts; al.hidden = true; }
    };
    if (d.alert && !hideAl) {
      al.className = "t-alert" + (d.alert.severity >= 2 ? "" : " w");
      al.textContent = d.alert.title;
      h("small", "", d.alert.zone + " · " + new Date(d.alert.ts * 1000).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" }), al);
    }
    renderSimple(d);
    renderCharge(d);
    renderSecurity(d);
    renderMap(d);
  }

  function pill() {
    if (!D) return;
    if (OFF) {
      var t = SAVED ? new Date(SAVED) : null;
      txt("upd", "Sin conexión con el servidor" + (t ? " · datos de las " + t.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" }) +
        (Date.now() - SAVED > 86400000 ? " del " + t.toLocaleDateString("es-ES", { day: "2-digit", month: "2-digit" }) : "") : ""));
      return;
    }
    var s = D.last ? Math.max(0, Math.round(Date.now() / 1000 - D.last)) : null;
    txt("upd", stateText(D) + (D.tele_silent ? " · el coche no envía telemetría" : s === null ? " · sin datos aún" : " · " + ago(s)));
  }

  // ---------- Pantalla simple (estado del coche, solo lectura) ----------
  function chip(box, label, on, warn) {
    var c = h("span", "t-chip" + (on ? " on" : "") + (warn ? " warn" : ""), label, box);
    return c;
  }
  function renderSimple(d) {
    var box = $("ro-state");
    if (!box) return;
    var doors = d.doors || {}, open = [];
    if (["DriverFront", "PassengerFront", "DriverRear", "PassengerRear"].some(function (k) { return doors[k]; })) open.push("Puerta");
    if (doors.TrunkFront) open.push("Maletero delantero");
    if (doors.TrunkRear) open.push("Maletero");
    if (anyWin(d)) open.push("Ventanillas");
    var key = [d.locked, open.join(","), d.sentry_label, d.inside, d.outside, d.charging, d.soc, d.range, d.odometer].join("|");
    if (box._k === key) return;
    box._k = key;
    box.textContent = "";
    chip(box, d.locked === true ? "Cerrado" : d.locked === false ? "Abierto" : "Cierre —", d.locked === true, d.locked === false);
    open.forEach(function (o) { chip(box, o + " abierto", false, true); });
    chip(box, "Centinela " + (d.sentry_label || "—").toLowerCase(), sentryOn(d));
    if (has(d.soc)) chip(box, "Batería " + num(d.soc, 0) + " %" + (has(d.range) ? " · " + num(d.range, 0) + " km" : ""), !!d.charging);
    if (has(d.odometer)) chip(box, "Odómetro " + num(d.odometer, 0) + " km", true);
    if (has(d.inside) || has(d.outside)) chip(box, "Interior " + (has(d.inside) ? num(d.inside, 0) + "°C" : "—") +
      " · Exterior " + (has(d.outside) ? num(d.outside, 0) + "°C" : "—"));
  }
  function scrLoad() {
    var fr = $("scr-frame");
    if (fr && VIEW === "simple" && !fr.getAttribute("src")) fr.setAttribute("src", "/log/simple?embed=1");
  }
  function bigScreen() {
    var sc = window.screen || {};
    return Math.max(Math.min(sc.width || 0, sc.height || 0), Math.min(window.innerWidth, window.innerHeight)) >= 600;
  }

  // ---------- Carga (solo lectura: km restantes, límite puesto y estado) ----------
  function renderCharge(d) {
    var c = d.charge, soc = has(d.soc) ? d.soc : null;
    txt("ch-km", has(d.range) ? num(d.range, 0) : "—");
    txt("ch-lim", "Límite de carga: " + (has(d.limit) ? num(d.limit, 0) + " %" : "—"));
    var sub;
    if (d.charging && c) {
      sub = "Cargando a " + num(c.power, c.power < 20 ? 1 : 0) + " kW" + (c.energy ? " · +" + num(c.energy, 1) + " kWh" : "") +
        (c.ttf_h ? " · completa en " + (c.ttf_h < 1 ? num(c.ttf_h * 60, 0) + " min" : num(c.ttf_h, 1) + " h") : "");
    } else sub = "Batería " + (soc === null ? "—" : num(soc, 0) + " %") + (d.charge_door ? " · tapa de carga abierta" : "");
    txt("ch-sub", sub);
    $("ch-soc").style.width = (soc || 0) + "%";
    var mk = $("ch-mark");
    if (has(d.limit)) { mk.hidden = false; mk.style.left = Math.max(0, Math.min(100, d.limit)) + "%"; mk.title = "Límite " + num(d.limit, 0) + " %"; }
    else mk.hidden = true;
    var amps = d.amps || null;
    txt("ch-info", d.charging && amps ? "Intensidad " + num(amps, 0) + " A" + (d.amps_max ? " de " + num(d.amps_max, 0) + " A" : "") :
      "El límite y la carga se cambian desde el coche o la app de Tesla.");
  }

  // ---------- Avisos ----------
  function renderSecurity(d) {
    txt("se-last-s", d.alert ? d.alert.title + " · " + d.alert.zone : "Sin avisos en los últimos 10 minutos");
  }

  // ---------- mapa (Google satélite si hay clave; si no, OpenStreetMap) ----------
  var MAP = null, NEAR = [], mapStarted = false;
  var GATTR = 'Datos del mapa © Google';
  function note(t) { var n = $("mnote"); n.hidden = !t; n.textContent = t || ""; }
  function initMap() {
    if (mapStarted) { if (MAP && MAP.resize) MAP.resize(); return; }
    mapStarted = true;
    osmMap(document.body.getAttribute("data-tiles") || "");
  }
  function pinEl(s) {
    var p = document.createElement("div");
    if (s.kind !== "sc") { p.className = "t-pin dest"; p.innerHTML = icon("plug"); }
    else if (s.closed) { p.className = "t-pin x"; p.innerHTML = icon("ban"); }
    else { p.className = "t-pin"; p.innerHTML = icon("bolt") + "<span></span>"; p.querySelector("span").textContent = has(s.available) ? s.available : ""; }
    p.title = s.name || "";
    return p;
  }
  function osmMap(gtpl) {
    var layer = "m,traffic";
    try { if (gtpl && localStorage.getItem("ce_map_layer") === "y") layer = "y"; } catch (e) {}
    function url() { return gtpl ? gtpl.replace("{lyrs}", layer) : ""; }
    if ($("m-type")) $("m-type").classList.toggle("on", layer === "y");
    var tm = TE.map($("map"), { live: true, markers: [], route: [], tileUrl: url(), maxZ: gtpl ? 20 : 18, attr: gtpl ? GATTR : null, arrowScale: 1.55 });
    if (!gtpl) note("Mapa de OpenStreetMap. Puedes elegir Google en Ajustes.");
    MAP = {
      carPos: null, list: [], started: false,
      car: function (lat, lon, hd) { this.carPos = [lat, lon, hd || 0]; this.draw(); },
      pins: function (list) { this.list = list; this.draw(); },
      draw: function () {
        var m = [];
        this.list.forEach(function (s) {
          if (has(s.lat)) m.push({ lat: s.lat, lon: s.lon, title: s.name, pin: s.kind !== "sc" ? "P" : s.closed ? "×" : String(has(s.available) ? s.available : "·"),
            pclass: s.kind !== "sc" ? "dest" : s.closed ? "x" : "" });
        });
        if (this.carPos) m.push({ lat: this.carPos[0], lon: this.carPos[1], kind: "car", heading: this.carPos[2] });
        if (!this.started && this.carPos) { tm.zoomTo(17); this.started = true; }
        tm.update({ markers: m }, this.carPos && !this.tripMode ? { follow: [this.carPos[0], this.carPos[1]] } : null);
      },
      recenter: function () { tm.recenter(); if (this.carPos) { tm.zoomTo(17); this.draw(); } },
      zoom: function (dz) { tm.zoomBy(dz); },
      type: function () {
        if (!gtpl) return toast("Para el satélite elige el mapa de Google en Ajustes.");
        layer = layer === "y" ? "m,traffic" : "y";
        try { localStorage.setItem("ce_map_layer", layer); } catch (e) {}   // la Pantalla simple usa el mismo mapa
        tm.setTiles(url(), GATTR);
        $("m-type").classList.toggle("on", layer === "y");
      },
      goto: function (lat, lon) { tm.update({}, { follow: [lat, lon], force: true }); },
      trips: function (routes) {
        this.tripMode = !!(routes && routes.length);
        if (routes && routes.length) tm.update({ routes: routes }, { refit: true });
        else {
          if (this.carPos) tm.zoomTo(17);   // primero el zoom y luego centrar en el coche
          tm.update({ routes: [] }, this.carPos ? { follow: [this.carPos[0], this.carPos[1]], force: true } : null);
          this.draw();
        }
      },
      resize: function () { this.draw(); },
    };
    if (NEAR.length) MAP.pins(NEAR);
    if (D) renderMap(D);
  }
  function renderMap(d) {
    txt("place", d.driving ? "Conduciendo · " + num(d.speed || 0, 0) + " km/h" + (d.place ? " · " + d.place : "") :
      d.place || (has(d.lat) ? num(d.lat, 5) + ", " + num(d.lon, 5) : "Buscando vehículo…"));
    if (!MAP || VIEW !== "ubicacion") return;
    if (has(d.lat)) MAP.car(d.lat, d.lon, has(d.heading) ? d.heading : 0);
  }

  // ---------- Ubicación: trayectos de hoy, la semana, el mes o el año (otra pulsación: vuelve a la ubicación actual) ----------
  var PER = null, PER_N = 0;
  var PER_TXT = { day: "hoy", week: "esta semana", month: "este mes", year: "este año" };
  function perSet(p) {
    document.querySelectorAll("#per button").forEach(function (b) { b.classList.toggle("on", b.getAttribute("data-p") === p); });
  }
  function period(p) {
    var n = ++PER_N;
    if (PER === p || !p) {
      PER = null; perSet(null); note(""); if (MAP) MAP.trips(null);
      txt("place", D ? (D.place || "") : "");
      if (D) renderMap(D);
      return;
    }
    PER = p; perSet(p); note("Cargando trayectos de " + PER_TXT[p] + "…");
    fetch("/log/trips.json?p=" + p, { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      if (n !== PER_N) return;
      if (!j.routes) throw new Error(j.error || "");
      if (!j.count) { note("Sin trayectos " + PER_TXT[p] + "."); if (MAP) MAP.trips(null); return; }
      note(j.count + (j.count === 1 ? " trayecto " : " trayectos ") + PER_TXT[p] + " · " + num(j.km, 0) + " km · vuelve a pulsar «" +
        document.querySelector('#per button[data-p="' + p + '"]').textContent + "» para ver solo dónde está el coche");
      if (MAP) MAP.trips(j.routes);
    }).catch(function () { if (n === PER_N) note("No se pudieron cargar los trayectos (sin conexión con el servidor)."); });
  }

  // ---------- Personalización del vehículo: modelo y color de la imagen de Controles ----------
  var CAR_MODELS = [["s", "Model S"], ["3", "Model 3"], ["y", "Model Y"], ["x", "Model X"]];
  var CAR_COLORS = [["#a3161b", "Rojo"], ["#e9e9e6", "Blanco"], ["#121315", "Negro"], ["#3c4045", "Gris oscuro"],
    ["#a9adb2", "Plata"], ["#1e3a8f", "Azul"], ["#2f5d50", "Verde"], ["#c96a1c", "Naranja"]];
  var CAR = { model: "s", color: "", images: {} };
  function carSrc(st) {
    return st.images && st.images[st.model] ? "/log/car/image/" + st.model + "?v=" + st.images[st.model] : "/static/car_s.webp?v=1";
  }
  function rgb2hsl(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    var mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, hh = 0, ss = 0, d = mx - mn;
    if (d) { ss = l > .5 ? d / (2 - mx - mn) : d / (mx + mn);
      hh = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; hh /= 6; }
    return [hh, ss, l];
  }
  function hsl2rgb(hh, ss, l) {
    if (!ss) { var v = Math.round(l * 255); return [v, v, v]; }
    function f(p, q, t) { if (t < 0) t += 1; if (t > 1) t -= 1; return t < 1 / 6 ? p + (q - p) * 6 * t : t < .5 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p; }
    var q = l < .5 ? l * (1 + ss) : l + ss - l * ss, p2 = 2 * l - q;
    return [Math.round(f(p2, q, hh + 1 / 3) * 255), Math.round(f(p2, q, hh) * 255), Math.round(f(p2, q, hh - 1 / 3) * 255)];
  }
  // Cambia el color de la carrocería: busca el tono dominante (los píxeles con color) y lo lleva al color elegido
  function recolor(img, hex, cb) {
    try {
      var w = img.naturalWidth, hgt = img.naturalHeight, c = document.createElement("canvas");
      c.width = w; c.height = hgt;
      var x = c.getContext("2d"); x.drawImage(img, 0, 0);
      var im = x.getImageData(0, 0, w, hgt), a = im.data, hist = new Array(36).fill(0), Ls = 0, Ln = 0, i, hs;
      for (i = 0; i < a.length; i += 16) {
        hs = rgb2hsl(a[i], a[i + 1], a[i + 2]);
        if (hs[1] > .35 && hs[2] > .12 && hs[2] < .85) hist[Math.floor(hs[0] * 36) % 36] += 1;
      }
      var best = 0; for (i = 1; i < 36; i++) if (hist[i] > hist[best]) best = i;
      var srcH = (best + .5) / 36;
      for (i = 0; i < a.length; i += 16) {
        hs = rgb2hsl(a[i], a[i + 1], a[i + 2]);
        var dh = Math.abs(hs[0] - srcH); dh = Math.min(dh, 1 - dh);
        if (hs[1] > .35 && dh < .06) { Ls += hs[2]; Ln++; }
      }
      var srcL = Ln ? Ls / Ln : .4;
      var t = parseInt(hex.slice(1), 16), tg = rgb2hsl(t >> 16 & 255, t >> 8 & 255, t & 255);
      for (i = 0; i < a.length; i += 4) {
        hs = rgb2hsl(a[i], a[i + 1], a[i + 2]);
        var d2 = Math.abs(hs[0] - srcH); d2 = Math.min(d2, 1 - d2);
        var wgt = Math.max(0, Math.min(1, (hs[1] - .12) / .25)) * Math.max(0, Math.min(1, (.09 - d2) / .04));
        if (wgt <= 0) continue;
        var nl = Math.max(0, Math.min(1, hs[2] + (tg[2] - srcL) * (1 - Math.abs(hs[2] - .5))));
        var ns = tg[1] < .12 ? tg[1] : Math.min(1, hs[1] * (tg[1] / .75 + .15));
        var o = hsl2rgb(tg[0], ns, nl);
        a[i] = Math.round(a[i] * (1 - wgt) + o[0] * wgt); a[i + 1] = Math.round(a[i + 1] * (1 - wgt) + o[1] * wgt);
        a[i + 2] = Math.round(a[i + 2] * (1 - wgt) + o[2] * wgt);
      }
      x.putImageData(im, 0, 0);
      cb(c.toDataURL("image/webp", .9));
    } catch (e) { cb(null); }
  }
  function carPaint(target, st, done) {
    var img = new Image();
    img.onload = function () {
      if (!st.color) { target.src = img.src; if (done) done(); return; }
      recolor(img, st.color, function (url) { target.src = url || img.src; if (done) done(); });
    };
    img.onerror = function () { target.src = "/static/car_s.webp?v=1"; if (done) done(); };
    img.src = carSrc(st);
  }
  function carApply() {
    var el = document.querySelector("#v-simple .t-car");
    if (!el) return;
    var name = (CAR_MODELS.filter(function (m) { return m[0] === CAR.model; })[0] || [0, "Tesla"])[1];
    el.alt = "Tesla " + name;
    carPaint(el, CAR);
  }
  function carLoad() {
    try { var c = JSON.parse(localStorage.getItem("ce_car") || "null"); if (c) { CAR = c; carApply(); } } catch (e) {}
    fetch("/log/car/style.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      if (!j || !j.model) return;
      var same = JSON.stringify(j) === JSON.stringify(CAR);
      CAR = j; try { localStorage.setItem("ce_car", JSON.stringify(j)); } catch (e) {}
      if (!same) carApply();
    }).catch(function () {});
  }
  function carPanel() {
    var st = JSON.parse(JSON.stringify(CAR));
    var pnl = h("div", "t-cust", undefined, document.body);
    var bg = h("div", "t-custbg", undefined, document.body);
    function close() { pnl.remove(); bg.remove(); }
    bg.onclick = close;
    var hd = h("div", "t-cust-h", undefined, pnl);
    h("b", "", "Personalización del vehículo", hd);
    var x = h("button", "t-cust-x", undefined, hd); x.innerHTML = icon("close"); x.setAttribute("aria-label", "Cerrar"); x.onclick = close;
    var pv = h("div", "t-cust-pv", undefined, pnl); var pim = h("img", "", undefined, pv); pim.alt = "Vista previa";
    function preview() { carPaint(pim, st); }
    h("div", "t-cust-t", "Modelo", pnl);
    var ml = h("div", "t-cust-models", undefined, pnl);
    CAR_MODELS.forEach(function (m) {
      var b = h("button", "t-cust-m", undefined, ml); b.type = "button";
      var th = h("span", "th", undefined, b);
      var has = m[0] === "s" || (st.images && st.images[m[0]]);
      if (has) { var ti = h("img", "", undefined, th); ti.src = m[0] === "s" && !(st.images && st.images.s) ? "/static/car_s.webp?v=1" : "/log/car/image/" + m[0] + "?v=" + st.images[m[0]]; ti.alt = ""; }
      else { th.classList.add("empty"); th.textContent = "+ Añadir imagen"; }
      h("b", "", m[1], b);
      b.classList.toggle("on", st.model === m[0]);
      b.onclick = function () {
        if (!has) { pick(m[0]); return; }
        st.model = m[0]; ml.querySelectorAll(".t-cust-m").forEach(function (n) { n.classList.toggle("on", n === b); }); preview();
      };
    });
    var up = h("button", "t-cust-up", "Cambiar la imagen de este modelo…", pnl); up.type = "button";
    up.onclick = function () { pick(st.model); };
    h("p", "t-cust-n", "Puedes poner una foto de tu coche (o la del configurador) para cada modelo. Mejor de lado, con fondo oscuro.", pnl);
    function pick(model) {
      var inp = document.createElement("input"); inp.type = "file"; inp.accept = "image/*";
      inp.onchange = function () {
        var f = inp.files && inp.files[0]; if (!f) return;
        if (f.size > 8 * 1024 * 1024) { toast("La imagen es demasiado grande (máximo 8 MB).", "err"); return; }
        var rd = new FileReader();
        rd.onload = function () {
          // se reduce a 1100 px de ancho antes de enviarla
          var im = new Image();
          im.onload = function () {
            var k = Math.min(1, 1100 / im.naturalWidth), c = document.createElement("canvas");
            c.width = Math.round(im.naturalWidth * k); c.height = Math.round(im.naturalHeight * k);
            c.getContext("2d").drawImage(im, 0, 0, c.width, c.height);
            postJSON("/log/car/image", { model: model, data: c.toDataURL("image/webp", .9) }).then(function (j) {
              st.images = j.images || st.images; st.model = model; CAR.images = st.images;
              close(); carPanelWith(st);
            }).catch(function (e) { toast("No se pudo subir: " + e.message, "err"); });
          };
          im.src = rd.result;
        };
        rd.readAsDataURL(f);
      };
      inp.click();
    }
    h("div", "t-cust-t", "Color", pnl);
    var pal = h("div", "t-cust-pal", undefined, pnl);
    var orig = h("button", "t-cust-c orig", undefined, pal); orig.type = "button"; orig.title = "Color original de la imagen";
    orig.textContent = "Original";
    CAR_COLORS.forEach(function (c) {
      var b = h("button", "t-cust-c", undefined, pal); b.type = "button"; b.title = c[1]; b.style.background = c[0];
      b.setAttribute("aria-label", c[1]); b.setAttribute("data-c", c[0]);
    });
    var cust = h("label", "t-cust-c any", undefined, pal); cust.title = "Otro color";
    var ci = h("input", "", undefined, cust); ci.type = "color"; ci.value = st.color || "#a3161b";
    h("span", "", "Otro", cust);
    function mark() {
      pal.querySelectorAll(".t-cust-c").forEach(function (n) {
        var c = n.getAttribute("data-c");
        n.classList.toggle("on", n === orig ? !st.color : n === cust ? !!st.color && !CAR_COLORS.some(function (k) { return k[0] === st.color; }) : c === st.color);
      });
    }
    pal.onclick = function (e) {
      var b = e.target.closest(".t-cust-c"); if (!b || b === cust) return;
      st.color = b === orig ? "" : b.getAttribute("data-c"); mark(); preview();
    };
    ci.oninput = function () { st.color = ci.value; mark(); preview(); };
    var act = h("div", "t-cust-a", undefined, pnl);
    var sv = h("button", "t-cust-save", undefined, act); sv.type = "button";
    sv.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"><path d="M5 4h11l3 3v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/></svg><span>Guardar</span>';
    sv.onclick = function () {
      sv.disabled = true;
      postJSON("/log/car/style", { model: st.model, color: st.color }).then(function (j) {
        CAR = j; try { localStorage.setItem("ce_car", JSON.stringify(j)); } catch (e) {}
        carApply(); close(); toast("Guardado: así se verá el coche en la pantalla.", "ok");
        var fr = $("scr-frame"); if (fr && fr.contentWindow) fr.contentWindow.postMessage("se:car", location.origin);
      }).catch(function (e) { sv.disabled = false; toast("No se pudo guardar: " + e.message, "err"); });
    };
    mark(); preview();
    requestAnimationFrame(function () { pnl.classList.add("open"); bg.classList.add("open"); });
  }
  function carPanelWith(st) { CAR.model = st.model; CAR.images = st.images; carPanel(); }

  // ---------- cargadores cercanos ----------
  function nearby() {
    var l = $("nearl");
    l.innerHTML = '<p class="t-muted">Buscando cargadores…</p>';
    fetch("/log/nearby.json?live=1", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      l.textContent = "";
      if (j.error) { h("p", "t-muted", j.error, l); return; }
      if (j.asleep) { h("p", "t-muted", "El coche está dormido. Despiértalo desde Controles y vuelve a pulsar el rayo.", l); return; }
      NEAR = j.sites || [];
      if (j.note) h("p", "t-muted t-nnote", j.note, l);
      if (!NEAR.length) h("p", "t-muted", "No hay supercargadores a menos de 300 km.", l);
      NEAR.forEach(function (s) {
        var it = h("div", "t-ns", undefined, l), tx = h("div", "tx", undefined, it);
        var nm = s.name || "Cargador", cut = nm.indexOf(" - ");
        h("b", "", cut > 0 ? nm.slice(0, cut) : nm, tx);
        if (cut > 0) h("span", "", nm.slice(cut + 3), tx);
        h("span", "", s.kind === "sc" ? (s.closed ? "Supercargador Tesla · cerrado" : "Supercargador Tesla") : "Cargador de destino", tx);
        if (s.kind === "sc" && !s.closed && has(s.available)) h("span", "", s.available + " de " + s.total + " puntos libres", tx);
        else if (s.kind === "sc" && has(s.total)) h("span", "", s.total + " puntos" + (has(s.kw) ? " · hasta " + s.kw + " kW" : "") +
          (s.city ? " · " + s.city : ""), tx);
        if (s.street) h("span", "", s.street, tx);
        if (s.url) {
          var tl = h("a", "", "Ver en tesla.com", tx);
          tl.href = s.url; tl.target = "_blank"; tl.rel = "noopener";
          tl.onclick = function (e) { e.stopPropagation(); };
        }
        if (has(s.lat)) {
          var a = h("a", "", "Cómo llegar", tx);
          a.href = "https://www.google.com/maps/dir/?api=1&destination=" + s.lat + "," + s.lon;
          a.target = "_blank"; a.rel = "noopener";
          a.onclick = function (e) { e.stopPropagation(); };
        }
        var bx = h("div", "bx", undefined, it);
        bx.appendChild(pinEl(s));
        h("em", "", num(s.km, 1) + " km", bx);
        it.onclick = function () { if (MAP && has(s.lat)) MAP.goto(s.lat, s.lon); };
      });
      if (MAP) MAP.pins(NEAR);
    }).catch(function () { l.innerHTML = '<p class="t-muted">No se pudo consultar.</p>'; });
  }

  // ---------- órdenes ----------
  function toast(msg, cls, ms) {
    var t = $("toast");
    t.className = "t-toast " + (cls || "");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast._t);
    if (ms !== 0) toast._t = setTimeout(function () { t.hidden = true; }, ms || 3500);
  }
  function pinOk() { return PIN && Date.now() - pinAt < 5 * 60000; }
  function openSheet(build) { var box = $("sheetin"); box.textContent = ""; build(box); $("sheet").hidden = false; }
  function closeSheet() { $("sheet").hidden = true; }
  function sbtn(parent, text, pri, fn) { var b = h("button", "t-sb" + (pri ? " pri" : ""), text, parent); b.type = "button"; b.onclick = fn; return b; }
  function confirmThen(title, sub, fn) {
    openSheet(function (box) {
      h("h3", "", title, box); if (sub) h("div", "sub", sub, box);
      var a = h("div", "t-btns", undefined, box);
      sbtn(a, "Sí, enviar", true, function () { closeSheet(); fn(); });
      sbtn(a, "Cancelar", false, closeSheet);
    });
  }
  function choose(title, sub, opts) {
    openSheet(function (box) {
      h("h3", "", title, box); if (sub) h("div", "sub", sub, box);
      var a = h("div", "t-btns", undefined, box);
      opts.forEach(function (o, i) { sbtn(a, o[0], i === 0, function () { closeSheet(); o[1](); }); });
      sbtn(a, "Cancelar", false, closeSheet);
    });
  }
  function askPin(then) {
    openSheet(function (box) {
      h("h3", "", "PIN de órdenes", box);
      if (D && !D.admin_pin) {
        h("div", "sub", "Esta orden necesita un PIN y todavía no hay ninguno. Créalo en Ajustes → Órdenes al coche.", box);
        sbtn(h("div", "t-btns", undefined, box), "Entendido", true, closeSheet);
        return;
      }
      h("div", "sub", "Por seguridad, esta orden necesita tu PIN.", box);
      var inp = h("input", "t-pinin", undefined, box);
      inp.type = "password"; inp.inputMode = "numeric"; inp.autocomplete = "off"; inp.maxLength = 8;
      inp.setAttribute("aria-label", "PIN");
      var a = h("div", "t-btns", undefined, box);
      function go() { if (inp.value.length < 4) return; PIN = inp.value; pinAt = Date.now(); closeSheet(); then(); }
      sbtn(a, "Aceptar", true, go);
      sbtn(a, "Cancelar", false, closeSheet);
      inp.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
      setTimeout(function () { inp.focus(); }, 50);
    });
  }
  var BUSY = false;
  function send(cmd, params, node, onOk, always) {
    var meta = CAT[cmd] || {};
    if (moving(D)) {   // con el coche en marcha no se envía ninguna orden
      toast("El coche está en marcha: los mandos se activan cuando esté en P.", "err", 4000);
      if (always) always(); return;
    }
    if (meta.sensitive && !pinOk()) return askPin(function () { send(cmd, params, node, onOk, always); });
    if (BUSY) { toast("Espera, hay otra orden en curso…"); if (always) always(); return; }
    if (OFF || navigator.onLine === false) {
      toast("Sin conexión con el servidor: la orden no se ha enviado. Vuelve a probar cuando se recupere la conexión.", "err", 5000);
      if (always) always(); poll(); return;
    }
    BUSY = true;
    if (node) node.classList.add("busy");
    toast("Enviando: " + (meta.label || cmd) + (D && !D.online ? " · despertando el coche (hasta 45 s)…" : "…"), "", 0);
    fetch("/log/cmd", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CentryEye": "1" },
      body: JSON.stringify({ cmd: cmd, params: params || {}, pin: meta.sensitive ? PIN : undefined }),
    }).then(function (r) {
      return r.json().then(function (j) { return { ok: r.ok, j: j }; }, function () { return { ok: false, j: { error: "Respuesta no válida" } }; });
    }).then(function (res) {
      if (res.ok) { toast("Hecho: " + res.j.label + (res.j.woke ? " (el coche se ha despertado)" : ""), "ok"); if (onOk) onOk(); }
      else if (res.j.code === "bad_pin" || res.j.code === "pin_required") {
        PIN = null; toast(res.j.error, "err");
        if (res.j.code === "pin_required") askPin(function () { send(cmd, params, node, onOk, always); });
      } else toast(res.j.error || "No se pudo enviar la orden", "err", 6500);
    }).catch(function () { toast("Sin conexión con el servidor: la orden no se ha enviado", "err"); })
      .then(function () { BUSY = false; if (node) node.classList.remove("busy"); if (always) always(); setTimeout(poll, 1500); });
  }

  // ---------- avisos en este dispositivo (Web Push) ----------
  function b64uToBytes(s) {
    s = s.replace(/-/g, "+").replace(/_/g, "/"); while (s.length % 4) s += "=";
    var r = atob(s), out = new Uint8Array(r.length); for (var i = 0; i < r.length; i++) out[i] = r.charCodeAt(i); return out;
  }
  var SWR = null;
  function pushState(msg, btn, test) {
    txt("se-push-s", msg);
    var b = $("se-push-b"), t = $("se-push-t");
    b.hidden = !btn; if (btn) b.textContent = btn;
    t.hidden = !test;
  }
  function isIOS() { return /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1); }
  function standalone() { return window.navigator.standalone === true || window.matchMedia("(display-mode: standalone)").matches; }
  function postJSON(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CentryEye": "1" },
      body: JSON.stringify(body || {}) }).then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || "Error"); return j; }); });
  }
  var IN_APP = /(Centry|Tesla)Eye-Android/.test(navigator.userAgent); // app SentryEye (y la 4.4.0)
  function appMenu() {
    // Dentro de la app de Android: accesos a sus pantallas propias (historial de avisos y ajustes)
    var menu = document.querySelector(".t-menu"), diary = menu.querySelector(".t-grp") || menu.querySelector('a[href="/log"]');
    [["app", "gear", "Ajustes de la app", "Servidor, avisos y batería"], ["avisos", "bell", "Avisos", "Historial de avisos del Centinela"]]
      .forEach(function (r) {
        var a = document.createElement("a");
        a.className = "t-row"; a.href = "#" + r[0]; a.setAttribute("data-v", r[0]);
        a.innerHTML = "<i>" + icon(r[1]) + "</i><div><b></b><span></span></div>";
        a.querySelector("b").textContent = r[2]; a.querySelector("span").textContent = r[3];
        menu.appendChild(a); // al final: Consultar queda encima de los ajustes
      });
  }
  function initPush() {
    if (IN_APP) {
      pushState("En esta app los avisos llegan como notificaciones de Android.", null);
      return;
    }
    if (!("serviceWorker" in navigator)) return pushState("Este navegador no admite avisos.", null);
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(function (reg) {
      SWR = reg;
      if (!("PushManager" in window) || !("Notification" in window)) {
        return pushState(isIOS() && !standalone() ? "En iPhone: Compartir → «Añadir a pantalla de inicio» y abre SentryEye desde ese icono." :
          "Este navegador no admite avisos.", null);
      }
      return reg.pushManager.getSubscription().then(function (sub) {
        if (sub && Notification.permission === "granted") {
          postJSON("/log/push/subscribe", { subscription: sub.toJSON(), label: navigator.userAgent }).catch(function () {});
          pushState("Activados: recibirás los avisos del Centinela aquí.", "Desactivar", true);
        } else if (Notification.permission === "denied") pushState("Bloqueados en los ajustes del navegador o del iPhone.", null);
        else pushState("Recibe aquí los avisos del Centinela, como en la app de Android.", "Activar");
      });
    }).catch(function () { pushState("No se pudo preparar los avisos (¿la página va por https?).", null); });
  }
  // iPhone / iPad: SentryEye como web app (pantalla de inicio) y avisos push (iOS 16.4 o posterior)
  function iosBanner() {
    if (IN_APP || !isIOS()) return;
    try { if (Date.now() - (+localStorage.getItem("ce_ios_x") || 0) < 7 * 86400000) return; } catch (e) {}
    var st = standalone(), canPush = "Notification" in window && "PushManager" in window;
    if (st && (!canPush || Notification.permission !== "default")) return;
    var b = h("div", "ce-ios", undefined, document.body);
    b.setAttribute("role", "status");
    var tx = h("div", "tx", undefined, b);
    if (!st) {
      h("b", "", "Instala SentryEye en tu " + (/iPad/.test(navigator.userAgent) ? "iPad" : "iPhone"), tx);
      var sp = h("span", "", "", tx);
      sp.innerHTML = "Pulsa <b>Compartir</b> <svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' stroke-linecap='round'>" +
        "<path d='M12 3v12M8 7l4-4 4 4M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7'/></svg> y luego <b>«Añadir a pantalla de inicio»</b>. " +
        "Ábrela desde ese icono para usarla como app y recibir los avisos.";
    } else {
      h("b", "", "Activa los avisos", tx);
      h("span", "", "Recibe en este " + (/iPad/.test(navigator.userAgent) ? "iPad" : "iPhone") +
        " los avisos del Centinela, del mantenimiento y de los móviles que piden conectarse.", tx);
      var on = h("button", "ce-ios-b", "Activar", b); on.type = "button";
      on.onclick = function () { b.remove(); togglePush(); };
    }
    var x = h("button", "ce-ios-x", "×", b); x.type = "button"; x.setAttribute("aria-label", "Cerrar");
    x.onclick = function () { b.remove(); try { localStorage.setItem("ce_ios_x", String(Date.now())); } catch (e) {} };
  }
  // «Comprobar avisos y sonido»: dice paso a paso qué falta (sobre todo en la web app del iPhone)
  function diagnose() {
    openSheet(function (box0) {
      var box = h("div", "t-diagbox", undefined, box0);
      h("h3", "", "Avisos en este dispositivo", box);
      var list = h("div", "t-chk", undefined, box);
      var out = h("div", "t-res", "", box);
      function line(ok, title, sub) {
        var r = h("div", "t-chkr " + (ok === true ? "ok" : ok === false ? "bad" : "mid"), undefined, list);
        h("i", "", ok === true ? "✓" : ok === false ? "✕" : "…", r);
        var d = h("div", "", undefined, r); h("b", "", title, d); if (sub) h("span", "", sub, d);
      }
      var ios = isIOS(), st = standalone();
      var canPush = "Notification" in window && "PushManager" in window && !!SWR;
      function run() {
        list.innerHTML = "";
        if (ios) line(st, st ? "Abierta desde la pantalla de inicio" : "Abierta en Safari",
          st ? "" : "En iPhone los avisos solo funcionan abriendo SentryEye desde su icono: Compartir → «Añadir a pantalla de inicio».");
        if (!("Notification" in window) || !("PushManager" in window)) {
          line(false, "Este navegador no admite avisos", ios ? "Necesitas iOS 16.4 o posterior y abrirla desde la pantalla de inicio." : "");
        } else {
          var perm = Notification.permission;
          line(perm === "granted" ? true : perm === "denied" ? false : null, "Permiso de notificaciones: " +
            (perm === "granted" ? "concedido" : perm === "denied" ? "denegado" : "sin pedir"),
            perm === "denied" ? (ios ? "Actívalo en Ajustes del iPhone → Notificaciones → SentryEye." :
              "Actívalo en los permisos del sitio en el navegador.") : perm === "default" ? "Pulsa «Activar avisos»." : "");
        }
        if (!canPush) { out.textContent = ""; return; }
        SWR.pushManager.getSubscription().then(function (sub) {
          line(!!sub, sub ? "Avisos activados en este dispositivo" : "Avisos sin activar en este dispositivo");
          if (!sub) return;
          return postJSON("/log/push/check", { endpoint: sub.endpoint }).then(function (j) {
            var l = j.last;
            line(j.known, j.known ? "Registrado en el servidor (SentryEye " + (j.version || "") + ")" : "El servidor no conoce este dispositivo",
              !j.known ? "Pulsa «Activar avisos» otra vez." : !l ? "Aún no se le ha enviado ningún aviso." :
                (l.status > 0 && l.status < 300) ? "Último aviso entregado." :
                  "El último aviso NO se entregó: " + (l.status || "") + " " + (l.err || ""));
          });
        }).catch(function (e) { line(false, "No se pudo comprobar", String(e && e.message || e)); });
      }
      run();
      var a = h("div", "t-btns", undefined, box);
      sbtn(a, "Probar sonido", true, function () {
        if (window.CE_unlock) window.CE_unlock();
        if (window.CE_bell) window.CE_bell(1);
        out.className = "t-res"; out.textContent = "¿Has oído la campana? Si no, sube el volumen" + (ios ? " (el interruptor de silencio también puede silenciarla en iOS 16)." : ".");
      });
      if (canPush) sbtn(a, "Activar avisos", false, function () { closeSheet(); togglePush(); });
      if (canPush) sbtn(a, "Enviar notificación de prueba", false, function () {
        out.className = "t-res"; out.textContent = "Enviando…";
        SWR.pushManager.getSubscription().then(function (sub) {
          if (!sub) { out.className = "t-res err"; out.textContent = "Primero activa los avisos."; return; }
          return postJSON("/log/push/test-me", { endpoint: sub.endpoint }).then(function (j) {
            out.className = "t-res " + (j.ok ? "ok" : "err"); out.textContent = j.msg + (j.ok && ios ? " Bloquea el iPhone o sal de la app para verla como notificación." : "");
            setTimeout(run, 1500);
          });
        }).catch(function (e) { out.className = "t-res err"; out.textContent = String(e && e.message || e); });
      });
      sbtn(a, "Aviso de prueba en pantalla", false, function () {
        if (window.CE_unlock) window.CE_unlock();
        postJSON("/log/push/test", {}).then(function () {
          out.className = "t-res ok"; out.textContent = "Enviado: en unos segundos debe salir arriba con la campana.";
          setTimeout(function () { if (window.CE_poll) window.CE_poll(); }, 800);
        }).catch(function (e) { out.className = "t-res err"; out.textContent = String(e && e.message || e); });
      });
    });
  }
  function togglePush() {
    if (!SWR) { toast("Espera un momento y vuelve a intentarlo.", "err"); return; }
    if ("Notification" in window && Notification.permission === "default") {
      // Safari (iPhone) solo pregunta si se pide justo al tocar el botón: primero el permiso, luego la suscripción
      var pr = Notification.requestPermission();
      if (pr && pr.then) pr.then(function (perm) {
        if (perm !== "granted") { toast("No se concedió el permiso para los avisos.", "err", 6000); return; }
        togglePush();
      });
      return;
    }
    SWR.pushManager.getSubscription().then(function (sub) {
      if (sub && Notification.permission === "granted") {
        return sub.unsubscribe().then(function () { return postJSON("/log/push/unsubscribe", { subscription: sub.toJSON() }); })
          .then(function () { pushState("Desactivados en este dispositivo.", "Activar"); });
      }
      return Notification.requestPermission().then(function (perm) {
        if (perm !== "granted") throw new Error("Permiso no concedido");
        return SWR.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64uToBytes(document.body.getAttribute("data-vk")) });
      }).then(function (s2) { return postJSON("/log/push/subscribe", { subscription: s2.toJSON(), label: navigator.userAgent }); })
        .then(function () { pushState("Activados: recibirás los avisos del Centinela aquí.", "Desactivar", true); toast("Avisos activados", "ok"); });
    }).catch(function (e) { toast("No se pudieron activar: " + e.message, "err", 6000); });
  }


  // ---------- historial de avisos (Seguridad y «Avisos») ----------
  // En la app de Android sale del propio móvil (funciona sin conexión); en la web, del servidor.
  var APP = window.CentryEyeApp || window.TeslaEyeApp || null; // puente de la app (4.4.0: TeslaEyeApp)
  var EVS = null;
  var MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  var DIAS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
  function when(ms) {
    var d = new Date(ms), n = new Date(), y = new Date(); y.setDate(n.getDate() - 1);
    var hm = d.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    var day = d.toDateString() === n.toDateString() ? "Hoy" : d.toDateString() === y.toDateString() ? "Ayer" :
      DIAS[d.getDay()].charAt(0).toUpperCase() + DIAS[d.getDay()].slice(1) + " " + d.getDate() + " " + MESES[d.getMonth()] +
      (d.getFullYear() !== n.getFullYear() ? " " + d.getFullYear() : "");
    return day + " · " + hm;
  }
  function evLoad(cb) {
    if (APP) { try { cb(JSON.parse(APP.events())); } catch (e) { cb([]); } return; }
    fetch("/log/events.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); }).then(function (j) {
      if (!j.events) throw new Error(j.error || "");
      cb(j.events.map(function (e) {
        return { id: e.id, ts: Math.round(e.ts * 1000), title: e.title, zone: e.zone, detail: e.detail, severity: e.severity,
          category: e.category, recording: e.recording, clip: e.clip, notify: e.notify };
      }));
    }).catch(function () { cb(null); });
  }
  function evDelete(id, ok) {
    if (APP) { APP.deleteEvent(String(id)); ok(); return; }
    postJSON("/log/events/delete", { id: id }).then(ok).catch(function (e) { toast("No se pudo borrar: " + (e.message || "sin conexión con el servidor"), "err"); });
  }
  function evDeleteAll(ok) {
    if (APP) { APP.deleteAll(); ok(); return; }
    postJSON("/log/events/delete", { all: true }).then(ok).catch(function (e) { toast("No se pudo borrar: " + (e.message || "sin conexión con el servidor"), "err"); });
  }
  function recLine(e, tx) {
    if (e.category !== "amenaza" && e.category !== "centinela") return;
    var r = e.recording;
    h("span", "rec" + (r === true ? " on" : r === false ? "" : " na"),
      r === true ? "Con grabación" : r === false ? "Sin grabación" : "Grabación: sin datos", tx);
  }
  function evList(box, all) {
    box.textContent = "";
    if (EVS === null) { h("div", "t-empty", "No se pudo cargar el historial (sin conexión con el servidor).", box); return; }
    if (!EVS.length) { h("div", "t-empty", "No hay avisos guardados.", box); return; }
    EVS.slice(0, 300).forEach(function (e) {
      var it = h("div", "t-ev s" + Math.min(2, e.severity || 0), undefined, box);
      h("i", "bar", undefined, it);
      var tx = h("div", "tx", undefined, it);
      h("b", "", e.title || "Aviso", tx);
      h("span", "when", when(e.ts), tx);
      var z = [e.zone, e.detail].filter(function (x) { return x; }).join(" · ");
      if (z) h("span", "", z, tx);
      recLine(e, tx);
      var del = h("button", "t-del", undefined, it);
      del.type = "button"; del.setAttribute("aria-label", "Borrar este aviso"); del.innerHTML = icon("trash");
      del.onclick = function () {
        evDelete(e.id, function () {
          EVS = EVS.filter(function (x) { return x.id !== e.id; }); evRender(); toast("Aviso borrado", "ok", 1800);
        });
      };
    });
    if (all) all.disabled = !EVS.length;
  }
  function evRender() {
    if (!$("se-hist").hidden) evList($("se-evl"), $("se-hist-all"));
    if (VIEW === "avisos") {
      evList($("av-evl"), $("av-all"));
      txt("av-sub", EVS === null ? "" : EVS.length + (EVS.length === 1 ? " aviso" : " avisos") +
        " · la grabación es experimental: se deduce del Centinela y del estado de la cámara");
    }
  }
  function evRefresh() { evLoad(function (l) { EVS = l; evRender(); }); }
  window.TE_evRefresh = function () { evRefresh(); if (window.CE_secUnread) window.CE_secUnread(); };
  function askDeleteAll() {
    openSheet(function (box) {
      h("h3", "", "Borrar todos los avisos", box);
      h("div", "sub", APP ? "Se borran de este móvil y del servidor." : "Se borran del servidor y de los móviles vinculados.", box);
      var a = h("div", "t-btns", undefined, box);
      sbtn(a, "Borrar todo", true, function () { closeSheet(); evDeleteAll(function () { EVS = []; evRender(); toast("Historial borrado", "ok"); }); });
      sbtn(a, "Cancelar", false, closeSheet);
    });
  }
  // Avisos sin ver: globo rojo con el número en «Seguridad»; se quitan al abrir «Ver historial» (o la lista de Avisos)
  function seenGet() {
    var v = 0;
    try { v = +localStorage.getItem("ce_ev_seen") || 0; if (!v) { v = Date.now(); localStorage.setItem("ce_ev_seen", String(v)); } } catch (e) {}
    return v;
  }
  function secBadge(n) {
    document.querySelectorAll('.t-menu a[data-v="seguridad"] > i, .t-menu a[href="/log/screen#seguridad"] > i').forEach(function (i) {
      var b = i.querySelector(".ce-badge");
      if (!n) { if (b) b.remove(); return; }
      if (!b) { b = h("em", "ce-badge", "", i); b.title = "Avisos sin ver"; }
      b.textContent = n > 99 ? "99+" : n;
    });
  }
  function secUnread() {
    if (window.TE_OFFLINE && !APP) return;
    var seen = seenGet();
    evLoad(function (list) {
      if (!list) return;
      secBadge(list.filter(function (e) { return e.ts > seen && e.notify !== false; }).length);
      camCount(list);
    });
  }
  function secSeen() {
    try { localStorage.setItem("ce_ev_seen", String(Date.now())); } catch (e) {}
    secBadge(0);
  }
  window.CE_secUnread = secUnread;

  // ---------- Cámaras: globo con los eventos con grabación sin ver ----------
  function camGet() {
    var v = 0;
    try { v = +localStorage.getItem("ce_cam_seen") || 0; if (!v) { v = Date.now(); localStorage.setItem("ce_cam_seen", String(v)); } } catch (e) {}
    return v;
  }
  function camBadge(n) {
    document.querySelectorAll('.t-menu a[data-v="camaras"] > i, .t-menu a[href="/log/screen#camaras"] > i').forEach(function (i) {
      var b = i.querySelector(".ce-badge");
      if (!n) { if (b) b.remove(); return; }
      if (!b) { b = h("em", "ce-badge", "", i); b.title = "Eventos con grabación sin ver"; }
      b.textContent = n > 99 ? "99+" : n;
    });
    txt("m-cam", n ? n + (n === 1 ? " grabación nueva" : " grabaciones nuevas") : "Grabaciones del Centinela y la dashcam");
  }
  function camCount(list) {
    var seen = camGet();
    camBadge(list.filter(function (e) { return (e.clip || e.recording === true) && e.ts > seen; }).length);
  }
  function camShow() {
    try { localStorage.setItem("ce_cam_seen", String(Date.now())); } catch (e) {}
    camBadge(0);
    if (window.CE_cams) window.CE_cams.show();
  }
  function initHist() {
    $("se-hist-b").onclick = function () {
      var p = $("se-hist"), open = p.hidden;
      if (open) secSeen();
      p.hidden = !open; $("se-hist-b").classList.toggle("open", open);
      $("se-hist-b").querySelector("span").textContent = open ? "Ocultar historial" : "Ver historial";
      if (open) { $("se-evl").innerHTML = '<div class="t-empty">Cargando…</div>'; evRefresh(); }
    };
    $("se-hist-all").onclick = askDeleteAll;
    $("av-all").onclick = askDeleteAll;
  }

  // ---------- ajustes de la app de Android (dentro de LIVE, sin ocultar el menú) ----------
  var CBS = {}, CBN = 0;
  window.TE_cb = function (id, res) { var f = CBS[id]; delete CBS[id]; if (f) f(res || {}); };
  function appCall(fn, args, cb) {
    var id = "c" + (++CBN); CBS[id] = cb; APP[fn].apply(APP, (args || []).concat([id]));
  }
  function section(acc, ic, title, sub, build) {
    var sec = h("div", "t-sec", undefined, acc);
    var hd = h("button", "t-sech", undefined, sec); hd.type = "button";
    hd.innerHTML = "<i>" + icon(ic) + "</i><div><b></b><span></span></div><em class='t-chev'>" + icon("chevd") + "</em>";
    hd.querySelector("b").textContent = title; hd.querySelector("span").textContent = sub || "";
    var body = h("div", "t-secb", undefined, sec);
    hd.onclick = function () { sec.classList.toggle("open"); };
    build(body, hd.querySelector("span"));
    return sec;
  }
  function sbtn2(p, text, cls, fn) { var b = h("button", "t-sbtn " + (cls || ""), text, p); b.type = "button"; b.onclick = fn; return b; }
  function appSettings() {
    if (!APP) return;
    var cfg = {};
    try { cfg = JSON.parse(APP.settings()); } catch (e) {}
    txt("app-sub", "SentryEye " + (cfg.version || "") + (cfg.configured ? " · vinculada a tu servidor" : " · sin servidor vinculado"));
    var acc = $("app-acc"), open = {};
    acc.querySelectorAll(".t-sec").forEach(function (n, i) { if (n.classList.contains("open")) open[i] = 1; });
    acc.textContent = "";
    section(acc, "server", "Tu servidor SentryEye", cfg.configured ? cfg.server : "Sin vincular", function (b) {
      h("p", "", "Puedes cambiar la dirección sin tocar el token: deja el token vacío y se usa el que ya tiene el móvil (o el de este servidor). " +
        "También puedes abrir el panel del servidor en este móvil y pulsar «Vincular este móvil».", b);
      h("label", "", "Dirección", b);
      var u = h("input", "", undefined, b); u.type = "url"; u.placeholder = "https://centryeye.tudominio.com"; u.value = cfg.server || "";
      u.autocapitalize = "off"; u.spellcheck = false;
      h("label", "", "Token del móvil", b);
      var t = h("input", "", undefined, b); t.type = "password"; t.placeholder = cfg.configured ? "•••••• (guardado)" : "Pega aquí el token";
      var row = h("div", "t-2 t-col", undefined, b), res = h("div", "t-res", "", b);
      function out(r) { res.className = "t-res " + (r.ok ? "ok" : "err"); res.textContent = r.msg || ""; }
      // si la app ya está conectada a este servidor (o has entrado como administrador), la dirección y el token salen de él:
      // puedes cambiar la dirección sin volver a pegar el token
      var TOK = "";
      fetch("/log/app/token", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) {
          if (!j || !j.token) return;
          TOK = j.token;
          if (!u.value && j.url) u.value = j.url;
          t.placeholder = "•••••• (el de este servidor)";
        }).catch(function () {});
      var sv = sbtn2(row, "Guardar y conectar", "pri", function () { res.className = "t-res"; res.textContent = "Guardando…"; appCall("saveServer", [u.value, t.value || TOK], out); });
      var ts = sbtn2(row, "Probar", "", function () { res.className = "t-res"; res.textContent = "Probando…"; appCall("testServer", [u.value, t.value || TOK], out); });
      sv.style.marginTop = ts.style.marginTop = "0";
      // ---- buscar el servidor en la red local y vincular sin copiar el token (app 4.7) ----
      if (APP.lanScan) {
        var lan = h("div", "t-lan", undefined, b);
        var lb = sbtn2(lan, "Buscar en mi red", "pri", function () { lanScan(lan, res, u, t); });
        lb.style.marginTop = "14px";
        if (!cfg.configured && !AUTOSCAN) { AUTOSCAN = true; sec0 = true; setTimeout(function () { lanScan(lan, res, u, t); }, 300); }
      }
    });
    section(acc, "bell", "Qué notificar", "Todo se guarda en el historial; aquí eliges qué suena", function (b) {
      (cfg.categories || []).forEach(function (c) {
        var r = h("div", "t-tg", undefined, b); h("div", "", c.label, r);
        var tg = h("button", "t-toggle" + (c.on ? " on" : ""), undefined, r); tg.type = "button"; tg.innerHTML = "<i></i>";
        tg.setAttribute("aria-label", c.label);
        tg.onclick = function () { c.on = !c.on; tg.classList.toggle("on", c.on); APP.setCategory(c.key, c.on); };
      });
    });
    section(acc, "horn", "Sonido y vibración", "Ajustes de las alertas en Android", function (b) {
      h("p", "", "Elige el sonido, la vibración y si las amenazas suenan aunque el móvil esté en silencio.", b);
      sbtn2(b, "Abrir ajustes de sonido de las alertas", "", function () { APP.openSound(); });
    });
    section(acc, "battery", "Funcionamiento en segundo plano", cfg.battery ? "Sin restricciones de batería" : "Con restricciones de batería", function (b) {
      h("p", "", "Para recibir avisos con la pantalla apagada, permite que SentryEye no sea restringido por el ahorro de batería. " +
        "La conexión con tu servidor está casi siempre en reposo y el coche no gasta batería extra porque nunca se le despierta.", b);
      var bb = sbtn2(b, cfg.battery ? "✓ Sin restricciones de batería" : "Permitir funcionar en segundo plano", cfg.battery ? "" : "pri", function () { APP.openBattery(); });
      bb.disabled = !!cfg.battery;
    });
    section(acc, "trash", "Historial", (cfg.events || 0) + " avisos guardados en este móvil", function (b) {
      h("p", "", "Borra todos los avisos de este móvil y del servidor.", b);
      sbtn2(b, "Borrar todo el historial", "red", askDeleteAll);
    });
    section(acc, "close", "Desvincular", "Dejar de recibir avisos en este móvil", function (b) {
      h("p", "", "Dejarás de recibir avisos en este móvil y se borra el historial local. LIVE seguirá abriéndose sin conexión.", b);
      sbtn2(b, "Desvincular este móvil", "red", function () {
        openSheet(function (box) {
          h("h3", "", "Desvincular este móvil", box); h("div", "sub", "Dejarás de recibir avisos. El historial local se borra.", box);
          var a = h("div", "t-btns", undefined, box);
          sbtn(a, "Desvincular", true, function () { closeSheet(); APP.unlink(); });
          sbtn(a, "Cancelar", false, closeSheet);
        });
      });
    });
    section(acc, "shield", "Acerca de", "SentryEye " + (cfg.version || ""), function (b) {
      h("p", "", "SentryEye " + (cfg.version || "") + " · web " + (cfg.web || "") + ". Tesla no indica qué cámara detecta una amenaza; " +
        "cuando el coche informa de una zona (puerta, ventanilla, maletero, asiento, tapa de carga) se muestra en el aviso. " +
        "Saber si hubo grabación es experimental.", b);
    });
    acc.querySelectorAll(".t-sec").forEach(function (n, i) { if (open[i] || (i === 0 && sec0)) n.classList.add("open"); });
    sec0 = false;
  }
  var AUTOSCAN = false, sec0 = false;
  function lanList(lan) { var l = lan.querySelector(".t-lanl"); if (!l) l = h("div", "t-lanl", undefined, lan); l.textContent = ""; return l; }
  function lanScan(lan, res, u, t) {
    res.className = "t-res"; res.textContent = "Buscando tu servidor SentryEye en esta wifi… (unos segundos)";
    var l = lanList(lan);
    appCall("lanScan", [], function (r) {
      var list = [];
      try { list = JSON.parse(r.msg || "[]"); } catch (e) { list = []; }
      if (!r.ok || !list.length) {
        res.className = "t-res err";
        res.textContent = "No se encontró ningún servidor en esta red. Comprueba que el móvil está en la wifi de casa (no en datos), " +
          "que el proyecto centryeye-server está en marcha en el Synology y que el puerto 8787 está publicado.";
        return;
      }
      res.className = "t-res ok"; res.textContent = list.length === 1 ? "Servidor encontrado: tócalo para vincular este móvil." :
        "Se han encontrado " + list.length + " servidores: toca el tuyo.";
      list.forEach(function (sv) {
        var it = h("button", "t-lani", undefined, l); it.type = "button";
        h("b", "", sv.name || "SentryEye", it);
        h("span", "", (sv.lan_url || "") + (sv.url ? " · " + sv.url : "") + (sv.version ? " · servidor " + sv.version : ""), it);
        it.onclick = function () { lanPair(sv, res, u, t); };
      });
      if (list.length === 1 && !lan._auto) { lan._auto = true; lanPair(list[0], res, u, t); }
    });
  }
  function lanPair(sv, res, u, t) {
    res.className = "t-res"; res.textContent = "Vinculando con " + (sv.name || "tu servidor") + "…";
    appCall("lanPair", [sv.lan_url], function (r) { lanResult(sv, r, res, u, t, 0); });
  }
  function lanResult(sv, r, res, u, t, tries) {
    var j = null;
    try { j = JSON.parse(r.msg || "{}"); } catch (e) { j = null; }
    if (!r.ok || !j) { res.className = "t-res err"; res.textContent = r.msg && !j ? r.msg : "El servidor no respondió."; return; }
    if (j.status === "pending") {
      res.className = "t-res"; res.textContent = (j.msg || "Esperando a que aceptes este móvil en el panel del servidor.") +
        " (se comprueba sola cada pocos segundos)";
      if (tries < 300) setTimeout(function () {
        appCall("lanPairStatus", [sv.lan_url, j.id], function (r2) { lanResult(sv, r2, res, u, t, tries + 1); });
      }, 3000);
      return;
    }
    if (j.status === "login") {
      // aceptado en el servidor: falta el usuario y la contraseña de un usuario del servidor
      res.className = "t-res"; res.textContent = j.msg || "Aceptado en el servidor. Escribe el usuario y la contraseña del servidor.";
      lanLogin(sv, j, res, u, t);
      return;
    }
    if (j.status === "linked") { res.className = "t-res"; res.textContent = j.msg; return; }
    if (j.status !== "ok" || !j.token) { res.className = "t-res err"; res.textContent = j.msg || "El servidor no ha aceptado este móvil."; return; }
    // vinculado: se prueba la dirección pública (funciona desde cualquier sitio); si no responde, se usa la de casa
    var pub = j.url || "", local = j.lan_url || sv.lan_url;
    function save(url, note) {
      u.value = url; t.value = "";
      appCall("saveServer", [url, j.token], function (r3) {
        res.className = "t-res " + (r3.ok ? "ok" : "err");
        res.textContent = (r3.msg || (r3.ok ? "Conectado." : "No se pudo guardar.")) + (r3.ok && note ? " " + note : "");
        if (r3.ok) setTimeout(function () {
          // entra ya con el usuario y la contraseña que acabas de escribir (enlace de un solo uso)
          if (j.login) location.replace(url.replace(/\/+$/, "") + j.login + "&next=" + encodeURIComponent("/log/screen#simple"));
          else location.replace("/log/screen#simple");
        }, 2000);
      });
    }
    if (!pub) { save(local, "Esta dirección solo funciona dentro de casa."); return; }
    res.className = "t-res"; res.textContent = "Vinculado. Comprobando la dirección pública " + pub + "…";
    appCall("testServer", [pub, j.token], function (r4) {
      if (r4.ok) save(pub, "");
      else save(local, "La dirección pública no respondió desde aquí: se usa la de casa (" + local + "), que solo funciona en tu wifi.");
    });
  }
  function lanLogin(sv, j, res, u, t) {
    if (!APP.lanLogin) { res.className = "t-res err"; res.textContent = "Actualiza la app SentryEye a la versión 4.8 o posterior."; return; }
    openSheet(function (box0) {
      var box = h("div", "t-login", undefined, box0);
      h("h3", "", "Usuario del servidor", box);
      h("div", "sub", "El servidor ha aceptado este móvil. Para terminar, escribe el usuario y la contraseña con los que entras " +
        "en SentryEye. El token se guardará solo en la app.", box);
      var f = h("form", "t-secb", undefined, box);
      h("label", "", "Usuario", f);
      var nu = h("input", "", undefined, f); nu.autocomplete = "username"; nu.autocapitalize = "off"; nu.spellcheck = false;
      h("label", "", "Contraseña", f);
      var np = h("input", "", undefined, f); np.type = "password"; np.autocomplete = "current-password";
      var er = h("div", "t-res err", "", f);
      var a = h("div", "t-btns", undefined, f);
      var go = sbtn(a, "Vincular este móvil", true, null); go.type = "submit";
      sbtn(a, "Cancelar", false, function () { closeSheet(); res.className = "t-res err"; res.textContent = "Vinculación sin terminar: vuelve a pulsar «Buscar en mi red» cuando quieras."; });
      f.onsubmit = function (ev) {
        ev.preventDefault();
        if (!nu.value || !np.value) { er.textContent = "Escribe el usuario y la contraseña."; return; }
        go.disabled = true; er.className = "t-res"; er.textContent = "Comprobando…";
        appCall("lanLogin", [sv.lan_url, j.id, nu.value.trim(), np.value], function (r) {
          go.disabled = false;
          var k = null;
          try { k = JSON.parse(r.msg || "{}"); } catch (e) { k = null; }
          if (!r.ok || !k) { er.className = "t-res err"; er.textContent = (r.msg && !k) ? r.msg : "El servidor no respondió."; return; }
          if (k.status === "login") { er.className = "t-res err"; er.textContent = k.error || "Usuario o contraseña incorrectos."; np.value = ""; np.focus(); return; }
          closeSheet();
          lanResult(sv, r, res, u, t, 0);
        });
      };
      setTimeout(function () { nu.focus(); }, 200);
    });
  }
  window.TE_appRefresh = function () { if (VIEW === "app") appSettings(); secUnread(); };

  // ---------- bucle ----------
  // OFF: sin conexión con el servidor; se muestran los últimos datos guardados (service worker o este navegador)
  var timer = null, fails = 0, OFF = !!window.TE_OFFLINE, SAVED = 0;
  function lsGet(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function goOffline(saved) {
    OFF = true; document.body.classList.add("off");
    var c = lsGet("te_live");
    if (!D && c && c.d) { SAVED = c.t; render(c.d); }
    else if (saved) SAVED = saved;
    else if (c && c.t && !SAVED) SAVED = c.t;
    txt("state", "Sin conexión con el servidor"); pill();
  }
  function poll() {
    clearTimeout(timer);
    fetch("/log/live.json" + location.search, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) {
        if (r.status === 401) { txt("upd", "Sesión caducada: vuelve a entrar"); throw new Error("401"); }
        var off = r.headers.get("X-TE-Offline") === "1", saved = +(r.headers.get("X-TE-Saved") || 0);
        return r.json().then(function (d) {
          if (off) { if (!d.error) { if (!D || saved > SAVED) { SAVED = saved; render(d); } } goOffline(SAVED); return; }
          fails = 0; OFF = false; document.body.classList.remove("off"); SAVED = 0;
          lsSet("te_live", { t: Date.now(), d: d }); render(d);
        });
      })
      .catch(function (e) { fails++; if (e.message !== "401" && (fails > 1 || !D)) goOffline(); })
      .then(function () { timer = setTimeout(poll, document.hidden ? 15000 : (OFF ? 8000 : 2000)); });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-ic]").forEach(function (n) { n.innerHTML = icon(n.getAttribute("data-ic")); });
    $("se-push-b").onclick = togglePush;
    initHist();
    if (IN_APP) appMenu();
    $("se-push-t").onclick = function () { postJSON("/log/push/test").then(function () { toast("Aviso de prueba enviado", "ok"); }).catch(function (e) { toast(e.message, "err"); }); };
    initPush();
    iosBanner();
    if (!IN_APP && $("se-diag")) { $("se-diag").hidden = false; $("se-diag").onclick = diagnose; }
    $("back").onclick = function () { document.body.classList.remove("detail"); if (location.hash) history.replaceState(null, "", location.pathname + location.search); };
    $("m-rec").onclick = function () { if (MAP) MAP.recenter(); };
    document.querySelectorAll("#per button").forEach(function (b) { b.onclick = function () { period(b.getAttribute("data-p")); }; });
    // Pantalla: la pantalla del coche se ve aquí mismo (iframe). «Personalizar el coche», debajo del coche, abre el panel
    window.addEventListener("message", function (e) {
      if (e.origin === location.origin && e.data === "se:carPanel") carPanel();
    });
    scrLoad();
    carLoad();
    $("m-zin").onclick = function () { if (MAP) MAP.zoom(1); };
    $("m-zout").onclick = function () { if (MAP) MAP.zoom(-1); };
    $("m-type").onclick = function () { if (MAP) MAP.type(); };
    $("m-near").onclick = function () {
      var n = $("near"), hide = !n.hidden;
      n.hidden = hide; $("m-near").classList.toggle("on", !hide); $("v-ubicacion").classList.toggle("nearon", !hide);
      if (!hide) nearby();
    };
    $("near-x").onclick = function () { $("near").hidden = true; $("m-near").classList.remove("on"); $("v-ubicacion").classList.remove("nearon"); };
    $("sheet").addEventListener("click", function (e) { if (e.target === $("sheet")) closeSheet(); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("sheet").hidden) closeSheet(); });
    window.addEventListener("hashchange", fromHash);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) poll(); });
    setInterval(pill, 1000);
    if (location.hash) fromHash(); else show("simple", false);
    poll();
    // los cargadores cercanos solo se buscan al pulsar su botón (el rayo del mapa)
    secUnread();
    setInterval(secUnread, 20000);
  });
})();
