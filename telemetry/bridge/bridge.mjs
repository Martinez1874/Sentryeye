// CentryAlert bridge: MQTT (fleet-telemetry) → Cloudflare Worker, plus vehicle streaming configuration.
import fs from 'node:fs';
import https from 'node:https';
import mqtt from 'mqtt';
import { applyField, connectivityOnline, parseTopic, telemetryConfigBody, configAccepted } from './core.mjs';

const env = process.env;
for (const key of ['WORKER_URL', 'BRIDGE_SECRET', 'TELEMETRY_HOSTNAME', 'TELEMETRY_PORT']) {
  if (!env[key]) { console.error(`Falta la variable ${key} en .env`); process.exit(1); }
}
const WORKER = env.WORKER_URL.replace(/\/$/, '');
const STATE_FILE = env.STATE_FILE || '/data/bridge-state.json';
const FLUSH_MS = 20_000;
const JOBS_MS = 5 * 60_000;

const log = (...a) => console.log(new Date().toISOString(), ...a);

// ---- per-vehicle memory (persisted so a restart does not fire false alerts) ----
let memory = {};
try { memory = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8')); } catch { memory = {}; }
let saveTimer = null;
function saveMemory() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try { fs.writeFileSync(STATE_FILE, JSON.stringify(memory)); } catch (e) { log('No se pudo guardar el estado', e.message); }
  }, 2000);
}

// ---- Worker calls ----
async function worker(path, body) {
  const res = await fetch(`${WORKER}${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { authorization: `Bearer ${env.BRIDGE_SECRET}`, 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  if (!res.ok) throw new Error(`Worker ${path} → ${res.status} ${text.slice(0, 200)}`);
  return text ? JSON.parse(text) : {};
}

// ---- batching of state; events go out immediately ----
const pending = new Map(); // vin -> state
let flushTimer = null;
function queueState(vin, state) {
  if (!Object.keys(state).length) return;
  pending.set(vin, { ...(pending.get(vin) || {}), ...state });
  if (!flushTimer) flushTimer = setTimeout(flush, FLUSH_MS);
}
async function flush() {
  flushTimer = null;
  const batch = [...pending.entries()];
  pending.clear();
  for (const [vin, state] of batch) {
    try { await worker('/v1/telemetry/ingest', { vin, state, events: [] }); }
    catch (e) { log('Error enviando estado', vin.slice(-4), e.message); pending.set(vin, { ...state, ...(pending.get(vin) || {}) }); }
  }
  if (pending.size && !flushTimer) flushTimer = setTimeout(flush, FLUSH_MS * 3);
}
async function sendEvents(vin, events, state) {
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      const r = await worker('/v1/telemetry/ingest', { vin, state, events });
      log(`Alerta ${events.map(e => e.kind).join(',')} …${vin.slice(-4)} → ${r.events_sent ?? 0} notificaciones`);
      return;
    } catch (e) {
      log('Error enviando alerta, reintento', attempt, e.message);
      await new Promise(r => setTimeout(r, attempt * 2000));
    }
  }
}

// ---- MQTT ----
const client = mqtt.connect(env.MQTT_URL || 'mqtt://mosquitto:1883', { clientId: 'centryalert-bridge', reconnectPeriod: 5000 });
client.on('connect', () => {
  log('Conectado a MQTT');
  client.subscribe(['telemetry/+/v/+', 'telemetry/+/connectivity'], { qos: 1 });
});
client.on('error', e => log('MQTT error', e.message));
client.on('message', (topic, payload) => {
  const t = parseTopic(topic);
  if (!t) return;
  let value;
  try { value = JSON.parse(payload.toString()); } catch { value = payload.toString(); }
  const mem = (memory[t.vin] ||= {});
  if (t.kind === 'connectivity') {
    const online = connectivityOnline(value);
    if (online !== undefined) queueState(t.vin, { online });
    return;
  }
  if (t.kind !== 'v' || !t.name) return;
  const { state, events } = applyField(mem, t.name, value);
  saveMemory();
  if (events.length) sendEvents(t.vin, events, state);
  else queueState(t.vin, state);
});

// ---- Vehicle streaming configuration (signed by the local tesla-proxy with the private key) ----
function caBundle() {
  return fs.readFileSync(env.CA_FILE || '/certs/ca.pem', 'utf8').trim();
}

function postJson(url, token, body, insecure) {
  return new Promise((resolve) => {
    const u = new URL(url);
    const data = JSON.stringify(body);
    const req = https.request({
      hostname: u.hostname, port: u.port || 443, path: u.pathname, method: 'POST',
      rejectUnauthorized: !insecure, timeout: 30_000,
      headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json', 'content-length': Buffer.byteLength(data) },
    }, res => {
      let text = '';
      res.on('data', c => (text += c));
      res.on('end', () => { let json; try { json = JSON.parse(text); } catch { json = { raw: text.slice(0, 300) }; } resolve({ status: res.statusCode, json }); });
    });
    req.on('error', e => resolve({ status: 0, json: { error: e.message } }));
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.end(data);
  });
}

async function configureVehicles() {
  let jobs = [];
  try { ({ jobs = [] } = await worker('/v1/telemetry/jobs')); }
  catch (e) { log('No se pudieron pedir trabajos', e.message); return; }
  if (!jobs.length) return;
  let ca;
  try { ca = caBundle(); } catch { log('Falta certs/ca.pem: ejecuta scripts/copy-dsm-cert.sh'); return; }
  for (const job of jobs) {
    const body = telemetryConfigBody(job.vin, { hostname: env.TELEMETRY_HOSTNAME, port: env.TELEMETRY_PORT, ca });
    const attempts = [];
    // 1) Vía proxy (firma con la clave privada). 2) Directo a Fleet API (vehículos antiguos sin protocolo de comandos).
    const viaProxy = await postJson(`${env.PROXY_URL || 'https://tesla-proxy:4444'}/api/1/vehicles/fleet_telemetry_config`, job.access_token, body, true);
    attempts.push({ via: 'proxy', status: viaProxy.status, response: viaProxy.json });
    let ok = viaProxy.status === 200 && configAccepted(job.vin, viaProxy.json);
    if (!ok) {
      const direct = await postJson(`${job.audience}/api/1/vehicles/fleet_telemetry_config`, job.access_token, body, false);
      attempts.push({ via: 'direct', status: direct.status, response: direct.json });
      ok = direct.status === 200 && configAccepted(job.vin, direct.json);
    }
    log(`Configuración de telemetría …${job.vin.slice(-4)}: ${ok ? 'ACEPTADA' : 'RECHAZADA'}`, JSON.stringify(attempts).slice(0, 600));
    try { await worker('/v1/telemetry/jobs/result', { vin: job.vin, ok, detail: attempts }); }
    catch (e) { log('No se pudo informar del resultado', e.message); }
  }
}

setTimeout(configureVehicles, 30_000);
setInterval(configureVehicles, JOBS_MS);
log(`Puente CentryAlert iniciado → ${WORKER} · coche → ${env.TELEMETRY_HOSTNAME}:${env.TELEMETRY_PORT}`);
