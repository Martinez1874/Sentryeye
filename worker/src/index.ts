export interface Env {
  DB: D1Database;
  TESLA_CLIENT_ID: string;
  TESLA_CLIENT_SECRET: string;
  TESLA_REDIRECT_URI: string;
  TESLA_AUDIENCE: string;
  CENTRYALERT_ENCRYPTION_KEY: string;
  /** PEM (secp256r1) public key served at /.well-known/appspecific/com.tesla.3p.public-key.pem */
  TESLA_PUBLIC_KEY_PEM?: string;
  /** Secret used only by the owner to call /admin/* endpoints. */
  ADMIN_TOKEN?: string;
  /** Shared secret between this Worker and the telemetry bridge running on the owner's server. */
  BRIDGE_SECRET?: string;
  /** Firebase service-account JSON (secret) used to send push notifications through FCM HTTP v1. */
  FCM_SERVICE_ACCOUNT?: string;
  /** Internal web panel (/panel) credentials (secrets). */
  PANEL_USER?: string;
  PANEL_PASSWORD?: string;
}

interface ExecCtx { waitUntil(promise: Promise<unknown>): void }

const TESLA_AUTHORIZE = "https://auth.tesla.com/oauth2/v3/authorize";
const TESLA_TOKEN = "https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token";
const APP_CALLBACK = "sentryalert://oauth/callback";
// Location is not used by the app, so it is not requested.
const SCOPES = "openid offline_access vehicle_device_data";
const PUBLIC_KEY_PATH = "/.well-known/appspecific/com.tesla.3p.public-key.pem";
const VEHICLE_DATA_ENDPOINTS = "charge_state;climate_state;drive_state;vehicle_state;vehicle_config";
// While the car is parked and idle we avoid live calls for this long so it can fall asleep.
const IDLE_LIVE_INTERVAL_S = 25 * 60;
const MILES_TO_KM = 1.609344;

class TeslaError extends Error {
  constructor(public code: string, public status: number, public detail?: unknown) {
    super(code);
  }
}

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function html(title: string, message: string, status = 200): Response {
  const safeTitle = title.replace(/[&<>"]/g, "");
  const safeMessage = message.replace(/[&<>"]/g, "");
  return new Response(`<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${safeTitle}</title><body style="font:16px system-ui;max-width:640px;margin:12vh auto;padding:24px;background:#0b0c0e;color:#f2f2f2"><h1>${safeTitle}</h1><p>${safeMessage}</p></body></html>`, {
    status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

function appReturnPage(result: "success" | "error", reason = ""): Response {
  const safeReason = reason.replace(/[^a-z0-9_]/gi, "").slice(0, 60);
  const target = `${APP_CALLBACK}?result=${result}${safeReason ? `&reason=${safeReason}` : ""}`;
  const heading = result === "success" ? "SentryAlert conectado" : "No se pudo conectar Tesla";
  const message = result === "success"
    ? "La autorización se ha guardado. Volviendo a SentryAlert…"
    : `La autorización no se ha completado${safeReason ? ` (${safeReason})` : ""}. Vuelve a SentryAlert e inténtalo de nuevo.`;
  return new Response(`<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${heading}</title><body style="font:16px system-ui;max-width:640px;margin:12vh auto;padding:24px;background:#0b0c0e;color:#f2f2f2"><h1>${heading}</h1><p>${message}</p><a href="${target}" style="display:inline-block;padding:14px 20px;background:#e82127;color:white;border-radius:10px;text-decoration:none">Abrir SentryAlert</a><script>window.location.href="${target}";</script></body></html>`, {
    status: 200, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

function randomToken(bytes = 32): string {
  const data = crypto.getRandomValues(new Uint8Array(bytes));
  return btoa(String.fromCharCode(...data)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function decodeBase64(value: string): Uint8Array {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(normalized + "=".repeat((4 - normalized.length % 4) % 4));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

async function aesKey(env: Env, usage: KeyUsage): Promise<CryptoKey> {
  const rawKey = decodeBase64(env.CENTRYALERT_ENCRYPTION_KEY);
  if (rawKey.byteLength !== 32) throw new Error("Encryption key must decode to 32 bytes");
  return crypto.subtle.importKey("raw", rawKey.buffer as ArrayBuffer, "AES-GCM", false, [usage]);
}

async function encryptJson(env: Env, ownerId: string, value: unknown): Promise<string> {
  const key = await aesKey(env, "encrypt");
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const plaintext = new TextEncoder().encode(JSON.stringify(value));
  const ciphertext = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: new TextEncoder().encode(ownerId) },
    key,
    plaintext,
  );
  const combined = new Uint8Array(iv.length + ciphertext.byteLength);
  combined.set(iv);
  combined.set(new Uint8Array(ciphertext), iv.length);
  let binary = "";
  for (const byte of combined) binary += String.fromCharCode(byte);
  return btoa(binary);
}

async function decryptJson<T>(env: Env, ownerId: string, encoded: string): Promise<T> {
  const key = await aesKey(env, "decrypt");
  const combined = decodeBase64(encoded);
  const plaintext = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv: combined.slice(0, 12).buffer as ArrayBuffer, additionalData: new TextEncoder().encode(ownerId) },
    key,
    combined.slice(12).buffer as ArrayBuffer,
  );
  return JSON.parse(new TextDecoder().decode(plaintext)) as T;
}

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
}

function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function authenticateDevice(request: Request, env: Env): Promise<string | null> {
  const header = request.headers.get("authorization") || "";
  const match = /^Bearer ([A-Za-z0-9_-]{40,})$/.exec(header);
  if (!match) return null;
  const tokenHash = await sha256Hex(match[1]);
  const device = await env.DB.prepare(
    "SELECT device_id FROM sentry_devices WHERE token_hash = ? AND revoked_at IS NULL",
  ).bind(tokenHash).first<{ device_id: string }>();
  return device?.device_id ?? null;
}

function isAdmin(request: Request, env: Env): boolean {
  if (!env.ADMIN_TOKEN || env.ADMIN_TOKEN.length < 24) return false;
  const header = request.headers.get("authorization") || "";
  const match = /^Bearer (.+)$/.exec(header);
  return !!match && timingSafeEqual(match[1], env.ADMIN_TOKEN);
}

async function registerDevice(env: Env): Promise<Response> {
  const deviceId = crypto.randomUUID();
  const deviceToken = randomToken(48);
  const tokenHash = await sha256Hex(deviceToken);
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare(
    "INSERT INTO sentry_devices (device_id, token_hash, created_at, revoked_at) VALUES (?, ?, ?, NULL)",
  ).bind(deviceId, tokenHash, now).run();
  return json({ device_id: deviceId, device_token: deviceToken }, 201);
}

async function handleStart(request: Request, env: Env): Promise<Response> {
  const ownerId = await authenticateDevice(request, env);
  if (!ownerId) return json({ error: "device_auth_required" }, 401);
  const state = randomToken();
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare("DELETE FROM sentry_oauth_states WHERE expires_at <= ?").bind(now).run();
  await env.DB.prepare(
    "INSERT INTO sentry_oauth_states (state, owner_id, expires_at) VALUES (?, ?, ?)",
  ).bind(state, ownerId, now + 600).run();

  const url = new URL(TESLA_AUTHORIZE);
  url.searchParams.set("response_type", "code");
  url.searchParams.set("client_id", env.TESLA_CLIENT_ID);
  url.searchParams.set("redirect_uri", env.TESLA_REDIRECT_URI);
  url.searchParams.set("scope", SCOPES);
  url.searchParams.set("state", state);
  url.searchParams.set("locale", "es-ES");
  url.searchParams.set("prompt_missing_scopes", "true");
  return Response.redirect(url.toString(), 302);
}

type TokenSet = {
  access_token: string;
  refresh_token?: string;
  expires_in?: number;
  [key: string]: unknown;
};

async function saveTokens(env: Env, ownerId: string, tokens: TokenSet): Promise<void> {
  const now = Math.floor(Date.now() / 1000);
  const expiresIn = typeof tokens.expires_in === "number" ? tokens.expires_in : 3600;
  const encrypted = await encryptJson(env, ownerId, tokens);
  await env.DB.prepare(
    `INSERT INTO sentry_tesla_credentials (owner_id, tokens_encrypted, access_expires_at, updated_at)
     VALUES (?, ?, ?, ?)
     ON CONFLICT(owner_id) DO UPDATE SET
       tokens_encrypted = excluded.tokens_encrypted,
       access_expires_at = excluded.access_expires_at,
       updated_at = excluded.updated_at`,
  ).bind(ownerId, encrypted, now + expiresIn, now).run();
}

async function handleCallback(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const providerError = url.searchParams.get("error");
  if (providerError) return appReturnPage("error", providerError);

  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state");
  if (!code || !state) return html("Respuesta incompleta", "Falta el código o el parámetro de seguridad de Tesla.", 400);

  const now = Math.floor(Date.now() / 1000);
  const session = await env.DB.prepare(
    "DELETE FROM sentry_oauth_states WHERE state = ? AND expires_at > ? RETURNING owner_id",
  ).bind(state, now).first<{ owner_id: string }>();
  if (!session?.owner_id) return html("Sesión no válida", "El enlace ha caducado o ya se ha utilizado. Inicia la conexión de nuevo.", 400);

  const body = new URLSearchParams({
    grant_type: "authorization_code",
    client_id: env.TESLA_CLIENT_ID,
    client_secret: env.TESLA_CLIENT_SECRET,
    code,
    audience: env.TESLA_AUDIENCE,
    redirect_uri: env.TESLA_REDIRECT_URI,
  });

  const tokenResponse = await fetch(TESLA_TOKEN, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body,
  });
  const tokenData = await tokenResponse.json().catch(() => ({})) as Record<string, unknown>;
  if (!tokenResponse.ok || typeof tokenData.access_token !== "string") {
    console.log("token_exchange_failed", tokenResponse.status, JSON.stringify(tokenData).slice(0, 400));
    return appReturnPage("error", typeof tokenData.error === "string" ? tokenData.error : "token_exchange_failed");
  }

  await saveTokens(env, session.owner_id, tokenData as TokenSet);
  // A fresh link invalidates any snapshot from a previous account.
  await env.DB.prepare("DELETE FROM sentry_vehicle_snapshots WHERE owner_id = ?").bind(session.owner_id).run();
  return appReturnPage("success");
}

/** Returns a valid access token, refreshing (and persisting the rotated refresh token) when needed. */
async function accessTokenFor(env: Env, ownerId: string): Promise<string> {
  const row = await env.DB.prepare(
    "SELECT tokens_encrypted, access_expires_at FROM sentry_tesla_credentials WHERE owner_id = ?",
  ).bind(ownerId).first<{ tokens_encrypted: string; access_expires_at: number }>();
  if (!row) throw new TeslaError("tesla_not_linked", 404);
  const tokens = await decryptJson<TokenSet>(env, ownerId, row.tokens_encrypted);
  const now = Math.floor(Date.now() / 1000);
  if (row.access_expires_at - now > 300) return tokens.access_token;

  if (!tokens.refresh_token) throw new TeslaError("tesla_reauth_required", 401);
  const response = await fetch(TESLA_TOKEN, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "refresh_token",
      client_id: env.TESLA_CLIENT_ID,
      refresh_token: tokens.refresh_token,
    }),
  });
  const data = await response.json().catch(() => ({})) as Record<string, unknown>;
  if (!response.ok || typeof data.access_token !== "string") {
    console.log("token_refresh_failed", response.status, JSON.stringify(data).slice(0, 300));
    throw new TeslaError("tesla_reauth_required", 401);
  }
  // Refresh tokens are single use: always persist the new one (keep the old only if Tesla omitted it).
  const merged: TokenSet = { ...tokens, ...data, refresh_token: (data.refresh_token as string) ?? tokens.refresh_token } as TokenSet;
  await saveTokens(env, ownerId, merged);
  return merged.access_token;
}

/** Counter of Tesla requests made on behalf of one device (Tesla bills every response below 500). */
type Usage = { n: number };

async function fleet(env: Env, token: string, path: string, init: RequestInit = {}, usage?: Usage): Promise<any> {
  const response = await fetch(`${env.TESLA_AUDIENCE}${path}`, {
    ...init,
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json", ...(Object(init).headers || {}) },
  });
  if (usage && response.status < 500) usage.n++;
  const text = await response.text();
  let body: any = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = { raw: text.slice(0, 300) }; }
  if (response.ok) return body;
  console.log("fleet_error", path, response.status, text.slice(0, 300));
  switch (response.status) {
    case 401: throw new TeslaError("tesla_reauth_required", 401, body);
    case 403: throw new TeslaError("tesla_scope_missing", 403, body);
    case 404: throw new TeslaError("vehicle_not_found", 404, body);
    case 408: throw new TeslaError("vehicle_unavailable", 408, body);
    // 412: the application has not been registered in this region (POST /api/1/partner_accounts).
    case 412: throw new TeslaError("partner_not_registered", 412, body);
    // 421: the account belongs to another region; TESLA_AUDIENCE is wrong.
    case 421: throw new TeslaError("wrong_region", 421, body);
    case 429: throw new TeslaError("rate_limited", 429, body);
    default: throw new TeslaError("fleet_api_error", 502, body);
  }
}

type Summary = {
  vin: string;
  name: string;
  model: string;
  state: string;
  live: boolean;
  data_timestamp: number | null;
  battery_level: number | null;
  range_km: number | null;
  charging_state: string | null;
  charge_limit: number | null;
  minutes_to_full: number | null;
  locked: boolean | null;
  doors_open: boolean | null;
  trunk_open: boolean | null;
  frunk_open: boolean | null;
  windows_open: boolean | null;
  sentry_mode: boolean | null;
  inside_temp: number | null;
  outside_temp: number | null;
  climate_on: boolean | null;
  shift_state: string | null;
  latitude: number | null;
  longitude: number | null;
  odometer_km: number | null;
  /** Tyre pressures in bar (front-left, front-right, rear-left, rear-right). */
  tpms_fl: number | null;
  tpms_fr: number | null;
  tpms_rl: number | null;
  tpms_rr: number | null;
  tpms_warning: string[];
};

function modelFromVin(vin: string, carType?: string): string {
  const fromConfig: Record<string, string> = { models: "Model S", models2: "Model S", model3: "Model 3", modelx: "Model X", modely: "Model Y", cybertruck: "Cybertruck" };
  if (carType && fromConfig[carType.toLowerCase()]) return fromConfig[carType.toLowerCase()];
  const c = vin.charAt(3).toUpperCase();
  return ({ S: "Model S", "3": "Model 3", X: "Model X", Y: "Model Y", C: "Cybertruck" } as Record<string, string>)[c] ?? "Tesla";
}

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const bool = (v: unknown): boolean | null => (typeof v === "boolean" ? v : null);
const open = (...values: unknown[]): boolean | null => {
  const nums = values.map(num).filter((v): v is number => v !== null);
  return nums.length ? nums.some(v => v !== 0) : null;
};

function summarize(vehicle: any, data: any, live: boolean): Summary {
  const cs = data?.charge_state ?? {};
  const cl = data?.climate_state ?? {};
  const ds = data?.drive_state ?? {};
  const vs = data?.vehicle_state ?? {};
  const vc = data?.vehicle_config ?? {};
  const range = num(cs.battery_range);
  const odo = num(vs.odometer);
  const timestamps = [cs.timestamp, vs.timestamp, cl.timestamp, ds.timestamp].map(num).filter((v): v is number => v !== null);
  return {
    vin: vehicle.vin,
    name: vehicle.display_name || modelFromVin(vehicle.vin, vc.car_type),
    model: modelFromVin(vehicle.vin, vc.car_type),
    state: vehicle.state ?? "unknown",
    live,
    data_timestamp: timestamps.length ? Math.floor(Math.max(...timestamps) / 1000) : null,
    battery_level: num(cs.battery_level) ?? num(cs.usable_battery_level),
    range_km: range === null ? null : Math.round(range * MILES_TO_KM),
    charging_state: cs.charging_state ?? null,
    charge_limit: num(cs.charge_limit_soc),
    minutes_to_full: num(cs.minutes_to_full_charge),
    locked: bool(vs.locked),
    doors_open: open(vs.df, vs.dr, vs.pf, vs.pr),
    trunk_open: open(vs.rt),
    frunk_open: open(vs.ft),
    windows_open: open(vs.fd_window, vs.fp_window, vs.rd_window, vs.rp_window),
    sentry_mode: bool(vs.sentry_mode),
    inside_temp: num(cl.inside_temp),
    outside_temp: num(cl.outside_temp),
    climate_on: bool(cl.is_climate_on),
    shift_state: ds.shift_state ?? null,
    latitude: num(ds.latitude) ?? num(ds.active_route_latitude),
    longitude: num(ds.longitude) ?? num(ds.active_route_longitude),
    odometer_km: odo === null ? null : Math.round(odo * MILES_TO_KM),
    tpms_fl: num(vs.tpms_pressure_fl),
    tpms_fr: num(vs.tpms_pressure_fr),
    tpms_rl: num(vs.tpms_pressure_rl),
    tpms_rr: num(vs.tpms_pressure_rr),
    tpms_warning: ["fl", "fr", "rl", "rr"].filter(w => vs[`tpms_soft_warning_${w}`] === true || vs[`tpms_hard_warning_${w}`] === true),
  };
}

function isIdle(s: Summary): boolean {
  const parked = s.shift_state === null || s.shift_state === "P";
  const charging = s.charging_state === "Charging" || s.charging_state === "Starting";
  return parked && !charging && s.climate_on !== true;
}

async function handleSummary(request: Request, env: Env): Promise<Response> {
  const ownerId = await authenticateDevice(request, env);
  if (!ownerId) return json({ error: "device_auth_required" }, 401);
  const usage: Usage = { n: 0 };
  try {
    return await summaryFor(request, env, ownerId, usage);
  } finally {
    if (usage.n > 0) await recordTeslaUsage(env, ownerId, usage.n).catch(e => console.log("usage_failed", String(e)));
  }
}

const USAGE_TABLE_SQL = "CREATE TABLE IF NOT EXISTS sentry_tesla_usage (device_id TEXT NOT NULL, day TEXT NOT NULL, calls INTEGER NOT NULL, PRIMARY KEY (device_id, day))";

async function recordTeslaUsage(env: Env, deviceId: string, calls: number): Promise<void> {
  await env.DB.prepare(USAGE_TABLE_SQL).run();
  await env.DB.prepare(
    `INSERT INTO sentry_tesla_usage (device_id, day, calls) VALUES (?, ?, ?)
     ON CONFLICT(device_id, day) DO UPDATE SET calls = calls + excluded.calls`,
  ).bind(deviceId, new Date().toISOString().slice(0, 10), calls).run();
}

// ---------- Consent evidence (RGPD) ----------

const CONSENT_TABLE_SQL =
  `CREATE TABLE IF NOT EXISTS sentry_consents (
     consent_id TEXT PRIMARY KEY, device_id TEXT NOT NULL, action TEXT NOT NULL,
     accepted_at INTEGER NOT NULL, local_time TEXT, tz TEXT,
     ip TEXT, country TEXT, city TEXT, os TEXT, model TEXT, app_version TEXT,
     legal_version TEXT NOT NULL, language TEXT, legal_text TEXT NOT NULL,
     text_sha256 TEXT NOT NULL, record_sha256 TEXT NOT NULL, withdrawn_at INTEGER,
     disclaimer_version TEXT, disclaimer_text TEXT, disclaimer_sha256 TEXT
   )`;

/** Ensures the table exists and has the disclaimer columns (for DBs created before v1.0.0). */
async function ensureConsentTable(env: Env): Promise<void> {
  await env.DB.prepare(CONSENT_TABLE_SQL).run();
  for (const col of ["disclaimer_version TEXT", "disclaimer_text TEXT", "disclaimer_sha256 TEXT"]) {
    await env.DB.prepare(`ALTER TABLE sentry_consents ADD COLUMN ${col}`).run().catch(() => {});
  }
}

/** Canonical fingerprint of the whole record, so any later edit is detectable. */
async function consentRecordHash(r: Record<string, unknown>): Promise<string> {
  const canonical = [
    r.consent_id, r.device_id, r.action, r.accepted_at, r.local_time, r.tz,
    r.ip, r.country, r.city, r.os, r.model, r.app_version,
    r.legal_version, r.language, r.text_sha256, r.disclaimer_version, r.disclaimer_sha256,
  ].map(v => String(v ?? "")).join("\u0001");
  return sha256Hex(canonical);
}

async function handleConsentAccept(request: Request, env: Env): Promise<Response> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return json({ error: "device_auth_required" }, 401);
  const body = await request.json().catch(() => null) as Record<string, unknown> | null;
  if (!body) return json({ error: "bad_request" }, 400);

  const text = typeof body.text === "string" ? body.text : "";
  const version = typeof body.legal_version === "string" ? body.legal_version : "";
  if (!text || !version) return json({ error: "missing_fields" }, 400);
  // Integrity: the text actually accepted must match the hash the device computed.
  const textHash = await sha256Hex(text);
  if (typeof body.text_sha256 === "string" && body.text_sha256 !== textHash) {
    return json({ error: "integrity_mismatch" }, 422);
  }
  const disclaimer = typeof body.disclaimer_text === "string" ? body.disclaimer_text : "";
  const disclaimerVersion = typeof body.disclaimer_version === "string" ? body.disclaimer_version : null;
  const disclaimerHash = disclaimer ? await sha256Hex(disclaimer) : null;
  if (disclaimer && typeof body.disclaimer_sha256 === "string" && body.disclaimer_sha256 !== disclaimerHash) {
    return json({ error: "integrity_mismatch" }, 422);
  }

  await ensureConsentTable(env);
  const cf = (request as unknown as { cf?: Record<string, unknown> }).cf ?? {};
  const agent = parseAppAgent(request.headers.get("user-agent") || "");
  const now = Math.floor(Date.now() / 1000);
  const record: Record<string, any> = Object({
    consent_id: crypto.randomUUID(), device_id: deviceId, action: "accept",
    accepted_at: now, local_time: typeof body.local_time === "string" ? body.local_time.slice(0, 64) : null,
    tz: typeof body.tz === "string" ? body.tz.slice(0, 64) : null,
    ip: request.headers.get("cf-connecting-ip"),
    country: typeof cf.country === "string" ? cf.country : null,
    city: typeof cf.city === "string" ? cf.city : null,
    os: agent.os, model: agent.model, app_version: agent.app,
    legal_version: version, language: typeof body.language === "string" ? body.language.slice(0, 8) : null,
    text_sha256: textHash, disclaimer_version: disclaimerVersion, disclaimer_sha256: disclaimerHash,
  });
  record.record_sha256 = await consentRecordHash(record);
  await env.DB.prepare(
    `INSERT INTO sentry_consents
       (consent_id, device_id, action, accepted_at, local_time, tz, ip, country, city, os, model, app_version,
        legal_version, language, legal_text, text_sha256, record_sha256, withdrawn_at,
        disclaimer_version, disclaimer_text, disclaimer_sha256)
     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)`,
  ).bind(
    record.consent_id, record.device_id, record.action, record.accepted_at, record.local_time, record.tz,
    record.ip, record.country, record.city, record.os, record.model, record.app_version,
    record.legal_version, record.language, text, record.text_sha256, record.record_sha256,
    disclaimerVersion, disclaimer || null, disclaimerHash,
  ).run();
  return json({ ok: true, consent_id: record.consent_id, accepted_at: now, record_sha256: record.record_sha256 }, 201);
}

async function handleConsentWithdraw(request: Request, env: Env): Promise<Response> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return json({ error: "device_auth_required" }, 401);
  await env.DB.prepare(CONSENT_TABLE_SQL).run();
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare(
    "UPDATE sentry_consents SET withdrawn_at = ? WHERE device_id = ? AND withdrawn_at IS NULL",
  ).bind(now, deviceId).run();
  return json({ ok: true, withdrawn_at: now });
}

async function handleConsentMine(request: Request, env: Env): Promise<Response> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return json({ error: "device_auth_required" }, 401);
  await env.DB.prepare(CONSENT_TABLE_SQL).run();
  const r = await env.DB.prepare(
    `SELECT consent_id, accepted_at, local_time, tz, legal_version, language, text_sha256, record_sha256, withdrawn_at
       FROM sentry_consents WHERE device_id = ? ORDER BY accepted_at DESC LIMIT 1`,
  ).bind(deviceId).first<Record<string, unknown>>();
  if (!r) return json({ error: "no_consent" }, 404);
  return json(r);
}

async function summaryFor(request: Request, env: Env, ownerId: string, usage: Usage): Promise<Response> {
  const force = new URL(request.url).searchParams.get("force") === "1";

  // With Fleet Telemetry streaming, answer from the live state: no billable Tesla request.
  const live = await liveSummary(env, ownerId);
  if (live && !force) return json(live);

  const token = await accessTokenFor(env, ownerId);

  const list = await fleet(env, token, "/api/1/vehicles", {}, usage);
  const vehicles: any[] = Array.isArray(list?.response) ? list.response : [];
  if (!vehicles.length) return json({ error: "no_vehicles" }, 404);
  const vehicle = vehicles[0];
  const id = vehicle.vin || vehicle.id_s;

  const now = Math.floor(Date.now() / 1000);
  if (vehicle.vin) {
    await env.DB.prepare(
      `INSERT INTO sentry_device_vins (device_id, vin, updated_at) VALUES (?, ?, ?)
       ON CONFLICT(device_id) DO UPDATE SET vin = excluded.vin, updated_at = excluded.updated_at`,
    ).bind(ownerId, vehicle.vin, now).run();
  }
  await recordFleetStatus(env, token, vehicle.vin, now, usage).catch(e => console.log("fleet_status_failed", String(e)));
  const snapshotRow = await env.DB.prepare(
    "SELECT data_encrypted, live_fetched_at FROM sentry_vehicle_snapshots WHERE owner_id = ?",
  ).bind(ownerId).first<{ data_encrypted: string; live_fetched_at: number }>();
  const previous = snapshotRow ? await decryptJson<Summary>(env, ownerId, snapshotRow.data_encrypted).catch(() => null) : null;

  const reuse = (state: string) => previous && previous.vin === vehicle.vin
    ? json({ ...previous, state, live: false, vehicle_count: vehicles.length })
    : null;

  if (vehicle.state !== "online") {
    // Asleep/offline: never wake the car. Try Tesla's cache, otherwise our last snapshot.
    try {
      const cached = await fleet(env, token, `/api/1/vehicles/${id}/vehicle_data_cached`, {}, usage);
      const summary = summarize(vehicle, cached?.response, false);
      await storeSnapshot(env, ownerId, summary, snapshotRow?.live_fetched_at ?? 0);
      return json({ ...summary, vehicle_count: vehicles.length });
    } catch (error) {
      if (!(error instanceof TeslaError) || error.status >= 500) throw error;
    }
    return reuse(vehicle.state) ?? json({ ...summarize(vehicle, null, false), vehicle_count: vehicles.length });
  }

  if (!force && previous && previous.vin === vehicle.vin && isIdle(previous) && snapshotRow && now - snapshotRow.live_fetched_at < IDLE_LIVE_INTERVAL_S) {
    // Parked and idle: leave the car alone so it can sleep.
    return reuse(vehicle.state)!;
  }

  try {
    const data = await fleet(env, token, `/api/1/vehicles/${id}/vehicle_data?endpoints=${encodeURIComponent(VEHICLE_DATA_ENDPOINTS)}`, {}, usage);
    const summary = summarize(vehicle, data?.response, true);
    await storeSnapshot(env, ownerId, summary, now);
    return json({ ...summary, vehicle_count: vehicles.length });
  } catch (error) {
    if (error instanceof TeslaError && error.code === "vehicle_unavailable") {
      return reuse("asleep") ?? json({ ...summarize({ ...vehicle, state: "asleep" }, null, false), vehicle_count: vehicles.length });
    }
    throw error;
  }
}

/** Once a day, asks Tesla whether the vehicle can stream Fleet Telemetry (doesn't wake the car). */
async function recordFleetStatus(env: Env, token: string, vin: string, now: number, usage?: Usage): Promise<void> {
  if (!vin) return;
  const last = await env.DB.prepare("SELECT checked_at FROM sentry_fleet_status WHERE vin = ?").bind(vin).first<{ checked_at: number }>();
  if (last && now - last.checked_at < 86_400) return;
  let data: unknown;
  try {
    data = await fleet(env, token, "/api/1/vehicles/fleet_status", { method: "POST", body: JSON.stringify({ vins: [vin] }) }, usage);
  } catch (error) {
    data = { error: error instanceof TeslaError ? error.code : String(error), detail: error instanceof TeslaError ? error.detail : null };
  }
  await env.DB.prepare(
    `INSERT INTO sentry_fleet_status (vin, data, checked_at) VALUES (?, ?, ?)
     ON CONFLICT(vin) DO UPDATE SET data = excluded.data, checked_at = excluded.checked_at`,
  ).bind(vin, JSON.stringify(data).slice(0, 4000), now).run();
}

async function storeSnapshot(env: Env, ownerId: string, summary: Summary, liveFetchedAt: number): Promise<void> {
  const encrypted = await encryptJson(env, ownerId, summary);
  await env.DB.prepare(
    `INSERT INTO sentry_vehicle_snapshots (owner_id, data_encrypted, live_fetched_at, updated_at)
     VALUES (?, ?, ?, ?)
     ON CONFLICT(owner_id) DO UPDATE SET
       data_encrypted = excluded.data_encrypted,
       live_fetched_at = excluded.live_fetched_at,
       updated_at = excluded.updated_at`,
  ).bind(ownerId, encrypted, liveFetchedAt, Math.floor(Date.now() / 1000)).run();
}

async function handleTeslaStatus(request: Request, env: Env): Promise<Response> {
  const ownerId = await authenticateDevice(request, env);
  if (!ownerId) return json({ error: "device_auth_required" }, 401);
  const credential = await env.DB.prepare(
    "SELECT updated_at, access_expires_at FROM sentry_tesla_credentials WHERE owner_id = ?",
  ).bind(ownerId).first<{ updated_at: number; access_expires_at: number }>();
  if (!credential) return json({ linked: false, vehicle_data_available: false });
  return json({
    linked: true,
    vehicle_data_available: true,
    authorized_at: credential.updated_at,
    access_token_expires_at: credential.access_expires_at,
  });
}

async function handleUnlink(request: Request, env: Env): Promise<Response> {
  const ownerId = await authenticateDevice(request, env);
  if (!ownerId) return json({ error: "device_auth_required" }, 401);
  await env.DB.prepare("DELETE FROM sentry_tesla_credentials WHERE owner_id = ?").bind(ownerId).run();
  await env.DB.prepare("DELETE FROM sentry_vehicle_snapshots WHERE owner_id = ?").bind(ownerId).run();
  await env.DB.prepare("DELETE FROM sentry_device_vins WHERE device_id = ?").bind(ownerId).run();
  await env.DB.prepare("DELETE FROM sentry_push_tokens WHERE device_id = ?").bind(ownerId).run();
  return json({ linked: false });
}

// ---------- Fleet Telemetry (real time) ----------

type LiveState = {
  online?: boolean;
  locked?: boolean;
  sentry_mode?: boolean;
  sentry_state?: string;
  battery_level?: number;
  inside_temp?: number;
  outside_temp?: number;
  tpms_fl?: number;
  tpms_fr?: number;
  tpms_rl?: number;
  tpms_rr?: number;
  updated_at?: number;
};

const LIVE_STATE_MAX_AGE_S = 3 * 3600;
/** The bridge asks for jobs every 5 min: if it has been silent longer than this, the receiver is considered down. */
const BRIDGE_SILENCE_S = 15 * 60;

async function markBridgeAlive(env: Env): Promise<void> {
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS sentry_bridge_status (id INTEGER PRIMARY KEY CHECK (id = 1), last_seen INTEGER NOT NULL)").run();
  await env.DB.prepare(
    "INSERT INTO sentry_bridge_status (id, last_seen) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET last_seen = excluded.last_seen",
  ).bind(Math.floor(Date.now() / 1000)).run();
}

async function bridgeAlive(env: Env): Promise<boolean> {
  try {
    const row = await env.DB.prepare("SELECT last_seen FROM sentry_bridge_status WHERE id = 1").first<{ last_seen: number }>();
    return !!row && Math.floor(Date.now() / 1000) - row.last_seen < BRIDGE_SILENCE_S;
  } catch {
    return false;
  }
}

function isBridge(request: Request, env: Env): boolean {
  if (!env.BRIDGE_SECRET || env.BRIDGE_SECRET.length < 24) return false;
  const match = /^Bearer (.+)$/.exec(request.headers.get("authorization") || "");
  return !!match && timingSafeEqual(match[1], env.BRIDGE_SECRET);
}

/** Summary built from the last snapshot plus streamed values, or null if telemetry is not active. */
async function liveSummary(env: Env, ownerId: string): Promise<Record<string, unknown> | null> {
  const row = await env.DB.prepare(
    `SELECT l.data, l.updated_at, l.vin FROM sentry_device_vins d JOIN sentry_live_state l ON l.vin = d.vin WHERE d.device_id = ?`,
  ).bind(ownerId).first<{ data: string; updated_at: number; vin: string }>();
  if (!row) return null;
  // Receiver (Synology) down → fall back to asking Tesla, so the app never shows frozen data.
  if (!(await bridgeAlive(env))) return null;
  const now = Math.floor(Date.now() / 1000);
  const state = JSON.parse(row.data) as LiveState;
  const snapshotRow = await env.DB.prepare("SELECT data_encrypted FROM sentry_vehicle_snapshots WHERE owner_id = ?")
    .bind(ownerId).first<{ data_encrypted: string }>();
  const base = snapshotRow ? await decryptJson<Summary>(env, ownerId, snapshotRow.data_encrypted).catch(() => null) : null;
  // Telemetry only counts as active if something arrived recently or the car reported its connection state.
  if (!base || base.vin !== row.vin || (now - row.updated_at > LIVE_STATE_MAX_AGE_S && state.online === undefined)) return null;
  const merged: Record<string, unknown> = { ...base, live: false, telemetry: true, data_timestamp: state.updated_at ?? row.updated_at };
  if (state.online !== undefined) merged.state = state.online ? "online" : "asleep";
  for (const key of ["locked", "sentry_mode", "battery_level", "inside_temp", "outside_temp", "tpms_fl", "tpms_fr", "tpms_rl", "tpms_rr"] as const) {
    if (state[key] !== undefined) merged[key] = state[key];
  }
  return merged;
}

async function handleRegisterPush(request: Request, env: Env): Promise<Response> {
  const ownerId = await authenticateDevice(request, env);
  if (!ownerId) return json({ error: "device_auth_required" }, 401);
  const body = await request.json().catch(() => ({})) as { token?: unknown };
  if (typeof body.token !== "string" || body.token.length < 20 || body.token.length > 4096) return json({ error: "invalid_token" }, 400);
  await env.DB.prepare(
    `INSERT INTO sentry_push_tokens (device_id, fcm_token, updated_at) VALUES (?, ?, ?)
     ON CONFLICT(device_id) DO UPDATE SET fcm_token = excluded.fcm_token, updated_at = excluded.updated_at`,
  ).bind(ownerId, body.token, Math.floor(Date.now() / 1000)).run();
  return json({ ok: true });
}

/** Vehicles that still need their streaming configuration, with a fresh access token for the bridge. */
async function handleTelemetryJobs(env: Env): Promise<Response> {
  await markBridgeAlive(env);
  const now = Math.floor(Date.now() / 1000);
  const rows = await env.DB.prepare(
    `SELECT d.vin AS vin, MAX(d.device_id) AS device_id FROM sentry_device_vins d
       JOIN sentry_tesla_credentials c ON c.owner_id = d.device_id
       LEFT JOIN sentry_telemetry_vehicles t ON t.vin = d.vin
     WHERE t.vin IS NULL OR (t.status = 'error' AND t.updated_at < ?) OR (t.status = 'configured' AND t.updated_at < ?)
     GROUP BY d.vin LIMIT 10`,
  ).bind(now - 6 * 3600, now - 30 * 86400).all<{ vin: string; device_id: string }>();
  const jobs = [];
  for (const row of rows.results ?? []) {
    try {
      jobs.push({ vin: row.vin, access_token: await accessTokenFor(env, row.device_id), audience: env.TESLA_AUDIENCE });
    } catch (error) {
      await setTelemetryStatus(env, row.vin, "error", { stage: "token", error: error instanceof TeslaError ? error.code : String(error) });
    }
  }
  return json({ jobs });
}

async function setTelemetryStatus(env: Env, vin: string, status: string, detail: unknown): Promise<void> {
  await env.DB.prepare(
    `INSERT INTO sentry_telemetry_vehicles (vin, status, detail, updated_at) VALUES (?, ?, ?, ?)
     ON CONFLICT(vin) DO UPDATE SET status = excluded.status, detail = excluded.detail, updated_at = excluded.updated_at`,
  ).bind(vin, status, JSON.stringify(detail).slice(0, 4000), Math.floor(Date.now() / 1000)).run();
}

async function handleTelemetryJobResult(request: Request, env: Env): Promise<Response> {
  const body = await request.json().catch(() => ({})) as { vin?: unknown; ok?: unknown; detail?: unknown };
  if (typeof body.vin !== "string") return json({ error: "invalid" }, 400);
  await setTelemetryStatus(env, body.vin, body.ok === true ? "configured" : "error", body.detail ?? null);
  return json({ ok: true });
}

type BridgeEvent = { kind: string; title: string; description: string; time: number };

async function handleTelemetryIngest(request: Request, env: Env): Promise<Response> {
  const body = await request.json().catch(() => ({})) as { vin?: unknown; state?: LiveState; events?: BridgeEvent[] };
  if (typeof body.vin !== "string" || !/^[A-HJ-NPR-Z0-9]{17}$/.test(body.vin)) return json({ error: "invalid_vin" }, 400);
  const vin = body.vin;
  const now = Math.floor(Date.now() / 1000);
  const state = body.state && typeof body.state === "object" ? body.state : {};
  if (Object.keys(state).length) {
    const prev = await env.DB.prepare("SELECT data FROM sentry_live_state WHERE vin = ?").bind(vin).first<{ data: string }>();
    const merged = { ...(prev ? JSON.parse(prev.data) : {}), ...state, updated_at: now };
    await env.DB.prepare(
      `INSERT INTO sentry_live_state (vin, data, updated_at) VALUES (?, ?, ?)
       ON CONFLICT(vin) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at`,
    ).bind(vin, JSON.stringify(merged), now).run();
  }
  const events = Array.isArray(body.events) ? body.events.slice(0, 20) : [];
  const tokens = await env.DB.prepare(
    "SELECT p.device_id, p.fcm_token FROM sentry_device_vins d JOIN sentry_push_tokens p ON p.device_id = d.device_id WHERE d.vin = ?",
  ).bind(vin).all<{ device_id: string; fcm_token: string }>();
  if (events.length) await ensurePendingTable(env);
  let sent = 0;
  for (const target of tokens.results ?? []) {
    for (const event of events) {
      const time = Math.floor(Number(event.time) || Date.now());
      const eventId = `${event.kind}:${time}`;
      // Store the alert in the device's outbox so it survives even if the phone is offline
      // beyond the push TTL; the app drains it (in order, with time and type) when it reconnects.
      await env.DB.prepare(
        `INSERT OR IGNORE INTO sentry_pending_events (device_id, event_id, kind, title, description, occurred_at)
         VALUES (?, ?, ?, ?, ?, ?)`,
      ).bind(target.device_id, eventId, String(event.kind), String(event.title), String(event.description), time).run();
      if (await sendPush(env, target, {
        type: "event", event_id: eventId, kind: String(event.kind), title: String(event.title),
        description: String(event.description), time: String(time),
      }, true)) sent++;
    }
    if (Object.keys(state).length) {
      await sendPush(env, target, { type: "state", state: JSON.stringify(state), time: String(Date.now()) }, false);
    }
  }
  if (events.length && Math.random() < 0.05) {
    // Housekeeping: drop delivered-and-old entries so the outbox can't grow without bound.
    await env.DB.prepare("DELETE FROM sentry_pending_events WHERE occurred_at < ?").bind(Date.now() - 14 * 86400_000).run();
  }
  return json({ ok: true, devices: tokens.results?.length ?? 0, events_sent: sent });
}

const PENDING_TABLE_SQL =
  `CREATE TABLE IF NOT EXISTS sentry_pending_events (
     id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL, event_id TEXT NOT NULL,
     kind TEXT NOT NULL, title TEXT, description TEXT, occurred_at INTEGER NOT NULL,
     UNIQUE(device_id, event_id)
   )`;
async function ensurePendingTable(env: Env): Promise<void> {
  await env.DB.prepare(PENDING_TABLE_SQL).run();
}

/** The device's undelivered alerts, oldest first, so the app can show them in order. */
async function handlePendingEvents(request: Request, env: Env): Promise<Response> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return json({ error: "device_auth_required" }, 401);
  await ensurePendingTable(env);
  const rows = (await env.DB.prepare(
    `SELECT event_id, kind, title, description, occurred_at FROM sentry_pending_events
      WHERE device_id = ? ORDER BY occurred_at ASC, id ASC LIMIT 200`,
  ).bind(deviceId).all<Record<string, any>>()).results ?? [];
  return json({ events: rows });
}

/** Marks alerts as delivered once the app has shown them, so they are not repeated. */
async function handleAckEvents(request: Request, env: Env): Promise<Response> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return json({ error: "device_auth_required" }, 401);
  const body = await request.json().catch(() => null) as { event_ids?: unknown } | null;
  const ids = Array.isArray(body?.event_ids) ? body!.event_ids.filter(x => typeof x === "string").slice(0, 500) as string[] : [];
  if (!ids.length) return json({ ok: true, acked: 0 });
  await ensurePendingTable(env);
  const placeholders = ids.map(() => "?").join(",");
  await env.DB.prepare(
    `DELETE FROM sentry_pending_events WHERE device_id = ? AND event_id IN (${placeholders})`,
  ).bind(deviceId, ...ids).run();
  return json({ ok: true, acked: ids.length });
}

// FCM HTTP v1 with a service-account JWT (RS256), cached for the life of the isolate.
let fcmToken: { value: string; expires: number; project: string } | null = null;

function base64url(data: ArrayBuffer | Uint8Array | string): string {
  const bytes = typeof data === "string" ? new TextEncoder().encode(data) : new Uint8Array(data);
  let binary = "";
  for (const b of bytes) binary += String.fromCharCode(b);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

async function fcmAccessToken(env: Env): Promise<{ value: string; project: string } | null> {
  if (!env.FCM_SERVICE_ACCOUNT) return null;
  const now = Math.floor(Date.now() / 1000);
  if (fcmToken && fcmToken.expires - now > 120) return fcmToken;
  const account = JSON.parse(env.FCM_SERVICE_ACCOUNT) as { client_email: string; private_key: string; project_id: string };
  const pem = account.private_key.replace(/-----[^-]+-----/g, "").replace(/\s+/g, "");
  const key = await crypto.subtle.importKey("pkcs8", decodeBase64(pem).buffer as ArrayBuffer, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["sign"]);
  const unsigned = `${base64url(JSON.stringify({ alg: "RS256", typ: "JWT" }))}.${base64url(JSON.stringify({
    iss: account.client_email, scope: "https://www.googleapis.com/auth/firebase.messaging",
    aud: "https://oauth2.googleapis.com/token", iat: now, exp: now + 3600,
  }))}`;
  const signature = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, new TextEncoder().encode(unsigned));
  const response = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: `${unsigned}.${base64url(signature)}` }),
  });
  const data = await response.json().catch(() => ({})) as { access_token?: string; expires_in?: number };
  if (!response.ok || !data.access_token) {
    console.log("fcm_token_failed", response.status);
    return null;
  }
  fcmToken = { value: data.access_token, expires: now + (data.expires_in ?? 3600), project: account.project_id };
  return fcmToken;
}

async function sendPush(env: Env, target: { device_id: string; fcm_token: string }, data: Record<string, string>, urgent: boolean): Promise<boolean> {
  const auth = await fcmAccessToken(env);
  if (!auth) return false;
  const response = await fetch(`https://fcm.googleapis.com/v1/projects/${auth.project}/messages:send`, {
    method: "POST",
    headers: { authorization: `Bearer ${auth.value}`, "content-type": "application/json" },
    body: JSON.stringify({ message: { token: target.fcm_token, data, android: { priority: urgent ? "HIGH" : "NORMAL", ttl: urgent ? "86400s" : "3600s" } } }),
  });
  if (response.status === 404 || response.status === 400) {
    const text = await response.text();
    if (/UNREGISTERED|INVALID_ARGUMENT/.test(text)) {
      await env.DB.prepare("DELETE FROM sentry_push_tokens WHERE device_id = ?").bind(target.device_id).run();
    }
    return false;
  }
  return response.ok;
}

/** Sends a real push to this device on demand and reports exactly where the chain fails. */
async function handlePushTest(request: Request, env: Env): Promise<Response> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return json({ error: "device_auth_required" }, 401);
  if (!env.FCM_SERVICE_ACCOUNT) return json({ ok: false, reason: "fcm_not_configured" });
  const row = await env.DB.prepare("SELECT fcm_token FROM sentry_push_tokens WHERE device_id = ?").bind(deviceId).first<{ fcm_token: string }>();
  if (!row?.fcm_token) return json({ ok: false, reason: "no_token" });
  const auth = await fcmAccessToken(env);
  if (!auth) return json({ ok: false, reason: "fcm_auth_failed" });
  const response = await fetch(`https://fcm.googleapis.com/v1/projects/${auth.project}/messages:send`, {
    method: "POST",
    headers: { authorization: `Bearer ${auth.value}`, "content-type": "application/json" },
    body: JSON.stringify({
      message: {
        token: row.fcm_token,
        data: { type: "event", event_id: `test:${Date.now()}`, kind: "LOCKED", title: "Push de prueba", description: "Si ves esto, las notificaciones funcionan.", time: String(Date.now()) },
        android: { priority: "HIGH", ttl: "600s" },
      },
    }),
  });
  const text = await response.text();
  if ((response.status === 404 || response.status === 400) && /UNREGISTERED|INVALID_ARGUMENT/.test(text)) {
    await env.DB.prepare("DELETE FROM sentry_push_tokens WHERE device_id = ?").bind(deviceId).run();
    return json({ ok: false, reason: "token_invalid" });
  }
  return json({ ok: response.ok, reason: response.ok ? "sent" : "fcm_error", http_status: response.status });
}

// ---------- Access log + internal panel (/panel) ----------

const LOGGED_PATHS = new Set(["/v1/vehicle/summary", "/v1/tesla/status", "/v1/push/register", "/oauth/start", "/v1/me", "/v1/tesla/unlink"]);
const ACCESS_LOG_RETENTION_S = 90 * 86400;

/** "SentryAlert/0.4.0 (Android 14; Samsung SM-S918B)" → parts (also accepts the old SentryAlert UA). */
function parseAppAgent(ua: string): { app: string | null; os: string | null; model: string | null } {
  const m = /(?:Sentry|Centry)Alert\/([\w.-]+)\s*\(([^;)]*);?\s*([^)]*)\)/.exec(ua);
  if (m) return { app: m[1], os: m[2].trim() || null, model: m[3].trim() || null };
  const android = /Android ([\d.]+)/.exec(ua);
  return { app: null, os: android ? `Android ${android[1]}` : (ua ? ua.slice(0, 60) : null), model: null };
}

async function logAccess(request: Request, env: Env, path: string): Promise<void> {
  const deviceId = await authenticateDevice(request, env);
  if (!deviceId) return;
  const cf = (request as unknown as { cf?: Record<string, unknown> }).cf ?? {};
  const agent = parseAppAgent(request.headers.get("user-agent") || "");
  const now = Math.floor(Date.now() / 1000);
  await env.DB.prepare(
    `INSERT INTO sentry_access_log (device_id, ip, country, city, os, model, app_version, path, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  ).bind(
    deviceId, request.headers.get("cf-connecting-ip"), typeof cf.country === "string" ? cf.country : null,
    typeof cf.city === "string" ? cf.city : null, agent.os, agent.model, agent.app, path, now,
  ).run();
  if (Math.random() < 0.02) {
    await env.DB.prepare("DELETE FROM sentry_access_log WHERE created_at < ?").bind(now - ACCESS_LOG_RETENTION_S).run();
  }
}

const esc = (v: unknown) => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]!));
const madrid = new Intl.DateTimeFormat("es-ES", { timeZone: "Europe/Madrid", dateStyle: "short", timeStyle: "medium" });
const fmt = (t: number | null | undefined) => (t ? madrid.format(new Date(t * 1000)) : "—");

async function hmacHex(secret: string, data: string): Promise<string> {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(data));
  return Array.from(new Uint8Array(sig), b => b.toString(16).padStart(2, "0")).join("");
}

function panelSecret(env: Env): string {
  return `${env.PANEL_PASSWORD}|${env.CENTRYALERT_ENCRYPTION_KEY}`;
}

async function panelSession(request: Request, env: Env): Promise<boolean> {
  if (!env.PANEL_USER || !env.PANEL_PASSWORD) return false;
  const cookie = /(?:^|;\s*)ca_panel=([^;]+)/.exec(request.headers.get("cookie") || "")?.[1];
  if (!cookie) return false;
  const [exp, sig] = decodeURIComponent(cookie).split(".");
  if (!exp || !sig || Number(exp) < Date.now() / 1000) return false;
  return timingSafeEqual(sig, await hmacHex(panelSecret(env), `panel:${exp}`));
}

const PANEL_HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "no-store",
  "x-frame-options": "DENY",
  "referrer-policy": "no-referrer",
  "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
  "x-robots-tag": "noindex, nofollow",
};

function panelPage(title: string, body: string, status = 200, extra: Record<string, string> = {}): Response {
  return new Response(`<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(title)}</title>
<style>
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#070708;color:#f2f2f2}
header{display:flex;align-items:center;justify-content:space-between;padding:16px 22px;border-bottom:1px solid #222;background:#0e0f11}
.brand{font-size:20px;font-weight:600}.brand b{color:#e82127;font-weight:600}
main{padding:20px 22px;max-width:1400px;margin:0 auto}h2{font-size:16px;margin:26px 0 10px;color:#ddd}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
.card{background:#16171a;border-radius:12px;padding:14px}.card .n{font-size:26px;font-weight:600}.card .l{color:#9a9ca2;font-size:12px}
.wrap{overflow-x:auto;background:#16171a;border-radius:12px}table{border-collapse:collapse;width:100%;min-width:900px}
th,td{padding:9px 12px;text-align:left;border-bottom:1px solid #222;white-space:nowrap}th{color:#9a9ca2;font-weight:500;font-size:12px;background:#121315;position:sticky;top:0}
tr:last-child td{border-bottom:0}.ok{color:#34c759}.no{color:#9a9ca2}.warn{color:#f5c518}.err{color:#ff5a5f}
a,button{color:#fff}.btn{background:#26272b;border:0;border-radius:8px;padding:8px 14px;text-decoration:none;font:inherit;cursor:pointer}
.login{max-width:360px;margin:12vh auto;background:#16171a;border-radius:14px;padding:26px}
.login input{width:100%;padding:11px 12px;margin:6px 0 14px;border-radius:8px;border:1px solid #2a2b2e;background:#0b0c0e;color:#fff;font:inherit}
.login button{width:100%;background:#e82127;border:0;border-radius:10px;padding:12px;font:inherit;font-weight:600;color:#fff;cursor:pointer}
.del{background:transparent;border:1px solid #5a1d20;color:#ff6b6f;padding:4px 10px;font-size:12px}.del:hover{background:#3a1215}form{margin:0}
.num{text-align:right}.muted{color:#9a9ca2}.mono{font-family:ui-monospace,Menlo,monospace;font-size:12px}
</style><body>${body}</body></html>`, { status, headers: { ...PANEL_HEADERS, ...extra } });
}

function loginForm(message = ""): string {
  return `<form class="login" method="post" action="/panel/login">
<div class="brand" style="text-align:center;margin-bottom:18px">Sentry<b>Alert</b> · Panel</div>
${message ? `<p class="err">${esc(message)}</p>` : ""}
<label>Usuario<input name="user" autocomplete="username" required></label>
<label>Contraseña<input name="password" type="password" autocomplete="current-password" required></label>
<button>Entrar</button></form>`;
}

async function handlePanelLogin(request: Request, env: Env): Promise<Response> {
  if (!env.PANEL_USER || !env.PANEL_PASSWORD) return panelPage("Panel", loginForm("El panel no está configurado (faltan PANEL_USER y PANEL_PASSWORD)."), 503);
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  const now = Math.floor(Date.now() / 1000);
  const attempts = await env.DB.prepare("SELECT fails, window_start FROM sentry_panel_logins WHERE ip = ?").bind(ip).first<{ fails: number; window_start: number }>();
  const recent = attempts && now - attempts.window_start < 900 ? attempts.fails : 0;
  if (recent >= 8) return panelPage("Panel", loginForm("Demasiados intentos. Espera 15 minutos."), 429);
  const form = await request.formData().catch(() => null);
  const user = String(form?.get("user") ?? "");
  const password = String(form?.get("password") ?? "");
  const ok = timingSafeEqual(await sha256Hex(user), await sha256Hex(env.PANEL_USER))
    && timingSafeEqual(await sha256Hex(password), await sha256Hex(env.PANEL_PASSWORD));
  if (!ok) {
    await env.DB.prepare(
      `INSERT INTO sentry_panel_logins (ip, fails, window_start) VALUES (?, 1, ?)
       ON CONFLICT(ip) DO UPDATE SET fails = CASE WHEN ? - window_start < 900 THEN fails + 1 ELSE 1 END,
         window_start = CASE WHEN ? - window_start < 900 THEN window_start ELSE ? END`,
    ).bind(ip, now, now, now, now).run();
    return panelPage("Panel", loginForm("Usuario o contraseña incorrectos."), 401);
  }
  await env.DB.prepare("DELETE FROM sentry_panel_logins WHERE ip = ?").bind(ip).run();
  const exp = now + 12 * 3600;
  const token = `${exp}.${await hmacHex(panelSecret(env), `panel:${exp}`)}`;
  return new Response(null, {
    status: 303,
    headers: { location: "/panel", "set-cookie": `ca_panel=${encodeURIComponent(token)}; Path=/panel; Max-Age=43200; HttpOnly; Secure; SameSite=Strict` },
  });
}

/** Domain whose public key Tesla uses: this Worker when it serves TESLA_PUBLIC_KEY_PEM, otherwise the owner's domain. */
function partnerDomain(env: Env): string {
  return env.TESLA_PUBLIC_KEY_PEM ? appDomain(env) : "josephkarlsen.sytes.net";
}

/** Compares the public key published on the domain with the one Tesla has registered. */
async function partnerCheck(env: Env, domain: string): Promise<Record<string, unknown>> {
  // Object(...) is a runtime no-op for objects but types as `any`, so the plain JS
  // pasted into Cloudflare's editor doesn't flag the dynamic properties below (ts2339).
  const out: Record<string, any> = Object({ domain });
  if (domain === appDomain(env) && env.TESLA_PUBLIC_KEY_PEM) {
    // A Worker cannot fetch its own workers.dev URL: read the key it serves directly.
    const text = env.TESLA_PUBLIC_KEY_PEM.trim();
    out.published_status = 200;
    out.published_ok = /BEGIN PUBLIC KEY/.test(text);
    out.published_key = out.published_ok ? text : null;
  } else try {
    const res = await fetch(`https://${domain}${PUBLIC_KEY_PATH}`, Object({ cf: { cacheTtl: 0 } }));
    const text = (await res.text()).trim();
    out.published_status = res.status;
    out.published_ok = res.ok && /BEGIN PUBLIC KEY/.test(text);
    out.published_key = out.published_ok ? text : null;
  } catch (error) {
    out.published_status = 0;
    out.published_error = String(error);
  }
  try {
    const token = await partnerToken(env);
    const res = await fetch(`${env.TESLA_AUDIENCE}/api/1/partner_accounts/public_key?domain=${encodeURIComponent(domain)}`, {
      headers: { authorization: `Bearer ${token}` },
    });
    const body = await res.json().catch(() => ({})) as any;
    out.tesla_status = res.status;
    const hex = body?.response?.public_key;
    out.tesla_key_hex = typeof hex === "string" ? hex : null;
  } catch (error) {
    out.tesla_error = error instanceof TeslaError ? error.code : String(error);
  }
  // Tesla returns the uncompressed EC point in hex; compare it with the published PEM.
  if (typeof out.published_key === "string" && typeof out.tesla_key_hex === "string") {
    const der = decodeBase64(String(out.published_key).replace(/-----[^-]+-----/g, "").replace(/\s+/g, ""));
    const point = Array.from(der.slice(-65), b => b.toString(16).padStart(2, "0")).join("");
    out.match = point.toLowerCase() === String(out.tesla_key_hex).toLowerCase();
  }
  return out;
}

async function handlePanelRegisterPartner(request: Request, env: Env): Promise<Response> {
  const form = await request.formData().catch(() => null);
  const domain = String(form?.get("domain") || partnerDomain(env)).trim().toLowerCase();
  if (!/^[a-z0-9.-]+\.[a-z]{2,}$/.test(domain)) return panelPage("Panel", `<main><p class="err">Dominio no válido.</p><a class="btn" href="/panel">Volver</a></main>`, 400);
  const token = await partnerToken(env);
  const res = await fetch(`${env.TESLA_AUDIENCE}/api/1/partner_accounts`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify({ domain }),
  });
  const text = (await res.text()).slice(0, 1500);
  return panelPage("Registro en Tesla", `<header><div class="brand">Sentry<b>Alert</b> · Registro en Tesla</div></header><main>
<h2>${res.ok ? '<span class="ok">Registrado correctamente</span>' : `<span class="err">Tesla ha respondido con error ${res.status}</span>`}</h2>
<p>Dominio: <b>${esc(domain)}</b></p><div class="wrap" style="padding:12px"><pre class="mono" style="white-space:pre-wrap;margin:0">${esc(text)}</pre></div>
<p><a class="btn" href="/panel">Volver al panel</a></p></main>`, res.ok ? 200 : 502);
}

async function panelDevices(env: Env, now: number): Promise<Record<string, any>[]> {
  await env.DB.prepare(USAGE_TABLE_SQL).run();
  const day30 = new Date((now - 30 * 86400) * 1000).toISOString().slice(0, 10);
  return (await env.DB.prepare(
    `SELECT d.device_id, d.created_at, d.revoked_at, c.updated_at AS linked_at, v.vin, p.updated_at AS push_at,
            t.status AS telemetry, l.ip, l.country, l.city, l.os, l.model, l.app_version, l.created_at AS seen_at,
            (SELECT COUNT(*) FROM sentry_access_log a WHERE a.device_id = d.device_id AND a.created_at > ?) AS hits24,
            (SELECT COUNT(*) FROM sentry_access_log a WHERE a.device_id = d.device_id AND a.created_at > ?) AS hits7,
            (SELECT COUNT(*) FROM sentry_access_log a WHERE a.device_id = d.device_id AND a.created_at > ?) AS hits30,
            (SELECT COALESCE(SUM(u.calls), 0) FROM sentry_tesla_usage u WHERE u.device_id = d.device_id AND u.day >= ?) AS tesla30
       FROM sentry_devices d
       LEFT JOIN sentry_tesla_credentials c ON c.owner_id = d.device_id
       LEFT JOIN sentry_device_vins v ON v.device_id = d.device_id
       LEFT JOIN sentry_push_tokens p ON p.device_id = d.device_id
       LEFT JOIN sentry_telemetry_vehicles t ON t.vin = v.vin
       LEFT JOIN sentry_access_log l ON l.id = (SELECT MAX(id) FROM sentry_access_log x WHERE x.device_id = d.device_id)
      ORDER BY tesla30 DESC, COALESCE(l.created_at, c.updated_at, d.created_at) DESC LIMIT 500`,
  ).bind(now - 86400, now - 7 * 86400, now - 30 * 86400, day30).all<Record<string, any>>()).results ?? [];
}

async function panelLog(env: Env, limit: number): Promise<Record<string, any>[]> {
  return (await env.DB.prepare(
    "SELECT id, device_id, ip, country, city, os, model, app_version, path, created_at FROM sentry_access_log ORDER BY id DESC LIMIT ?",
  ).bind(limit).all<Record<string, any>>()).results ?? [];
}

function csv(rows: (string | number | null | undefined)[][]): string {
  const cell = (v: unknown) => { const t = String(v ?? ""); return /[";\n\r]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  // BOM + ";" so Excel in Spanish opens it with accents and columns correctly.
  return "\uFEFF" + rows.map(r => r.map(cell).join(";")).join("\r\n") + "\r\n";
}

/** Tesla Fleet API "Data" price: 500 requests per $1. */
const TESLA_COST_PER_CALL = 1 / 500;
const usd = (n: number) => `${n.toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} $`;

async function handlePanelExport(env: Env, kind: "usuarios" | "conexiones" | "consentimientos"): Promise<Response> {
  const now = Math.floor(Date.now() / 1000);
  let body: string;
  if (kind === "consentimientos") {
    const rows = await panelConsents(env);
    body = csv([
      ["Identificador de aceptación", "Cuenta/dispositivo", "Vehículo (VIN)", "Fecha y hora UTC", "Hora local", "Zona horaria", "IP", "Ciudad", "País", "Dispositivo", "Sistema", "App", "Idioma", "Versión política", "Versión descargo", "Acción", "SHA-256 política", "SHA-256 descargo", "SHA-256 registro", "Retirada (UTC)"],
      ...rows.map(c => [c.consent_id, c.device_id, c.vin ? `…${String(c.vin).slice(-6)}` : "", new Date(c.accepted_at * 1000).toISOString(), c.local_time, c.tz, c.ip, c.city, c.country, c.model, c.os, c.app_version, LANG_NAME[String(c.language)] ?? c.language, c.legal_version, c.disclaimer_version ?? "", "Aceptación expresa", c.text_sha256, c.disclaimer_sha256 ?? "", c.record_sha256, c.withdrawn_at ? new Date(c.withdrawn_at * 1000).toISOString() : ""]),
    ]);
  } else if (kind === "usuarios") {
    const devices = await panelDevices(env, now);
    body = csv([
      ["Dispositivo", "Alta", "Cuenta Tesla vinculada", "Coche (VIN)", "Notificaciones", "Tiempo real", "Última conexión", "IP", "Ciudad", "País", "Sistema", "Modelo", "App", "Peticiones 24 h", "Peticiones 7 d", "Peticiones 30 d", "Consultas a Tesla 30 d", "Coste estimado 30 d ($)"],
      ...devices.map(d => [d.device_id, fmt(d.created_at), d.linked_at ? fmt(d.linked_at) : "No", d.vin ? `…${String(d.vin).slice(-6)}` : "",
        d.push_at ? "Sí" : "No", d.telemetry ?? "", fmt(d.seen_at), d.ip, d.city, d.country, d.os, d.model, d.app_version, d.hits24, d.hits7, d.hits30,
        d.tesla30, (Number(d.tesla30) * TESLA_COST_PER_CALL).toFixed(3).replace(".", ",")]),
    ]);
  } else {
    const log = await panelLog(env, 50_000);
    body = csv([
      ["Fecha y hora", "Dispositivo", "IP", "Ciudad", "País", "Sistema", "Modelo", "App", "Petición"],
      ...log.map(r => [fmt(r.created_at), r.device_id, r.ip, r.city, r.country, r.os, r.model, r.app_version, r.path]),
    ]);
  }
  const date = new Date().toISOString().slice(0, 10);
  return new Response(body, {
    headers: {
      "content-type": "text/csv; charset=utf-8",
      "content-disposition": `attachment; filename="centryalert-${kind}-${date}.csv"`,
      "cache-control": "no-store",
    },
  });
}

async function panelConsents(env: Env): Promise<Record<string, any>[]> {
  await ensureConsentTable(env);
  return (await env.DB.prepare(
    `SELECT c.consent_id, c.device_id, c.accepted_at, c.local_time, c.tz, c.ip, c.country, c.city,
            c.os, c.model, c.app_version, c.legal_version, c.language, c.text_sha256, c.record_sha256,
            c.withdrawn_at, c.disclaimer_version, c.disclaimer_sha256, v.vin
       FROM sentry_consents c
       LEFT JOIN sentry_device_vins v ON v.device_id = c.device_id
      ORDER BY c.accepted_at DESC LIMIT 1000`,
  ).all<Record<string, any>>()).results ?? [];
}

const LANG_NAME: Record<string, string> = { es: "Español", ca: "Català", en: "English" };

// ---------- Minimal PDF writer (Helvetica, WinAnsi, multi-page) ----------

const WINANSI_HIGH: Record<string, number> = {
  "€": 128, "‚": 130, "ƒ": 131, "„": 132, "…": 133, "†": 134, "‡": 135,
  "ˆ": 136, "‰": 137, "Š": 138, "‹": 139, "Œ": 140, "Ž": 142, "‘": 145,
  "’": 146, "“": 147, "”": 148, "•": 149, "–": 150, "—": 151, "™": 153,
  "š": 154, "›": 155, "œ": 156, "ž": 158, "Ÿ": 159,
};
function pdfLiteral(s: string): string {
  let o = "";
  for (const ch of s) {
    const code = ch.codePointAt(0)!;
    let b: number;
    if (code === 9) b = 32;
    else if (code < 128) b = code;
    else if (WINANSI_HIGH[ch] !== undefined) b = WINANSI_HIGH[ch];
    else if (code <= 255) b = code;
    else b = 63;
    if (b === 40 || b === 41 || b === 92) o += "\\" + String.fromCharCode(b);
    else if (b < 32 || b > 126) o += "\\" + b.toString(8).padStart(3, "0");
    else o += String.fromCharCode(b);
  }
  return o;
}
// Approximate Helvetica advance so wrapping never overflows the page.
function helvWidth(s: string, size: number): number {
  let w = 0;
  for (const ch of s) {
    const c = ch.codePointAt(0)!;
    w += (c === 32 ? 0.30 : "iljtfr.,:;'!|".includes(ch) ? 0.30 : "mwMW@".includes(ch) ? 0.90 : "ABCDEFGHKNPRSTUVXYZ0123456789".includes(ch) ? 0.68 : 0.54);
  }
  return w * size;
}
function wrapPdf(text: string, size: number, maxW: number): string[] {
  const out: string[] = [];
  for (const raw of text.split("\n")) {
    if (raw === "") { out.push(""); continue; }
    let line = "";
    for (const word of raw.split(" ")) {
      const cand = line ? line + " " + word : word;
      if (helvWidth(cand, size) <= maxW) { line = cand; continue; }
      if (line) out.push(line);
      if (helvWidth(word, size) <= maxW) { line = word; continue; }
      let chunk = "";
      for (const ch of word) {
        if (helvWidth(chunk + ch, size) <= maxW) chunk += ch;
        else { out.push(chunk); chunk = ch; }
      }
      line = chunk;
    }
    out.push(line);
  }
  return out;
}

interface PdfItem { text: string; size: number; bold: boolean; gapAfter: number; }
/** Lays items into A4 pages and returns the PDF bytes as a (Latin-1/ASCII) string. */
function buildPdf(items: PdfItem[]): string {
  const W = 595, H = 842, M = 48, maxW = W - M * 2;
  const pages: string[] = [];
  let content = "", y = H - M;
  const flush = () => { pages.push(content); content = ""; y = H - M; };
  for (const it of items) {
    const leading = it.size + 3;
    const lines = wrapPdf(it.text, it.size, maxW);
    for (const ln of lines) {
      if (y - leading < M) flush();
      if (ln !== "") {
        content += `BT /F${it.bold ? 2 : 1} ${it.size} Tf 1 0 0 1 ${M} ${y.toFixed(1)} Tm (${pdfLiteral(ln)}) Tj ET\n`;
      }
      y -= leading;
    }
    y -= it.gapAfter;
  }
  flush();

  const objects: string[] = [];
  const fontObjNums = { reg: 0, bold: 0 };
  // Object numbering: 1 Catalog, 2 Pages, 3 Font reg, 4 Font bold, then per page: content + page.
  objects[1] = "<< /Type /Catalog /Pages 2 0 R >>";
  fontObjNums.reg = 3; fontObjNums.bold = 4;
  objects[3] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>";
  objects[4] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>";
  let next = 5;
  const pageObjNums: number[] = [];
  for (const pageContent of pages) {
    const contentNum = next++;
    const pageNum = next++;
    objects[contentNum] = `<< /Length ${pageContent.length} >>\nstream\n${pageContent}endstream`;
    objects[pageNum] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 ${fontObjNums.reg} 0 R /F2 ${fontObjNums.bold} 0 R >> >> /Contents ${contentNum} 0 R >>`;
    pageObjNums.push(pageNum);
  }
  objects[2] = `<< /Type /Pages /Count ${pageObjNums.length} /Kids [${pageObjNums.map(n => `${n} 0 R`).join(" ")}] >>`;

  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  for (let i = 1; i < next; i++) {
    offsets[i] = pdf.length;
    pdf += `${i} 0 obj\n${objects[i]}\nendobj\n`;
  }
  const xrefPos = pdf.length;
  pdf += `xref\n0 ${next}\n0000000000 65535 f \n`;
  for (let i = 1; i < next; i++) pdf += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
  pdf += `trailer\n<< /Size ${next} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF`;
  return pdf;
}

/** Detailed per-consent certificate as a PDF, including both accepted documents. */
async function handleConsentCertificate(env: Env, consentId: string): Promise<Response> {
  if (!/^[0-9a-f-]{36}$/.test(consentId)) return panelPage("Panel", `<main><p class="err">Identificador no válido.</p><a class="btn" href="/panel">Volver</a></main>`, 400);
  await ensureConsentTable(env);
  const c = await env.DB.prepare(
    `SELECT c.*, v.vin FROM sentry_consents c LEFT JOIN sentry_device_vins v ON v.device_id = c.device_id WHERE c.consent_id = ?`,
  ).bind(consentId).first<Record<string, any>>();
  if (!c) return panelPage("Panel", `<main><p class="err">Consentimiento no encontrado.</p><a class="btn" href="/panel">Volver</a></main>`, 404);
  const recomputed = await consentRecordHash(c);
  const textOk = (await sha256Hex(String(c.legal_text))) === c.text_sha256;
  const discOk = !c.disclaimer_text || (await sha256Hex(String(c.disclaimer_text))) === c.disclaimer_sha256;
  const recordOk = recomputed === c.record_sha256;

  const items: PdfItem[] = [];
  const h1 = (t: string) => items.push({ text: t, size: 15, bold: true, gapAfter: 6 });
  const h2 = (t: string) => items.push({ text: t, size: 13, bold: true, gapAfter: 5 });
  const field = (l: string, v: string) => { items.push({ text: l, size: 9, bold: false, gapAfter: 1 }); items.push({ text: v, size: 11, bold: false, gapAfter: 5 }); };
  const body = (t: string) => { for (const p of t.split("\n")) { if (p === "") items.push({ text: "", size: 10, bold: false, gapAfter: 3 }); else items.push({ text: p, size: 10, bold: p.length < 60 && p === p.toUpperCase(), gapAfter: 3 }); } };
  const rule = () => items.push({ text: "\u2014".repeat(46), size: 8, bold: false, gapAfter: 8 });

  h1("SentryAlert");
  h1("Certificado de consentimiento (RGPD / LOPDGDD)");
  body("Este documento acredita la aceptación expresa de la política de privacidad y del descargo de responsabilidad de SentryAlert.");
  items.push({ text: "", size: 6, bold: false, gapAfter: 4 });
  field("Identificador de aceptación", String(c.consent_id));
  field("Acción", c.action === "accept" ? "Aceptación expresa (botón «He leído y acepto»)" : String(c.action));
  field("Cuenta / dispositivo", String(c.device_id));
  field("Vehículo vinculado (VIN)", c.vin ? `…${String(c.vin).slice(-6)}` : "(sin vincular en el momento del registro)");
  field("Fecha y hora (UTC)", new Date(c.accepted_at * 1000).toISOString());
  field("Fecha y hora (hora local)", `${c.local_time ?? "—"}${c.tz ? ` (${c.tz})` : ""}`);
  field("Datos técnicos de conexión", `IP ${c.ip ?? "—"}${(c.city || c.country) ? ` · ${[c.city, c.country].filter(Boolean).join(", ")}` : ""}`);
  field("Dispositivo", `${[c.model, c.os].filter(Boolean).join(" · ") || "—"} · app ${c.app_version ?? "—"}`);
  field("Idioma mostrado", LANG_NAME[String(c.language)] ?? String(c.language ?? "—"));
  field("Versión de la política", `v${c.legal_version}`);
  if (c.disclaimer_version) field("Versión del descargo", `v${c.disclaimer_version}`);
  field("Huella SHA-256 de la política", String(c.text_sha256));
  if (c.disclaimer_sha256) field("Huella SHA-256 del descargo", String(c.disclaimer_sha256));
  field("Huella SHA-256 del registro", String(c.record_sha256));
  field("Retirada del consentimiento", c.withdrawn_at ? `${new Date(c.withdrawn_at * 1000).toISOString()} (UTC)` : "No retirado");
  field("Verificación de integridad", `política ${textOk ? "OK" : "ALTERADA"} · descargo ${discOk ? "OK" : "ALTERADO"} · registro ${recordOk ? "OK" : "ALTERADO"}`);

  rule();
  h2("Política de privacidad aceptada");
  body(String(c.legal_text ?? ""));
  if (c.disclaimer_text) { rule(); h2("Descargo de responsabilidad aceptado"); body(String(c.disclaimer_text)); }
  rule();
  body(`SentryAlert · Documento generado el ${fmt(Math.floor(Date.now() / 1000))} (hora de Madrid).`);

  const pdf = buildPdf(items);
  const bytes = new Uint8Array(pdf.length);
  for (let i = 0; i < pdf.length; i++) bytes[i] = pdf.charCodeAt(i) & 0xff;
  return new Response(bytes, {
    headers: {
      "content-type": "application/pdf",
      "content-disposition": `attachment; filename="consentimiento-${consentId.slice(0, 8)}.pdf"`,
      "cache-control": "no-store",
    },
  });
}

/** Deletes one phone and everything stored for it (Tesla authorization, snapshot, push, history). */
async function deleteDevice(env: Env, deviceId: string): Promise<void> {
  await env.DB.prepare(CONSENT_TABLE_SQL).run();
  await ensurePendingTable(env);
  for (const sql of [
    "DELETE FROM sentry_tesla_credentials WHERE owner_id = ?",
    "DELETE FROM sentry_vehicle_snapshots WHERE owner_id = ?",
    "DELETE FROM sentry_oauth_states WHERE owner_id = ?",
    "DELETE FROM sentry_device_vins WHERE device_id = ?",
    "DELETE FROM sentry_push_tokens WHERE device_id = ?",
    "DELETE FROM sentry_access_log WHERE device_id = ?",
    "DELETE FROM sentry_consents WHERE device_id = ?",
    "DELETE FROM sentry_pending_events WHERE device_id = ?",
    "DELETE FROM sentry_devices WHERE device_id = ?",
  ]) await env.DB.prepare(sql).bind(deviceId).run();
  await env.DB.prepare(USAGE_TABLE_SQL).run();
  await env.DB.prepare("DELETE FROM sentry_tesla_usage WHERE device_id = ?").bind(deviceId).run();
}

async function handlePanelDelete(request: Request, env: Env, url: URL): Promise<Response> {
  const form = await request.formData().catch(() => null);
  if (url.pathname === "/panel/delete-log") {
    const id = Number(form?.get("id"));
    if (Number.isInteger(id) && id > 0) await env.DB.prepare("DELETE FROM sentry_access_log WHERE id = ?").bind(id).run();
    return new Response(null, { status: 303, headers: { location: "/panel#conexiones" } });
  }
  const deviceId = String(form?.get("device") ?? "");
  if (!/^[0-9a-f-]{36}$/.test(deviceId)) return new Response(null, { status: 303, headers: { location: "/panel" } });
  if (form?.get("confirm") !== "1") {
    return panelPage("Confirmar borrado", `<header><div class="brand">Sentry<b>Alert</b> · Confirmar borrado</div></header><main>
<h2>¿Borrar el dispositivo <span class="mono">${esc(deviceId.slice(0, 8))}</span>?</h2>
<p>Se borrarán su autorización de Tesla, sus datos, su token de notificaciones y su historial de conexiones. <b>No se puede deshacer.</b>
Si ese móvil vuelve a abrir la app, tendrá que vincular la cuenta Tesla de nuevo.</p>
<form method="post" action="/panel/delete-device" style="display:inline"><input type="hidden" name="device" value="${esc(deviceId)}"><input type="hidden" name="confirm" value="1">
<button class="btn" style="background:#e82127">Sí, borrar</button></form> &nbsp; <a class="btn" href="/panel">Cancelar</a></main>`);
  }
  await deleteDevice(env, deviceId);
  return new Response(null, { status: 303, headers: { location: "/panel" } });
}

async function handlePanel(env: Env): Promise<Response> {
  const now = Math.floor(Date.now() / 1000);
  const devices = await panelDevices(env, now);
  const log = await panelLog(env, 200);

  const consents = await panelConsents(env);
  const partner: any = await partnerCheck(env, partnerDomain(env)).catch(e => ({ domain: partnerDomain(env), error: String(e) }));
  const linked = devices.filter(d => d.linked_at).length;
  const teslaTotal = devices.reduce((sum, d) => sum + Number(d.tesla30 ?? 0), 0);
  const active24 = devices.filter(d => d.seen_at && now - d.seen_at < 86400).length;
  const push = devices.filter(d => d.push_at).length;
  const realtime = devices.filter(d => d.telemetry === "configured").length;
  const short = (id: string) => esc(String(id).slice(0, 8));
  const vin = (v: string | null) => (v ? `…${esc(String(v).slice(-6))}` : '<span class="no">—</span>');
  const place = (r: any) => esc([r.city, r.country].filter(Boolean).join(", ") || "—");
  const yes = (v: unknown, label = "Sí") => (v ? `<span class="ok">${label}</span>` : '<span class="no">No</span>');

  const deviceRows = devices.map(d => `<tr>
<td class="mono">${short(d.device_id)}</td><td>${fmt(d.created_at)}</td>
<td>${d.linked_at ? `<span class="ok">Vinculada</span> <span class="muted">${fmt(d.linked_at)}</span>` : '<span class="no">No</span>'}</td>
<td class="mono">${vin(d.vin)}</td><td>${yes(d.push_at, "Activas")}</td>
<td>${d.telemetry === "configured" ? '<span class="ok">Activo</span>' : d.telemetry === "error" ? '<span class="err">Rechazado</span>' : '<span class="no">—</span>'}</td>
<td>${fmt(d.seen_at)}</td><td class="mono">${esc(d.ip ?? "—")}</td><td>${place(d)}</td>
<td>${esc(d.os ?? "—")}</td><td>${esc(d.model ?? "—")}</td><td>${esc(d.app_version ?? "—")}</td>
<td class="num">${esc(d.hits24 ?? 0)}</td><td class="num">${esc(d.hits7 ?? 0)}</td><td class="num">${esc(d.hits30 ?? 0)}</td>
<td class="num"><b>${esc(d.tesla30 ?? 0)}</b></td><td class="num ${Number(d.tesla30) * TESLA_COST_PER_CALL >= 1 ? "warn" : ""}">${usd(Number(d.tesla30 ?? 0) * TESLA_COST_PER_CALL)}</td>
<td><form method="post" action="/panel/delete-device"><input type="hidden" name="device" value="${esc(d.device_id)}"><button class="btn del" title="Borrar este dispositivo">Borrar</button></form></td>
</tr>`).join("");
  const logRows = log.map(r => `<tr><td>${fmt(r.created_at)}</td><td class="mono">${short(r.device_id)}</td><td class="mono">${esc(r.ip ?? "—")}</td>
<td>${place(r)}</td><td>${esc(r.os ?? "—")}</td><td>${esc(r.model ?? "—")}</td><td>${esc(r.app_version ?? "—")}</td><td class="mono">${esc(r.path)}</td>
<td><form method="post" action="/panel/delete-log"><input type="hidden" name="id" value="${esc(r.id)}"><button class="btn del" title="Borrar esta conexión">Borrar</button></form></td></tr>`).join("");

  const active = consents.filter(c => !c.withdrawn_at).length;
  const consentRows = consents.map(c => `<tr>
<td class="mono">${esc(String(c.consent_id).slice(0, 8))}</td>
<td>${fmt(c.accepted_at)}<div class="muted" style="font-size:11px">${esc(c.local_time ?? "")}${c.tz ? ` · ${esc(c.tz)}` : ""}</div></td>
<td class="mono">${short(c.device_id)}</td><td class="mono">${vin(c.vin)}</td>
<td class="mono">${esc(c.ip ?? "—")}</td><td>${place(c)}</td>
<td>${esc(c.model ?? "—")}<div class="muted" style="font-size:11px">${esc(c.os ?? "")} · app ${esc(c.app_version ?? "—")}</div></td>
<td>${esc(LANG_NAME[String(c.language)] ?? c.language ?? "—")}</td><td class="mono">v${esc(c.legal_version)}</td>
<td class="mono" title="${esc(c.record_sha256)}">${esc(String(c.record_sha256).slice(0, 10))}…</td>
<td>${c.withdrawn_at ? `<span class="warn">${fmt(c.withdrawn_at)}</span>` : '<span class="ok">Vigente</span>'}</td>
<td><a class="btn" href="/panel/export/consentimiento.pdf?id=${esc(c.consent_id)}" title="Descargar este consentimiento">⬇</a></td>
</tr>`).join("");

  return panelPage("SentryAlert · Panel", `<header><div class="brand">Sentry<b>Alert</b> · Panel interno</div>
<div><span class="muted">${fmt(now)} (hora de Madrid)</span> &nbsp; <a class="btn" href="/panel">Actualizar</a> <a class="btn" href="/panel/logout">Salir</a></div></header>
<main>
<div class="cards">
<div class="card"><div class="n">${devices.length}</div><div class="l">Móviles registrados</div></div>
<div class="card"><div class="n">${linked}</div><div class="l">Con cuenta Tesla vinculada</div></div>
<div class="card"><div class="n">${active24}</div><div class="l">Conectados en 24 h</div></div>
<div class="card"><div class="n">${push}</div><div class="l">Notificaciones activas</div></div>
<div class="card"><div class="n">${env.FCM_SERVICE_ACCOUNT ? '<span class="ok">Sí</span>' : '<span class="err">NO</span>'}</div><div class="l">Firebase (FCM) configurado</div></div>
<div class="card"><div class="n">${realtime}</div><div class="l">Coches en tiempo real</div></div>
<div class="card"><div class="n">${teslaTotal}</div><div class="l">Consultas a Tesla (30 días)</div></div>
<div class="card"><div class="n">${usd(teslaTotal * TESLA_COST_PER_CALL)}</div><div class="l">Coste estimado Tesla (30 d, antes del descuento de 10 $)</div></div>
<div class="card"><div class="n">${active}</div><div class="l">Consentimientos vigentes</div></div>
<div class="card"><div class="n">${(await bridgeAlive(env)) ? '<span class="ok">Activo</span>' : '<span class="err">Sin señal</span>'}</div><div class="l">Receptor del Synology</div></div>
</div>
<h2 id="consentimientos" style="display:flex;justify-content:space-between;align-items:center">Consentimientos (RGPD)
<a class="btn" href="/panel/export/consentimientos.csv">⬇ Descargar todos (CSV)</a></h2>
<div class="wrap"><table><tr><th>ID aceptación</th><th>Fecha y hora</th><th>Cuenta</th><th>Coche</th><th>IP</th><th>Ubicación (IP)</th><th>Dispositivo</th><th>Idioma</th><th>Versión</th><th>Huella registro</th><th>Estado</th><th>Descargar</th></tr>${consentRows || '<tr><td colspan="12" class="muted">Aún no se ha registrado ningún consentimiento.</td></tr>'}</table></div>
<p class="muted">Cada fila es la evidencia de una aceptación expresa de la política de privacidad. «Huella registro» es el SHA-256 que permite detectar cualquier alteración. Descarga uno a uno (⬇) el certificado PDF con la política y el descargo de responsabilidad aceptados, o todos juntos en CSV.</p>
<h2>Tesla · clave de la app</h2>
<div class="wrap" style="padding:14px 16px">
<p>Clave pública publicada en <span class="mono">https://${esc(partner.domain)}${PUBLIC_KEY_PATH}</span>:
${partner.published_ok ? '<span class="ok">Encontrada</span>' : `<span class="err">No encontrada (HTTP ${esc(partner.published_status ?? "—")})</span>`}</p>
<p>Clave registrada en Tesla para ese dominio:
${partner.tesla_key_hex ? '<span class="ok">Sí</span>' : `<span class="warn">No (HTTP ${esc(partner.tesla_status ?? partner.tesla_error ?? "—")})</span>`}
${partner.match === true ? ' · <span class="ok">Coinciden ✔</span>' : partner.match === false ? ' · <span class="err">NO coinciden: pulsa «Registrar en Tesla»</span>' : ""}</p>
<form method="post" action="/panel/register-partner" style="margin-top:10px">
<input type="hidden" name="domain" value="${esc(partner.domain)}">
<button class="btn" style="background:#e82127">Registrar / actualizar clave en Tesla</button>
<span class="muted">&nbsp;Úsalo después de cambiar la clave pública publicada.</span></form>
</div>
<h2 style="display:flex;justify-content:space-between;align-items:center">Usuarios y dispositivos <a class="btn" href="/panel/export/usuarios.csv">⬇ Descargar CSV</a></h2>
<div class="wrap"><table><tr><th>Dispositivo</th><th>Alta</th><th>Cuenta Tesla</th><th>Coche</th><th>Notificaciones</th><th>Tiempo real</th>
<th>Última conexión</th><th>IP</th><th>Ubicación (IP)</th><th>Sistema</th><th>Modelo</th><th>App</th><th>Petic. 24 h</th><th>Petic. 7 d</th><th>Petic. 30 d</th><th>Consultas Tesla 30 d</th><th>Coste est. 30 d</th><th></th></tr>${deviceRows || '<tr><td colspan="18" class="muted">Sin dispositivos.</td></tr>'}</table></div>
<h2 id="conexiones" style="display:flex;justify-content:space-between;align-items:center">Últimas 200 conexiones <a class="btn" href="/panel/export/conexiones.csv">⬇ Descargar CSV (90 días)</a></h2>
<div class="wrap"><table><tr><th>Fecha y hora</th><th>Dispositivo</th><th>IP</th><th>Ubicación (IP)</th><th>Sistema</th><th>Modelo</th><th>App</th><th>Petición</th><th></th></tr>${logRows || '<tr><td colspan="9" class="muted">Aún no hay conexiones registradas.</td></tr>'}</table></div>
<p class="muted">Las conexiones se guardan 90 días. La ubicación es aproximada (según la IP). «Peticiones» = veces que la app ha hablado con el servidor.
«Consultas Tesla» = peticiones de pago a la Fleet API (se registran desde la versión 0.4.7; coste estimado a 1 $ cada 500, el precio de «Data»). Con la telemetría activa no hay consultas.</p>
</main>`);
}

// ---------- Owner-only setup helpers ----------

function appDomain(env: Env): string {
  return new URL(env.TESLA_REDIRECT_URI).hostname;
}

async function partnerToken(env: Env): Promise<string> {
  const response = await fetch(TESLA_TOKEN, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "client_credentials",
      client_id: env.TESLA_CLIENT_ID,
      client_secret: env.TESLA_CLIENT_SECRET,
      scope: "openid vehicle_device_data",
      audience: env.TESLA_AUDIENCE,
    }),
  });
  const data = await response.json().catch(() => ({})) as Record<string, unknown>;
  if (!response.ok || typeof data.access_token !== "string") {
    throw new TeslaError("partner_token_failed", 502, data);
  }
  return data.access_token;
}

async function handleRegisterPartner(env: Env): Promise<Response> {
  const token = await partnerToken(env);
  const domain = appDomain(env);
  const response = await fetch(`${env.TESLA_AUDIENCE}/api/1/partner_accounts`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify({ domain }),
  });
  const body = await response.text();
  return json({ domain, audience: env.TESLA_AUDIENCE, tesla_status: response.status, tesla_response: body.slice(0, 2000) }, response.ok ? 200 : 502);
}

async function handleDiagnostics(request: Request, env: Env): Promise<Response> {
  const domain = appDomain(env);
  const checks: Record<string, any> = Object({
    redirect_uri: env.TESLA_REDIRECT_URI,
    redirect_uri_must_be_registered_in_tesla_dashboard: true,
    allowed_origin_expected: `https://${domain}`,
    audience: env.TESLA_AUDIENCE,
    client_secret_set: !!env.TESLA_CLIENT_SECRET,
    encryption_key_set: !!env.CENTRYALERT_ENCRYPTION_KEY,
    public_key_configured: !!env.TESLA_PUBLIC_KEY_PEM,
    public_key_url: `https://${domain}${PUBLIC_KEY_PATH}`,
    served_by_this_worker: new URL(request.url).hostname === domain,
  });
  try {
    const token = await partnerToken(env);
    checks.partner_token = "ok";
    const response = await fetch(`${env.TESLA_AUDIENCE}/api/1/partner_accounts/public_key?domain=${encodeURIComponent(domain)}`, {
      headers: { authorization: `Bearer ${token}` },
    });
    checks.partner_registered_in_region = response.ok;
    checks.partner_lookup_status = response.status;
    if (!response.ok) checks.partner_lookup_response = (await response.text()).slice(0, 500);
  } catch (error) {
    checks.partner_token = error instanceof TeslaError ? { error: error.code, detail: error.detail } : "error";
  }
  return json(checks);
}

export default {
  async fetch(request: Request, env: Env, ctx?: ExecCtx): Promise<Response> {
    const url = new URL(request.url);
    if (LOGGED_PATHS.has(url.pathname)) {
      const pending = logAccess(request, env, url.pathname).catch(e => console.log("access_log_failed", String(e)));
      if (ctx) ctx.waitUntil(pending);
    }
    try {
      if (url.pathname === "/panel" || url.pathname.startsWith("/panel/")) {
        if (request.method === "POST" && url.pathname === "/panel/login") return await handlePanelLogin(request, env);
        if (url.pathname === "/panel/logout") {
          return new Response(null, { status: 303, headers: { location: "/panel", "set-cookie": "ca_panel=; Path=/panel; Max-Age=0; HttpOnly; Secure; SameSite=Strict" } });
        }
        if (!(await panelSession(request, env))) return panelPage("SentryAlert · Panel", loginForm());
        if (request.method === "POST" && url.pathname === "/panel/register-partner") return await handlePanelRegisterPartner(request, env);
        if (request.method === "POST" && (url.pathname === "/panel/delete-device" || url.pathname === "/panel/delete-log")) return await handlePanelDelete(request, env, url);
        if (url.pathname === "/panel/export/usuarios.csv") return await handlePanelExport(env, "usuarios");
        if (url.pathname === "/panel/export/conexiones.csv") return await handlePanelExport(env, "conexiones");
        if (url.pathname === "/panel/export/consentimientos.csv") return await handlePanelExport(env, "consentimientos");
        if (url.pathname === "/panel/export/consentimiento.pdf") return await handleConsentCertificate(env, url.searchParams.get("id") || "");
        return await handlePanel(env);
      }
      if (request.method === "GET" && url.pathname === "/health") {
        return json({ ok: true, service: "SentryAlert API" });
      }
      if (request.method === "GET" && url.pathname === PUBLIC_KEY_PATH) {
        if (!env.TESLA_PUBLIC_KEY_PEM) return new Response("Not found", { status: 404 });
        return new Response(env.TESLA_PUBLIC_KEY_PEM.trim() + "\n", {
          headers: { "content-type": "application/x-pem-file", "cache-control": "public, max-age=300" },
        });
      }
      if (request.method === "POST" && url.pathname === "/v1/devices") {
        return await registerDevice(env);
      }
      if (request.method === "GET" && url.pathname === "/v1/me") {
        const deviceId = await authenticateDevice(request, env);
        if (!deviceId) return json({ error: "device_auth_required" }, 401);
        return json({ device_id: deviceId, authenticated: true });
      }
      if (request.method === "GET" && url.pathname === "/v1/tesla/status") {
        return await handleTeslaStatus(request, env);
      }
      if (request.method === "GET" && url.pathname === "/v1/vehicle/summary") {
        return await handleSummary(request, env);
      }
      if (request.method === "POST" && url.pathname === "/v1/tesla/unlink") {
        return await handleUnlink(request, env);
      }
      if (request.method === "POST" && url.pathname === "/v1/push/register") {
        return await handleRegisterPush(request, env);
      }
      if (request.method === "POST" && url.pathname === "/v1/consent/accept") {
        return await handleConsentAccept(request, env);
      }
      if (request.method === "POST" && url.pathname === "/v1/consent/withdraw") {
        return await handleConsentWithdraw(request, env);
      }
      if (request.method === "GET" && url.pathname === "/v1/consent/mine") {
        return await handleConsentMine(request, env);
      }
      if (request.method === "GET" && url.pathname === "/v1/events/pending") {
        return await handlePendingEvents(request, env);
      }
      if (request.method === "POST" && url.pathname === "/v1/events/ack") {
        return await handleAckEvents(request, env);
      }
      if (request.method === "POST" && url.pathname === "/v1/push/test") {
        return await handlePushTest(request, env);
      }
      if (url.pathname.startsWith("/v1/telemetry/")) {
        if (!isBridge(request, env)) return json({ error: "forbidden" }, 403);
        if (request.method === "GET" && url.pathname === "/v1/telemetry/jobs") return await handleTelemetryJobs(env);
        if (request.method === "POST" && url.pathname === "/v1/telemetry/jobs/result") return await handleTelemetryJobResult(request, env);
        if (request.method === "POST" && url.pathname === "/v1/telemetry/ingest") return await handleTelemetryIngest(request, env);
      }
      if (request.method === "GET" && url.pathname === "/oauth/start") {
        if (!env.TESLA_CLIENT_ID || !env.TESLA_CLIENT_SECRET || !env.TESLA_REDIRECT_URI || !env.TESLA_AUDIENCE || !env.CENTRYALERT_ENCRYPTION_KEY) {
          return json({ error: "server_configuration_incomplete" }, 503);
        }
        return await handleStart(request, env);
      }
      if (request.method === "GET" && url.pathname === "/oauth/callback") {
        return await handleCallback(request, env);
      }
      if (url.pathname.startsWith("/admin/")) {
        if (!isAdmin(request, env)) return json({ error: "forbidden" }, 403);
        if (request.method === "POST" && url.pathname === "/admin/register-partner") return await handleRegisterPartner(env);
        if (request.method === "GET" && url.pathname === "/admin/diagnostics") return await handleDiagnostics(request, env);
      }
      return json({ error: "not_found" }, 404);
    } catch (error) {
      if (error instanceof TeslaError) return json({ error: error.code }, error.status);
      console.log("internal_error", error instanceof Error ? error.message : String(error));
      return json({ error: "internal_error" }, 500);
    }
  },
};
