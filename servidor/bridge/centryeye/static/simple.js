/* SentryEye · Pantalla simple: modo informativo, como la pantalla central del coche (solo en pantallas grandes: ordenador, iPad, tablets y plegables).
   Datos: /log/simple.json (no despierta el coche). El icono del coche, abajo a la izquierda, vuelve al menú principal. */
(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function h(tag, cls, txt, parent) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined && txt !== null) n.textContent = txt;
    if (parent) parent.appendChild(n);
    return n;
  }
  function has(v) { return v !== null && v !== undefined && v !== ""; }
  function num(v, d) { return Number(v).toLocaleString("es-ES", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }); }
  function hhmm(ts) { var d = ts ? new Date(ts * 1000) : new Date(); return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2); }
  function mmss(s) { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ":" + ("0" + s % 60).slice(-2); }

  // ---------- iconos (dibujos propios, sin logotipos de terceros) ----------
  var P = 'fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"';
  var IC = {
    tpms: '<svg viewBox="0 0 24 24" ' + P + '><path d="M7 4.5c-2.2 2-3.5 4.8-3.5 7.6 0 2.4.9 4.7 2.5 6.5M17 4.5c2.2 2 3.5 4.8 3.5 7.6 0 2.4-.9 4.7-2.5 6.5"/><path d="M6 19.5h12"/><path d="M12 7v6"/><circle cx="12" cy="16" r=".6" fill="currentColor"/></svg>',
    beam: '<svg viewBox="0 0 24 24" ' + P + '><path d="M10 6c-3 0-5 2.7-5 6s2 6 5 6c1.2 0 2-.6 2-1.6V7.6C12 6.6 11.2 6 10 6z"/><path d="M15 7h6M15 10.3h6M15 13.7h6M15 17h6"/></svg>',
    lights: '<svg viewBox="0 0 24 24" ' + P + '><path d="M10 6c-3 0-5 2.7-5 6s2 6 5 6c1.2 0 2-.6 2-1.6V7.6C12 6.6 11.2 6 10 6z"/><path d="M15 8l5-1.5M15 12h5M15 16l5 1.5"/></svg>',
    tl: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M10 4L2 12l8 8v-5h11V9H10z"/></svg>',
    tr: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M14 4l8 8-8 8v-5H3V9h11z"/></svg>',
    wheel: '<svg viewBox="0 0 24 24" ' + P + '><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.2"/><path d="M3.8 10.5h6M14.2 10.5h6M12 14.2v6.2"/></svg>',
    cruise: '<svg viewBox="0 0 24 24" ' + P + '><path d="M4.5 16a8 8 0 1 1 15 0"/><path d="M12 13l4-4"/><circle cx="12" cy="13.5" r="1.2" fill="currentColor"/></svg>',
    note: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M9 17.5a3 3 0 1 1-2-2.83V5l12-2v11.5a3 3 0 1 1-2-2.83V6.3l-8 1.4z"/></svg>',
    prev: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6 5h2v14H6zM20 5v14l-10-7z"/></svg>',
    next: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M16 5h2v14h-2zM4 5v14l10-7z"/></svg>',
    play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4.5v15l13-7.5z"/></svg>',
    pause: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6.5 4.5h4v15h-4zM13.5 4.5h4v15h-4z"/></svg>',
    heart: '<svg viewBox="0 0 24 24" ' + P + '><path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.4 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/></svg>',
    search: '<svg viewBox="0 0 24 24" ' + P + '><circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/></svg>',
    lock: '<svg viewBox="0 0 24 24" ' + P + '><rect x="5" y="10.5" width="14" height="10" rx="2.2"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/></svg>',
    unlock: '<svg viewBox="0 0 24 24" ' + P + '><rect x="5" y="10.5" width="14" height="10" rx="2.2"/><path d="M8 10.5V8a4 4 0 0 1 7.7-1.5"/></svg>',
    signal: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="3" y="15" width="3" height="5" rx=".8"/><rect x="8" y="12" width="3" height="8" rx=".8"/><rect x="13" y="8.5" width="3" height="11.5" rx=".8"/><rect x="18" y="5" width="3" height="15" rx=".8"/></svg>',
    signaloff: '<svg viewBox="0 0 24 24" fill="currentColor" opacity=".35"><rect x="3" y="15" width="3" height="5" rx=".8"/><rect x="8" y="12" width="3" height="8" rx=".8"/><rect x="13" y="8.5" width="3" height="11.5" rx=".8"/><rect x="18" y="5" width="3" height="15" rx=".8"/></svg>',
    person: '<svg viewBox="0 0 24 24" ' + P + '><circle cx="12" cy="8" r="3.6"/><path d="M5 20c.8-3.8 3.6-5.8 7-5.8s6.2 2 7 5.8"/></svg>',
    shield: '<svg viewBox="0 0 24 24" ' + P + '><path d="M12 3l7 3v5.5c0 4.4-3 8-7 9.5-4-1.5-7-5.1-7-9.5V6z"/></svg>',
    north: '<svg viewBox="0 0 24 24"><path d="M12 3l5 16-5-3.5L7 19z" fill="#e5383b"/></svg>',
    bolt: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M13 2L4 14h6l-1 8 9-12h-6z"/></svg>',
    layers: '<svg viewBox="0 0 24 24" ' + P + '><path d="M12 4l9 5-9 5-9-5z"/><path d="M3 14l9 5 9-5"/></svg>',
    target: '<svg viewBox="0 0 24 24" ' + P + '><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2" fill="currentColor"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>',
    arrowup: '<svg viewBox="0 0 48 48" fill="none" stroke="#fff" stroke-width="4.5" stroke-linecap="round" stroke-linejoin="round"><path d="M24 42V8M12 20L24 8l12 12"/></svg>',
    flag: '<svg viewBox="0 0 48 48" fill="none" stroke="#fff" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 42V7"/><path d="M12 8h22l-4 7 4 7H12"/></svg>',
    batt: '<svg viewBox="0 0 24 24" ' + P + '><rect x="3" y="7.5" width="16" height="9" rx="2"/><path d="M21.5 10.5v3"/></svg>',
    close: '<svg viewBox="0 0 24 24" ' + P + '><path d="M6 6l12 12M18 6L6 18"/></svg>',
    warn: '<svg viewBox="0 0 24 24" ' + P + '><path d="M12 3.5L2.5 20h19z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.2" r=".7" fill="currentColor"/></svg>',
    wrench: '<svg viewBox="0 0 24 24" ' + P + '><path d="M14.5 5.5a4 4 0 0 0 4.9 4.9L11 18.8a2 2 0 0 1-2.8-2.8L16.6 7.6"/><path d="M14.5 5.5l2.5 2.5"/></svg>',
    hazard: '<svg viewBox="0 0 24 24" ' + P + '><path d="M12 3.5L2.5 20h19z"/><path d="M12 9l-4.2 7.5h8.4z"/></svg>',
    update: '<svg viewBox="0 0 24 24" ' + P + '><path d="M12 4v11M7 10l5 5 5-5"/><path d="M5 19.5h14"/></svg>',
    // barra inferior
    car: '<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 29.5v-4.2c0-1.4.8-2.6 2.1-3.1l5.4-2.2 4.3-5.2c.8-1 2-1.6 3.3-1.6h8.6c1.4 0 2.7.6 3.5 1.7l3.8 5 3.1.9c1.6.5 2.6 1.9 2.6 3.5v5.2c0 .9-.7 1.5-1.5 1.5H39"/><path d="M15.5 31H32"/><circle cx="11.5" cy="31" r="3.8"/><circle cx="35.5" cy="31" r="3.8"/><path d="M14.5 20h22"/></svg>',
    defront: '<svg viewBox="0 0 24 24" ' + P + '><path d="M3.5 17c2.5-5 5.3-7.5 8.5-7.5s6 2.5 8.5 7.5"/><path d="M9 6.5c.6.6.6 1.4 0 2M12 5.5c.6.6.6 1.4 0 2M15 6.5c.6.6.6 1.4 0 2"/></svg>',
    derear: '<svg viewBox="0 0 24 24" ' + P + '><rect x="3.5" y="8" width="17" height="10" rx="2.5"/><path d="M9 4.5c.6.6.6 1.4 0 2M12 4c.6.6.6 1.4 0 2M15 4.5c.6.6.6 1.4 0 2M7 11h10M7 14h10"/></svg>',
    seat: '<svg viewBox="0 0 24 24" ' + P + '><path d="M8.5 3.5c-1 0-1.6.9-1.4 1.9l1.6 8.1c.2 1 1 1.5 2 1.5h6.8"/><path d="M8.6 14.5L7 20.5h11"/><path d="M12.5 6c.7.7.7 1.8 0 2.5M15 5c.7.7.7 1.8 0 2.5"/></svg>',
    fan: '<svg viewBox="0 0 24 24" ' + P + '><circle cx="12" cy="12" r="1.6"/><path d="M12 10.4c-1-3.5.4-6.4 3-6.4 2.2 0 2.6 3.2-1.4 6.6M13.6 12c3.5-1 6.4.4 6.4 3 0 2.2-3.2 2.6-6.6-1.4M12 13.6c1 3.5-.4 6.4-3 6.4-2.2 0-2.6-3.2 1.4-6.6M10.4 12c-3.5 1-6.4-.4-6.4-3 0-2.2 3.2-2.6 6.6 1.4"/></svg>',
    lt: '<svg viewBox="0 0 24 24" ' + P + '><path d="M15 5l-7 7 7 7"/></svg>',
    gt: '<svg viewBox="0 0 24 24" ' + P + '><path d="M9 5l7 7-7 7"/></svg>',
    phone: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6.6 3.5l2.6-.5 1.6 4.2-1.9 1.4a11 11 0 0 0 6.5 6.5l1.4-1.9 4.2 1.6-.5 2.6c-.2 1-1 1.6-2 1.6C10.2 19 5 13.8 5 5.5c0-1 .6-1.8 1.6-2z"/></svg>',
    camera: '<svg viewBox="0 0 24 24" ' + P + '><rect x="3" y="7" width="13" height="10" rx="2"/><path d="M16 10.5l5-3v9l-5-3"/></svg>',
    vol: '<svg viewBox="0 0 24 24" ' + P + '><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4.5 4.5 0 0 1 0 6M18 6.5a8 8 0 0 1 0 11"/></svg>',
    mute: '<svg viewBox="0 0 24 24" ' + P + '><path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/></svg>',
    auto: '<svg viewBox="0 0 24 24" ' + P + '><path d="M4 18L9.5 6h1L16 18M6.2 13.5h7.6"/><path d="M18 8v3M16.5 9.5h3"/></svg>',
  };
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

  // ---------- solo en pantallas grandes: ordenador, iPad, tablets y móviles plegables abiertos ----------
  // Se decide por el tamaño de la pantalla (lado corto de 600 px o más), no por el tipo de aparato: en un iPhone o un
  // Android normal no cabe; en un iPad, una tablet o un plegable abierto (Galaxy Fold, Pixel Fold, Surface Duo…) sí.
  function bigScreen() {
    var s = window.screen || {}, a = Math.min(s.width || 0, s.height || 0), b = Math.min(window.innerWidth, window.innerHeight);
    return Math.max(a, b) >= 600;
  }
  // la app nativa abre esta pantalla en el móvil cuando el coche está en marcha (botón «Live»): versión para el teléfono
  // dentro de la opción «Pantalla» del menú principal (iframe): en el móvil, versión de teléfono
  var embed = /[?&]embed=1/.test(location.search) && window.parent !== window;
  if (embed) document.body.classList.add("sx-embed");
  var inApp = /[?&]app=1/.test(location.search) || (embed && !bigScreen());
  if (inApp) document.body.classList.add("sx-phone");
  var isPhone = !inApp && !bigScreen();
  if (isPhone) {
    var o = h("div", "", undefined, h("div", "sx-only", undefined, document.body));
    h("b", "", "Solo en pantallas grandes", o);
    h("p", "", "Esta pantalla está pensada para el ordenador, el iPad, las tablets y los móviles plegables abiertos. En el móvil usa el menú principal.", o);
    var a = h("a", "", "Volver al menú principal", o); a.href = "/log/screen";
    return;
  }

  // ---------- estructura ----------
  var root = h("div", "sx-root", undefined, document.body);
  var left = h("section", "sx-left", undefined, root);
  var right = h("section", "sx-right", undefined, root);
  var dock = h("footer", "sx-dock", undefined, root);
  var pops = h("div", "sx-pops", undefined, document.body);
  pops.hidden = true;

  left.innerHTML =
    '<div class="sx-top"><span class="sx-turn l" id="sx-turn-l">' + IC.tl + '</span><div class="sx-tells" id="sx-tells"></div>' +
    '<span class="sx-turn r" id="sx-turn-r">' + IC.tr + '</span><div class="sx-batt" id="sx-batt" role="button" tabindex="0" title="Pulsa para ver % o km restantes"><span class="sx-battic" id="sx-battic"><i></i></span><span id="sx-soc">--%</span></div></div>' +
    '<div class="sx-gears" id="sx-gears"><span>P</span><span>R</span><span>N</span><span>D</span></div>' +
    '<div class="sx-speedrow"><div class="sx-cruise off" id="sx-cruise">' + IC.cruise.replace("<svg", '<svg width="24" height="24"') +
    '<span class="sx-cv" id="sx-cv">--</span><span class="pm"><span>−</span><span>+</span></span></div>' +
    '<div class="sx-speed"><b id="sx-speed">0</b><span>KM/H</span></div><div class="sx-limit" id="sx-limit" hidden></div></div>' +
    '<div class="sx-power"><i id="sx-pow"></i></div><div class="sx-range" id="sx-range"></div>' +
    '<div class="sx-lanes" id="sx-lanes"><video class="sx-video" id="sx-video" src="/static/drive.mp4?v=1" muted loop playsinline preload="auto"></video>' +
    '<img class="sx-carimg" id="sx-car" alt="Tu coche"></div>' +
    '<button class="sx-custom" id="sx-custom" type="button" hidden>Personalizar el coche</button>' +
    '<div class="sx-tires" id="sx-tires"><b data-t="0"></b><b data-t="1"></b>' +
    '<b data-t="2"></b><b data-t="3"></b></div>' +
    '<div class="sx-lefticons" id="sx-licons"></div><div class="sx-dots"><i class="on"></i><i></i><i></i></div>' +
    '';

  right.innerHTML =
    '<div id="sx-map"></div>' +
    '<div class="sx-status"><span id="sx-lock">' + IC.lock + '</span><span class="user">' + IC.person + '<span id="sx-user"></span></span>' +
    '<span id="sx-alert"></span><span class="sp"></span><span class="sx-logo"><img src="/static/icon.png" alt="">SentryEye</span><span class="sp"></span>' +
    '<span id="sx-sentry"></span><span id="sx-sig">' + IC.signal + '</span><span id="sx-clock"></span><span class="muted" id="sx-out"></span></div>' +
    '<div class="sx-nav" id="sx-nav" hidden><div class="sx-navh"><span id="sx-navic">' + IC.arrowup + '</span><div style="min-width:0"><b id="sx-navkm"></b>' +
    '<span id="sx-navdest"></span></div></div><div class="sx-navf"><span class="mu" id="sx-navvia">Ruta más rápida</span><span id="sx-navdelay"></span></div></div>' +
    '<div class="sx-mapctl"><button type="button" id="sx-north" title="Norte arriba">' + IC.north + '</button>' +
    '<div class="grp"><button type="button" id="sx-zin" aria-label="Acercar">+</button><button type="button" id="sx-zout" aria-label="Alejar">−</button></div>' +
    '<button type="button" id="sx-chg" title="Supercargadores cercanos">' + IC.bolt + '</button>' +
    '<button type="button" id="sx-lay" title="Cambiar el mapa (mapa / satélite)">' + IC.layers + '</button>' +
    '<button type="button" id="sx-ctr" title="Centrar en el coche">' + IC.target + '</button></div>' +
    '<div class="sx-trip" id="sx-trip" hidden></div><div class="sx-park" id="sx-park" hidden></div>';

  // barra inferior: solo el coche, que vuelve al menú principal
  dock.innerHTML =
    '<button type="button" class="it back" id="sx-back" title="Volver al menú principal" aria-label="Volver al menú principal"><span class="carmask"></span></button>' +
    '<span class="sp"></span><button type="button" class="it fs" id="sx-fs" title="Pantalla completa" aria-label="Pantalla completa"></button>';
  var FS_ON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';
  var FS_OFF = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/></svg>';
  function isFs() { return !!(document.fullscreenElement || document.webkitFullscreenElement); }
  function fsIcon() { var b = $("sx-fs"); b.innerHTML = isFs() ? FS_OFF : FS_ON; b.title = isFs() ? "Salir de pantalla completa" : "Pantalla completa"; }
  fsIcon();
  $("sx-fs").onclick = function () {
    var d = document.documentElement;
    if (isFs()) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    else (d.requestFullscreen || d.webkitRequestFullscreen).call(d);
  };
  document.addEventListener("fullscreenchange", fsIcon);
  document.addEventListener("webkitfullscreenchange", fsIcon);

  if (embed) {
    // ya estamos dentro del menú principal: sin «volver»; la personalización, debajo del coche
    $("sx-back").hidden = true;
    var cb = $("sx-custom"); cb.hidden = false;
    cb.onclick = function () { window.parent.postMessage("se:carPanel", location.origin); };
    window.addEventListener("message", function (e) {
      if (e.origin === location.origin && e.data === "se:car") { carKey = ""; try { localStorage.removeItem("ce_car"); } catch (x) {} load(); }
    });
  } else {
    $("sx-back").onclick = function () { location.href = "/log/screen"; };
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" || e.key === "Backspace") location.href = "/log/screen"; });
  }

  // ---------- coche: el mismo de la pantalla principal (modelo y color de Personalización) ----------
  function carSrc(st) {
    return st && st.images && st.images[st.model] ? "/log/car/image/" + st.model + "?v=" + st.images[st.model] : "/static/car_s.webp?v=1";
  }
  var carKey = "";
  function paintCar(st) {
    st = st || { model: "s", color: "", images: {} };
    var k = JSON.stringify(st);
    if (k === carKey) return;
    carKey = k;
    var el = $("sx-car"), img = new Image();
    img.onload = function () {
      if (!st.color) { el.src = img.src; return; }
      recolor(img, st.color, function (url) { el.src = url || img.src; });
    };
    img.onerror = function () { el.src = "/static/car_s.webp?v=1"; };
    img.src = carSrc(st);
  }

  // ---------- en marcha: vídeo del coche; va más rápido cuanto mayor es la velocidad ----------
  var vid = $("sx-video");
  function videoSpeed(going, kmh) {
    if (!going || kmh < 1) { if (!vid.paused) vid.pause(); return; }
    vid.playbackRate = Math.max(.35, Math.min(2.5, kmh / 50));
    if (vid.paused) { var pr = vid.play(); if (pr && pr.catch) pr.catch(function () {}); }
  }

  // batería: % o km restantes (se recuerda)
  var battKm = false;
  try { battKm = localStorage.getItem("ce_sx_batt") === "km"; } catch (e) {}
  function battToggle() {
    battKm = !battKm;
    try { localStorage.setItem("ce_sx_batt", battKm ? "km" : "pct"); } catch (e) {}
    if (D) render();
  }
  $("sx-batt").onclick = battToggle;
  $("sx-batt").onkeydown = function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); battToggle(); } };
  try { paintCar(JSON.parse(localStorage.getItem("ce_car") || "null")); } catch (e) { paintCar(null); }

  // ---------- mapa: el mismo que se eligió en Ubicación ----------
  var gtpl = document.body.getAttribute("data-tiles") || "";
  var GATTR = "Datos del mapa © Google";
  var layer = "m,traffic";
  try { if (localStorage.getItem("ce_map_layer") === "y") layer = "y"; } catch (e) {}
  function turl() { return gtpl ? gtpl.replace("{lyrs}", layer) : "https://tile.openstreetmap.org/{z}/{x}/{y}.png"; }
  var map = TE.map($("sx-map"), { live: true, markers: [], tileUrl: turl(), maxZ: gtpl ? 20 : 18,
    attr: gtpl ? GATTR : "© OpenStreetMap", arrowScale: 1.6 });
  map.zoomTo(16);
  $("sx-lay").classList.toggle("on", layer === "y");
  if (layer === "y") document.documentElement.style.setProperty("--sx-map-filter", "none");
  $("sx-zin").onclick = function () { map.zoomBy(1); };
  $("sx-zout").onclick = function () { map.zoomBy(-1); };
  $("sx-north").onclick = function () { follow = true; draw(true); };
  $("sx-ctr").onclick = function () { follow = true; fitted = false; map.recenter(); map.zoomTo(16); draw(true); };
  $("sx-lay").onclick = function () {
    if (!gtpl) return;
    layer = layer === "y" ? "m,traffic" : "y";
    try { localStorage.setItem("ce_map_layer", layer); } catch (e) {}
    document.documentElement.style.setProperty("--sx-map-filter", layer === "y" ? "none" : "");
    if (layer !== "y") document.documentElement.style.removeProperty("--sx-map-filter");
    map.setTiles(turl(), GATTR);
    $("sx-lay").classList.toggle("on", layer === "y");
  };
  var showChg = false;
  try { showChg = localStorage.getItem("ce_sx_chg") === "1"; } catch (e) {}
  $("sx-chg").classList.toggle("on", showChg);
  $("sx-chg").onclick = function () {
    showChg = !showChg;
    try { localStorage.setItem("ce_sx_chg", showChg ? "1" : "0"); } catch (e) {}
    $("sx-chg").classList.toggle("on", showChg);
    draw(false);
  };

  var D = null, follow = true, fitted = false, routeKey = "";
  function draw(force) {
    if (!D) return;
    var L = D.live || {}, S = D.s || {}, m = [];
    if (showChg) (D.chargers || []).forEach(function (c) { m.push({ lat: c.lat, lon: c.lon, bolt: true, r: 10, title: (c.name || "Supercargador") + (has(c.km) ? " · " + num(c.km, 1) + " km" : "") }); });
    var nav = S.nav, route = nav && nav.route && nav.route.length > 1 ? nav.route : [];
    if (nav && has(nav.lat)) m.push({ lat: nav.lat, lon: nav.lon, r: 8, color: "#e5383b", title: nav.dest });
    if (has(L.lat)) m.push({ lat: L.lat, lon: L.lon, kind: "car", heading: L.heading || 0 });
    var rk = route.length ? route[0].join() + route.length : "";
    if (rk !== routeKey && route.length && !fitted) {
      routeKey = rk; fitted = true;
      map.update({ markers: m, route: route }, { refit: true });   // ruta nueva: se ve entera y luego sigue al coche
      return;
    }
    if (!route.length) { routeKey = ""; fitted = false; }
    map.update({ markers: m, route: route }, has(L.lat) && follow ? { follow: [L.lat, L.lon], force: !!force } : null);
  }

  // ---------- avisos arriba (como el coche) ----------
  var POP_IC = { tpms: IC.tpms, service: IC.wrench, fcw: IC.warn, maint: IC.wrench, sentry: IC.shield, hazards: IC.hazard, update: IC.update };
  var closed = {};
  try { closed = JSON.parse(localStorage.getItem("ce_sx_closed") || "{}"); } catch (e) {}
  var lastWarn = [];
  function warnKey(w) { return w.kind + "|" + w.title + "|" + w.detail; }
  function saveClosed() { try { localStorage.setItem("ce_sx_closed", JSON.stringify(closed)); } catch (e) {} }
  var TRI = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">' +
    '<path d="M12 3.5L2.5 20h19z"/><path d="M12 10v4.5"/><circle cx="12" cy="17.2" r=".8" fill="currentColor"/></svg>';
  function renderPops(list) {
    lastWarn = list;
    // las que ya no están se olvidan: si vuelven, se avisan otra vez
    var now = {}; list.forEach(function (w) { now[warnKey(w)] = 1; });
    Object.keys(closed).forEach(function (k) { if (!now[k]) { delete closed[k]; saveClosed(); } });
    var open = list.filter(function (w) { return !closed[warnKey(w)]; });
    var al = $("sx-alert"); al.textContent = "";
    if (open.length) {
      var b = h("button", "sx-tri", undefined, al); b.type = "button";
      b.innerHTML = TRI + (open.length > 1 ? "<em>" + open.length + "</em>" : "");
      b.title = "Avisos del coche"; b.setAttribute("aria-label", "Ver avisos del coche (" + open.length + ")");
      b.onclick = function (e) { e.stopPropagation(); pops.hidden = !pops.hidden; if (!pops.hidden) drawPops(); };
    } else pops.hidden = true;
    if (!pops.hidden) drawPops();
  }
  function drawPops() {
    var open = lastWarn.filter(function (w) { return !closed[warnKey(w)]; });
    pops.textContent = "";
    if (!open.length) { pops.hidden = true; return; }
    var hd = h("div", "sx-pophd", undefined, pops);
    h("b", "", "Avisos del coche", hd);
    var all = h("button", "", "Borrar todos", hd); all.type = "button";
    all.onclick = function (e) { e.stopPropagation(); open.forEach(function (w) { closed[warnKey(w)] = 1; }); saveClosed(); renderPops(lastWarn); };
    open.forEach(function (w) {
      var p = h("div", "sx-pop s" + (w.sev || 0), undefined, pops);
      var ic = h("span", "ic", undefined, p); ic.innerHTML = POP_IC[w.kind] || IC.warn;
      var t = h("div", "", undefined, p); h("b", "", w.title, t); if (w.detail) h("span", "", w.detail, t);
      var x = h("button", "", undefined, p); x.type = "button"; x.innerHTML = IC.close; x.setAttribute("aria-label", "Borrar aviso");
      x.title = "Borrar";
      x.onclick = function (e) { e.stopPropagation(); closed[warnKey(w)] = 1; saveClosed(); renderPops(lastWarn); };
    });
  }
  document.addEventListener("click", function (e) { if (!pops.hidden && !pops.contains(e.target)) pops.hidden = true; });

  // ---------- pinta todo ----------
  function gearOf(g) { g = String(g || "").replace(/^ShiftState/i, "").toUpperCase(); return /^[PRND]$/.test(g) ? g : "P"; }

  function render() {
    var L = D.live || {}, S = D.s || {}, C = L.climate || {};
    var drv = !!L.driving, g = gearOf(L.gear), spd = drv ? Math.round(L.speed || 0) : 0;
    var going = g !== "P" && (drv || spd > 0);
    root.classList.toggle("drive", going);              // en marcha: vista trasera con carriles; en P: el coche de la pantalla principal
    videoSpeed(going, spd);
    // presiones de los neumáticos (bar): amarillo si es baja, rojo si es muy baja
    var tp = L.tpms || [];
    $("sx-tires").querySelectorAll("b").forEach(function (el) {
      var v = tp[+el.getAttribute("data-t")];
      el.textContent = has(v) ? Number(v).toFixed(1) + " bar" : "-- bar";
      el.className = !has(v) ? "na" : v < 2.0 ? "bad" : v < 2.5 ? "low" : "";
    });
    // marchas, velocidad, batería
    $("sx-gears").querySelectorAll("span").forEach(function (s) {
      var on = s.textContent === g; s.innerHTML = on ? "<b>" + g + "</b>" : s.textContent; });
    $("sx-speed").textContent = spd;
    var soc = has(L.soc) ? Math.round(L.soc) : null;
    $("sx-soc").textContent = battKm ? (has(L.range) ? num(L.range, 0) + " km" : "-- km") : (soc === null ? "--%" : soc + "%");
    var bi = $("sx-battic"); bi.querySelector("i").style.width = (soc || 0) + "%";
    bi.classList.toggle("low", soc !== null && soc <= 15); bi.classList.toggle("chg", !!L.charging);
    var rg = [];
    if (has(L.range)) rg.push(num(L.range, 0) + " km (" + (L.range_kind || "nominal") + ")");
    if (L.charging && L.charge && has(L.charge.power)) rg.push("cargando a " + num(L.charge.power, 0) + " kW");
    else if (drv && has(L.power)) rg.push(num(L.power, 0) + " kW");
    $("sx-range").textContent = rg.join(" · ");
    var pw = drv && has(L.power) ? L.power : 0, pi = $("sx-pow");
    var frac = Math.max(-1, Math.min(1, pw / (pw < 0 ? 60 : 200)));
    pi.className = pw < 0 ? "regen" : ""; pi.style.left = (frac < 0 ? 50 + frac * 50 : 50) + "%"; pi.style.width = Math.abs(frac) * 50 + "%";
    // control de crucero y límite
    var cr = $("sx-cruise");
    cr.classList.toggle("on", !!S.cruise); cr.classList.toggle("off", !S.cruise);
    $("sx-cv").textContent = S.cruise ? S.cruise : "--";
    var lim = $("sx-limit"); lim.hidden = !S.limit; lim.textContent = S.limit || "";
    // testigos
    var tl = $("sx-tells"); tl.textContent = "";
    function tell(svg, cls, title) { var s = h("span", "sx-tell " + cls, undefined, tl); s.innerHTML = svg; s.title = title; }
    $("sx-turn-l").classList.toggle("on", S.turn === "left" || S.turn === "both" || !!L.hazards);
    $("sx-turn-r").classList.toggle("on", S.turn === "right" || S.turn === "both" || !!L.hazards);
    var tp = (S.warnings || []).filter(function (w) { return w.kind === "tpms"; })[0];
    if (tp) tell(IC.tpms, "tpms" + (tp.sev >= 2 ? " hard" : ""), tp.title);
    if (S.high_beams) tell(IC.beam, "beam", "Luces largas");
    if (L.hazards) tell(IC.hazard, "haz", "Luces de emergencia");
    // iconos bajo el coche
    var li = $("sx-licons"); li.innerHTML = "";
    [[IC.wheel, !!S.cruise, "Asistencia"], [IC.lock, !!L.locked, L.locked ? "Cerrado" : "Abierto"], [IC.shield, !!L.sentry, "Centinela"]].forEach(function (x) {
      var s = h("span", x[1] ? "on" : "", undefined, li); s.innerHTML = x[0]; s.title = x[2]; });
    if (D.car) paintCar(D.car);
    // barra de estado
    $("sx-lock").innerHTML = L.locked === false ? IC.unlock : IC.lock;
    $("sx-lock").title = L.locked === false ? "Abierto" : "Cerrado";
    $("sx-sig").innerHTML = L.online ? IC.signal : IC.signaloff;
    $("sx-sig").title = L.online ? "Coche conectado" : "Coche dormido o sin conexión";
    $("sx-sentry").innerHTML = L.sentry ? '<span style="color:#e5383b" title="Modo Centinela activado">' + IC.shield + "</span>" : "";
    $("sx-out").textContent = has(L.outside) ? num(L.outside, 0) + " °C" : "";
    renderPops(S.warnings || []);
    // navegación
    var N = S.nav;
    $("sx-nav").hidden = !N;
    $("sx-trip").hidden = !N;
    $("sx-park").hidden = !!N;
    if (N) {
      $("sx-navkm").textContent = has(N.km) ? (N.km < 1 ? num(N.km * 1000, 0) + " m" : num(N.km, N.km < 10 ? 1 : 0) + " km") : "En ruta";
      $("sx-navdest").textContent = "Hacia " + (N.dest || "el destino");
      $("sx-navic").innerHTML = has(N.km) && N.km < 0.3 ? IC.flag : IC.arrowup;
      var dl = $("sx-navdelay");
      if (N.delay && N.delay >= 1) { dl.className = "late"; dl.textContent = "+" + Math.round(N.delay) + " min por tráfico"; }
      else { dl.className = "mu"; dl.textContent = "Tráfico fluido"; }
      var t = $("sx-trip"); t.innerHTML = "";
      function cell(v, l) { var d = h("div", "", undefined, t); h("b", "", v, d); h("span", "", l, d); }
      if (N.eta) cell(hhmm(N.eta), "LLEGADA");
      if (has(N.min)) cell(N.min >= 60 ? Math.floor(N.min / 60) + " h " + Math.round(N.min % 60) + " min" : Math.round(N.min) + " min", "TIEMPO");
      if (has(N.km)) cell(num(N.km, N.km < 10 ? 1 : 0) + " km", "DISTANCIA");
      if (has(N.soc)) cell(Math.round(N.soc) + " %", "BATERÍA AL LLEGAR");
    } else {
      var pk = $("sx-park"); pk.textContent = "";
      var where = L.place || (has(L.lat) ? num(L.lat, 4) + ", " + num(L.lon, 4) : "Sin ubicación");
      h("b", "", drv ? "Conduciendo" : L.charging ? "Cargando" : "Aparcado", pk);
      pk.appendChild(document.createTextNode(" · " + where));
    }
    draw(false);
  }

  function tick() {
    var d = new Date();
    $("sx-clock").textContent = hhmm();
  }
  tick(); setInterval(tick, 10000);

  // usuario (pie de la barra de estado)
  fetch("/log/me.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) { return r.json(); })
    .then(function (j) { $("sx-user").textContent = (j && (j.user || j.name)) || ""; }).catch(function () {});

  var fails = 0, offNote = null;
  function load() {
    fetch("/log/simple.json", { credentials: "same-origin", cache: "no-store" }).then(function (r) {
      if (r.status === 401) { location.href = "/login"; throw new Error("login"); }
      return r.json();
    }).then(function (j) {
      fails = 0; if (offNote) { offNote.remove(); offNote = null; }
      D = j; render();
      setTimeout(load, D.live && D.live.driving ? 2000 : 5000);
    }).catch(function (e) {
      if (e && e.message === "login") return;
      fails++;
      if (fails > 1 && !offNote) offNote = h("div", "sx-offline", "Sin conexión con el servidor · reintentando…", right);
      setTimeout(load, Math.min(30000, 3000 * fails));
    });
  }
  // se arrastra el mapa: deja de seguir al coche hasta pulsar «centrar»
  $("sx-map").addEventListener("pointerdown", function () { follow = false; });
  load();
})();
