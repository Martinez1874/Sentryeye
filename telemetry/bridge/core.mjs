// Pure logic of the CentryAlert bridge: turns Fleet Telemetry values into app state and alert events.

/** Streaming configuration sent to each vehicle (interval_seconds = maximum frequency; values are sent only on change). */
export const TELEMETRY_FIELDS = {
  // Seguridad: al instante, solo cuando cambian (no despiertan el coche por reloj).
  SentryMode: { interval_seconds: 10 },
  Locked: { interval_seconds: 10 },
  // Periódicos a 10 min mientras el coche está despierto (prueba: si impide dormir, subirlos o quitarlos).
  Soc: { interval_seconds: 600 },
  InsideTemp: { interval_seconds: 600 },
  OutsideTemp: { interval_seconds: 600 },
  TpmsPressureFl: { interval_seconds: 600 },
  TpmsPressureFr: { interval_seconds: 600 },
  TpmsPressureRl: { interval_seconds: 600 },
  TpmsPressureRr: { interval_seconds: 600 },
};

const MOTION_COOLDOWN_MS = 60_000;

/** Unwraps the different JSON shapes a decoded value can arrive in (number, string, {xxxValue: ...}). */
export function unwrap(value) {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const keys = Object.keys(value);
    if (keys.length === 1) return unwrap(value[keys[0]]);
    if ('value' in value) return unwrap(value.value);
  }
  return value;
}

export function toNumber(value) {
  const v = unwrap(value);
  const n = typeof v === 'number' ? v : typeof v === 'string' ? Number.parseFloat(v) : NaN;
  return Number.isFinite(n) ? n : undefined;
}

export function toBool(value) {
  const v = unwrap(value);
  if (typeof v === 'boolean') return v;
  if (typeof v === 'string') {
    if (/^(true|1|locked)$/i.test(v)) return true;
    if (/^(false|0|unlocked)$/i.test(v)) return false;
  }
  if (typeof v === 'number') return v !== 0;
  return undefined;
}

/** Normalises SentryModeState (e.g. "SentryModeStateAware") to off | idle | armed | aware | panic | quiet. */
export function sentryState(value) {
  const v = String(unwrap(value) ?? '').toLowerCase();
  for (const s of ['panic', 'aware', 'armed', 'quiet', 'idle', 'off']) if (v.endsWith(s) || v === s) return s;
  return undefined;
}

const round1 = n => Math.round(n * 10) / 10;

/**
 * Applies one telemetry field to the per-vehicle memory and returns { state, events }.
 * `mem` is mutated: { locked, sentry, lastMotion }. Events are only produced on real transitions.
 */
export function applyField(mem, field, rawValue, now = Date.now()) {
  const state = {};
  const events = [];
  const ev = (kind, title, description) => events.push({ kind, title, description, time: now });

  switch (field) {
    case 'Locked': {
      const locked = toBool(rawValue);
      if (locked === undefined) break;
      if (mem.locked !== undefined && mem.locked !== locked) {
        locked ? ev('LOCKED', 'Vehículo bloqueado', 'El vehículo se ha bloqueado.')
               : ev('UNLOCKED', 'Vehículo desbloqueado', 'El vehículo se ha desbloqueado.');
      }
      mem.locked = locked;
      state.locked = locked;
      break;
    }
    case 'SentryMode': {
      const s = sentryState(rawValue);
      if (!s) break;
      const prev = mem.sentry;
      const on = s !== 'off';
      if (prev !== undefined && prev !== s) {
        if (prev === 'off' && on) ev('SENTRY_ON', 'Modo Centinela activado', 'El vehículo está vigilando su entorno.');
        if (prev !== 'off' && !on) ev('SENTRY_OFF', 'Modo Centinela desactivado', 'El Modo Centinela se ha desactivado.');
        if (s === 'panic') ev('ALARM', '¡Alarma de seguridad!', 'Se ha disparado la alarma del vehículo.');
        if (s === 'aware' && (!mem.lastMotion || now - mem.lastMotion > MOTION_COOLDOWN_MS)) {
          mem.lastMotion = now;
          ev('MOTION', 'Movimiento detectado', 'El Modo Centinela ha detectado movimiento cerca del vehículo.');
        }
      }
      mem.sentry = s;
      state.sentry_mode = on;
      state.sentry_state = s;
      break;
    }
    case 'Soc': { const n = toNumber(rawValue); if (n !== undefined) state.battery_level = Math.round(n); break; }
    case 'InsideTemp': { const n = toNumber(rawValue); if (n !== undefined) state.inside_temp = round1(n); break; }
    case 'OutsideTemp': { const n = toNumber(rawValue); if (n !== undefined) state.outside_temp = round1(n); break; }
    case 'TpmsPressureFl': { const n = toNumber(rawValue); if (n !== undefined) state.tpms_fl = round1(n); break; }
    case 'TpmsPressureFr': { const n = toNumber(rawValue); if (n !== undefined) state.tpms_fr = round1(n); break; }
    case 'TpmsPressureRl': { const n = toNumber(rawValue); if (n !== undefined) state.tpms_rl = round1(n); break; }
    case 'TpmsPressureRr': { const n = toNumber(rawValue); if (n !== undefined) state.tpms_rr = round1(n); break; }
    default: break;
  }
  return { state, events };
}

/** Connectivity record → online flag. */
export function connectivityOnline(payload) {
  const status = String(payload?.Status ?? payload?.status ?? '').toLowerCase();
  if (status.includes('disconnect')) return false;
  if (status.includes('connect')) return true;
  return undefined;
}

/** Parses an MQTT topic: telemetry/<VIN>/v/<field> | telemetry/<VIN>/connectivity | telemetry/<VIN>/alerts/<name>/current */
export function parseTopic(topic) {
  const parts = topic.split('/');
  if (parts.length < 3 || !/^[A-HJ-NPR-Z0-9]{17}$/.test(parts[1])) return null;
  return { vin: parts[1], kind: parts[2], name: parts[3] };
}

/** Builds the Fleet Telemetry configuration request body for one vehicle. */
export function telemetryConfigBody(vin, { hostname, port, ca }, now = Date.now()) {
  return {
    vins: [vin],
    config: {
      hostname,
      port: Number(port),
      ca,
      exp: Math.floor(now / 1000) + 360 * 86400,
      fields: TELEMETRY_FIELDS,
    },
  };
}

/** True if Tesla accepted the configuration for this VIN (not listed in skipped_vehicles). */
export function configAccepted(vin, response) {
  const r = response?.response ?? response;
  if (!r || typeof r !== 'object') return false;
  const skipped = r.skipped_vehicles ?? {};
  const isSkipped = Object.values(skipped).some(list => Array.isArray(list) && list.includes(vin));
  return !isSkipped && (r.updated_vehicles === undefined || Number(r.updated_vehicles) > 0);
}
