export interface Env {
  DB: D1Database;
  TESLA_CLIENT_ID: string;
  TESLA_CLIENT_SECRET: string;
  TESLA_REDIRECT_URI: string;
  TESLA_AUDIENCE: string;
  CENTRYALERT_ENCRYPTION_KEY: string;
}

const TESLA_AUTHORIZE = "https://auth.tesla.com/oauth2/v3/authorize";
const TESLA_TOKEN = "https://fleet-auth.prd.vn.cloud.tesla.com/oauth2/v3/token";
const APP_CALLBACK = "sentryalert://oauth/callback";
const SCOPES = "openid offline_access vehicle_device_data";

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function html(title: string, message: string, status = 200): Response {
  const safeTitle = title.replace(/[&<>"]/g, "");
  const safeMessage = message.replace(/[&<>"]/g, "");
  return new Response(`<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${safeTitle}</title><body style="font:16px system-ui;max-width:640px;margin:12vh auto;padding:24px;color:#171717"><h1>${safeTitle}</h1><p>${safeMessage}</p></body></html>`, {
    status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

function appReturnPage(result: "success" | "error"): Response {
  const target = `${APP_CALLBACK}?result=${result}`;
  const heading = result === "success" ? "SentryAlert conectado" : "No se pudo conectar Tesla";
  const message = result === "success"
    ? "La autorización se ha guardado. Volviendo a SentryAlert…"
    : "La autorización no se ha completado. Vuelve a SentryAlert e inténtalo de nuevo.";
  return new Response(`<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${heading}</title><body style="font:16px system-ui;max-width:640px;margin:12vh auto;padding:24px;color:#171717"><h1>${heading}</h1><p>${message}</p><a href="${target}" style="display:inline-block;padding:14px 20px;background:#e82127;color:white;border-radius:8px;text-decoration:none">Abrir SentryAlert</a><script>window.location.href="${target}";</script></body></html>`, {
    status: 200, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

function randomToken(bytes = 32): string {
  const data = crypto.getRandomValues(new Uint8Array(bytes));
  return btoa(String.fromCharCode(...data)).replace(/\\+/g, "-").replace(/\\//g, "_").replace(/=+$/g, "");
}

function decodeBase64(value: string): Uint8Array {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(normalized + "=".repeat((4 - normalized.length % 4) % 4));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

async function encryptTokens(env: Env, ownerId: string, tokens: unknown): Promise<string> {
  const rawKey = decodeBase64(env.CENTRYALERT_ENCRYPTION_KEY);
  if (rawKey.byteLength !== 32) throw new Error("Encryption key must decode to 32 bytes");
  const key = await crypto.subtle.importKey("raw", rawKey, "AES-GCM", false, ["encrypt"]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const plaintext = new TextEncoder().encode(JSON.stringify(tokens));
  const ciphertext = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: new TextEncoder().encode(ownerId) },
    key,
    plaintext,
  );
  const combined = new Uint8Array(iv.length + ciphertext.byteLength);
  combined.set(iv);
  combined.set(new Uint8Array(ciphertext), iv.length);
  return btoa(String.fromCharCode(...combined));
}

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("");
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
  const expiresAt = Math.floor(Date.now() / 1000) + 600;
  await env.DB.prepare(
    "INSERT INTO sentry_oauth_states (state, owner_id, expires_at) VALUES (?, ?, ?)",
  ).bind(state, ownerId, expiresAt).run();

  const url = new URL(TESLA_AUTHORIZE);
  url.searchParams.set("response_type", "code");
  url.searchParams.set("client_id", env.TESLA_CLIENT_ID);
  url.searchParams.set("redirect_uri", env.TESLA_REDIRECT_URI);
  url.searchParams.set("scope", SCOPES);
  url.searchParams.set("state", state);
  url.searchParams.set("locale", "es-ES");
  return Response.redirect(url.toString(), 302);
}

async function handleCallback(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const providerError = url.searchParams.get("error");
  if (providerError) return appReturnPage("error");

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
  const tokenData = await tokenResponse.json() as Record<string, unknown>;
  if (!tokenResponse.ok || typeof tokenData.access_token !== "string") {
    return appReturnPage("error");
  }

  const encrypted = await encryptTokens(env, session.owner_id, tokenData);
  const expiresIn = typeof tokenData.expires_in === "number" ? tokenData.expires_in : 3600;
  await env.DB.prepare(
    `INSERT INTO sentry_tesla_credentials (owner_id, tokens_encrypted, access_expires_at, updated_at)
     VALUES (?, ?, ?, ?)
     ON CONFLICT(owner_id) DO UPDATE SET
       tokens_encrypted = excluded.tokens_encrypted,
       access_expires_at = excluded.access_expires_at,
       updated_at = excluded.updated_at`,
  ).bind(session.owner_id, encrypted, now + expiresIn, now).run();

  return appReturnPage("success");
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
    vehicle_data_available: false,
    authorized_at: credential.updated_at,
    access_token_expires_at: credential.access_expires_at,
  });
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    try {
      if (request.method === "GET" && url.pathname === "/health") {
        return json({ ok: true, service: "SentryAlert API" });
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
      if (request.method === "GET" && url.pathname === "/oauth/start") {
        if (!env.TESLA_CLIENT_ID || !env.TESLA_CLIENT_SECRET || !env.TESLA_REDIRECT_URI || !env.TESLA_AUDIENCE || !env.CENTRYALERT_ENCRYPTION_KEY) {
          return json({ error: "server_configuration_incomplete" }, 503);
        }
        return await handleStart(request, env);
      }
      if (request.method === "GET" && url.pathname === "/oauth/callback") {
        return await handleCallback(request, env);
      }
      return json({ error: "not_found" }, 404);
    } catch {
      return json({ error: "internal_error" }, 500);
    }
  },
};
