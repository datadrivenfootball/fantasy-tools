

(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.DDFValueLink = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const BASIS_KEYS = ["pj1", "pj2", "pj3", "in4", "in2", "in3", "in1"];
  const PACK_AFTER = 6;

  const OVERRIDE_MIN = 0;
  const OVERRIDE_MAX = 100;

  const finite = v => typeof v === "number" && Number.isFinite(v);
  const round1 = v => Math.round(v * 10) / 10;
  const clampWeight = v => Math.min(100, Math.max(1, Math.round(Number(v) || 1)));
  const isAdjustment = entry => !!(entry && typeof entry === "object" && entry.type === "adjustment");

  const clampOverrideValue = v => round1(Math.min(OVERRIDE_MAX, Math.max(OVERRIDE_MIN, v)));
  const clampOverrideDelta = d => round1(Math.min(OVERRIDE_MAX, Math.max(-OVERRIDE_MAX, d)));

  function normalizeEntry(entry) {
    if (isAdjustment(entry)) {
      const delta = Number(entry.delta);
      if (!Number.isFinite(delta) || delta === 0) return null;
      return {type: "adjustment", delta: clampOverrideDelta(delta)};
    }
    if (!finite(entry) || entry < OVERRIDE_MIN) return null;
    return clampOverrideValue(entry);
  }

  const b64 = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const unb64 = text => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), ch => ch.charCodeAt(0));
  function packOverrides(map) {
    const bytes = [];
    Object.keys(map).forEach(key => {
      const k = Number(key);
      const tenths = Math.round(map[key] * 10);
      if (!Number.isInteger(k) || k < 0 || k > 0xFFFFFF || tenths < 0 || tenths > 0xFFFF) return;
      bytes.push((k >> 16) & 255, (k >> 8) & 255, k & 255, (tenths >> 8) & 255, tenths & 255);
    });
    return b64(bytes);
  }
  function unpackOverrides(text) {
    const bytes = unb64(text);
    const out = {};
    for (let i = 0; i + 4 < bytes.length; i += 5) {
      const entry = normalizeEntry(((bytes[i + 3] << 8) | bytes[i + 4]) / 10);
      if (entry !== null) out[String((bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2])] = entry;
    }
    return out;
  }
  function packOverridesWithTypes(map) {
    const bytes = [];
    Object.keys(map).forEach(key => {
      const k = Number(key);
      const entry = map[key];
      const adjustment = isAdjustment(entry);
      const tenths = Math.round((adjustment ? Number(entry.delta) : Number(entry)) * 10);
      if (!Number.isInteger(k) || k < 0 || k > 0xFFFFFF) return;
      if (!Number.isFinite(tenths)) return;

      const packed = Math.min(32767, Math.max(-32768, tenths));
      bytes.push((k >> 16) & 255, (k >> 8) & 255, k & 255, adjustment ? 1 : 0, (packed >> 8) & 255, packed & 255);
    });
    return b64(bytes);
  }
  function unpackOverridesWithTypes(text) {
    const bytes = unb64(text);
    const out = {};
    for (let i = 0; i + 5 < bytes.length; i += 6) {
      const key = String((bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2]);
      const raw = (bytes[i + 4] << 8) | bytes[i + 5];
      const tenths = raw >= 32768 ? raw - 65536 : raw;
      const value = tenths / 10;
      const entry = bytes[i + 3] === 1 ? normalizeEntry({type: "adjustment", delta: value}) : normalizeEntry(value);
      if (entry !== null) out[key] = entry;
    }
    return out;
  }

  function formatBasisParam(rec) {
    if (!rec || typeof rec !== "object" || !rec.mode || rec.mode === "default") return null;
    if (rec.mode === "single") return rec.source ? String(rec.source) : null;
    if (rec.mode !== "blend") return null;
    const sources = Array.isArray(rec.sources) ? rec.sources : Object.keys(rec.weights || {});
    return sources.length ? `blend:${sources.map(key => `${key}.${rec.weights[key]}`).join("_")}` : null;
  }

  const ovPart = (key, entry) => (isAdjustment(entry)
    ? `${key}:${Number(entry.delta) >= 0 ? "+" : ""}${round1(Number(entry.delta))}`
    : `${key}:${entry}`);

  function formatOvParam(map) {
    const keys = Object.keys(map || {});
    if (!keys.length) return null;
    if (keys.some(key => isAdjustment(map[key]))) {
      return keys.length > PACK_AFTER ? `z2:${packOverridesWithTypes(map)}` : keys.map(key => ovPart(key, map[key])).join(",");
    }
    return keys.length > PACK_AFTER ? `z:${packOverrides(map)}` : keys.map(key => `${key}:${map[key]}`).join(",");
  }

  function parseBasisParam(text) {
    if (!text) return null;
    if (text.startsWith("blend:")) {
      const sources = [];
      const weights = {};
      text.slice(6).split("_").forEach(part => {
        const [key, w] = part.split(".");
        if (BASIS_KEYS.includes(key) && Number(w) >= 1) { sources.push(key); weights[key] = clampWeight(w); }
      });
      return sources.length ? {mode: "blend", sources, weights} : null;
    }
    return BASIS_KEYS.includes(text) ? {mode: "single", source: text} : null;
  }

  function parseOvParam(text) {
    if (!text) return null;
    let map = {};
    try {
      if (text.startsWith("z2:")) map = unpackOverridesWithTypes(text.slice(3));
      else if (text.startsWith("z:")) map = unpackOverrides(text.slice(2));
      else text.split(",").forEach(part => {
        const [key, v] = part.split(":");
        if (!/^\d+$/.test(key) || v === undefined || v === "") return;

        if (/^[+-]/.test(v) || /^\s/.test(v)) {
          const entry = normalizeEntry({type: "adjustment", delta: Number(v)});
          if (entry !== null) map[key] = entry;
        } else {
          const entry = normalizeEntry(Number(v));
          if (entry !== null) map[key] = entry;
        }
      });
    } catch (error) { return null; }
    return Object.keys(map).length ? map : null;
  }

  const fail = reason => ({ok: false, reason});

  function parseBasisStrict(text) {
    const t = String(text);
    if (!t.startsWith("blend:")) {
      return BASIS_KEYS.includes(t) ? {ok: true, basis: {mode: "single", source: t}}
        : fail(`"${t}" is not a source (${BASIS_KEYS.join(", ")})`);
    }
    const body = t.slice(6);
    if (!body) return fail("the blend names no source");
    const sources = [];
    const weights = {};
    for (const part of body.split("_")) {
      const m = /^([a-z]+)\.(\d{1,3})$/.exec(part);
      if (!m) return fail(`"${part}" is not <source>.<whole percent>`);
      const key = m[1];
      const weight = Number(m[2]);
      if (!BASIS_KEYS.includes(key)) return fail(`"${key}" is not a source (${BASIS_KEYS.join(", ")})`);
      if (weights[key] !== undefined) return fail(`"${key}" is in the blend twice`);
      if (weight < 1 || weight > 100) return fail(`"${part}": a weight is a whole percent from 1 to 100`);
      sources.push(key);
      weights[key] = weight;
    }
    return {ok: true, basis: {mode: "blend", sources, weights}};
  }

  function strictEntry(adjustment, value) {
    if (!Number.isFinite(value)) return null;
    if (adjustment) {
      if (value === 0 || Math.abs(value) > OVERRIDE_MAX) return null;
      return normalizeEntry({type: "adjustment", delta: value});
    }
    if (value < OVERRIDE_MIN || value > OVERRIDE_MAX) return null;
    return normalizeEntry(value);
  }
  function unpackStrict(text, width) {
    const prefix = width === 6 ? "z2" : "z";
    if (!/^[A-Za-z0-9_-]+$/.test(text)) return fail(`the packed ${prefix}: overrides are not base64url`);
    let bytes;
    try { bytes = unb64(text); } catch (error) { return fail(`the packed ${prefix}: overrides are not base64url`); }
    if (!bytes.length || bytes.length % width) return fail(`the packed ${prefix}: overrides are not whole ${width}-byte entries`);
    const out = {};
    for (let i = 0; i < bytes.length; i += width) {
      const key = String((bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2]);
      let adjustment = false;
      let tenths;
      if (width === 5) {
        tenths = (bytes[i + 3] << 8) | bytes[i + 4];
      } else {
        const type = bytes[i + 3];
        if (type !== 0 && type !== 1) return fail(`player ${key}: override type ${type} is not 0 (value) or 1 (adjustment)`);
        adjustment = type === 1;
        const raw = (bytes[i + 4] << 8) | bytes[i + 5];
        tenths = raw >= 32768 ? raw - 65536 : raw;
      }
      if (out[key] !== undefined) return fail(`player ${key} is overridden twice`);
      const entry = strictEntry(adjustment, tenths / 10);
      if (entry === null) return fail(`player ${key}: ${adjustment ? "an adjustment of " : ""}${tenths / 10} is not an override on the 0 to 100 scale`);
      out[key] = entry;
    }
    return {ok: true, overrides: out};
  }

  function parseOvStrict(text) {
    const t = String(text);
    if (t.startsWith("z2:")) return unpackStrict(t.slice(3), 6);
    if (t.startsWith("z:")) return unpackStrict(t.slice(2), 5);
    const out = {};
    for (const part of t.split(",")) {
      if (!part) return fail("an override is empty (a stray comma)");

      const m = /^(\d{1,8}):([+\- ]?)(\d+(?:\.\d+)?)$/.exec(part);
      if (!m) return fail(`"${part}" is not <player_key>:<value> or <player_key>:+<delta>`);
      const key = String(Number(m[1]));
      if (out[key] !== undefined) return fail(`player ${key} is overridden twice`);
      const entry = strictEntry(m[2] !== "", (m[2] === "-" ? -1 : 1) * Number(m[3]));
      if (entry === null) return fail(`"${part}" is not an override on the 0 to 100 scale (an adjustment is not 0)`);
      out[key] = entry;
    }
    return {ok: true, overrides: out};
  }

  function readValueContext(params, options) {
    const get = name => {
      if (!params) return null;
      const v = typeof params.get === "function" ? params.get(name) : params[name];
      return v === undefined || v === null ? null : String(v);
    };
    const basisText = get("basis");
    const ovText = get("ov");
    const complete = get("valuecontext") === "1";
    const unread = [];
    const reasons = {};
    let basis = null;
    let overrides = null;
    if (options && options.strict) {
      if (basisText) {
        const read = parseBasisStrict(basisText);
        if (read.ok) basis = read.basis;
        else { unread.push("basis"); reasons.basis = read.reason; }
      }
      if (ovText) {
        const read = parseOvStrict(ovText);
        if (read.ok) overrides = read.overrides;
        else { unread.push("ov"); reasons.ov = read.reason; }
      }
    } else {
      basis = parseBasisParam(basisText);
      overrides = parseOvParam(ovText);
      if (basisText && !basis) unread.push("basis");
      if (ovText && !overrides) unread.push("ov");
    }
    return {present: Boolean(complete || basisText || ovText), complete, basisText, ovText, basis, overrides, unread, reasons};
  }

  return {
    BASIS_KEYS, PACK_AFTER, OVERRIDE_MIN, OVERRIDE_MAX,
    normalizeEntry, isAdjustment, clampWeight,
    packOverrides, unpackOverrides, packOverridesWithTypes, unpackOverridesWithTypes,
    formatBasisParam, formatOvParam, parseBasisParam, parseOvParam, parseBasisStrict, parseOvStrict, readValueContext,
  };
});
