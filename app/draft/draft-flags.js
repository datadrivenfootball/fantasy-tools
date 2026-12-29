/**
 * Draft tool feature flags (JEG-1958, W2).
 *
 * Usage:
 *   const F = require('./app/draft/draft-flags.js');
 *   const flags = F.fromQuery('opponents,nominations');
 *   flags.isOn('opponents');   // true
 *   flags.isOn('snake');       // false
 *
 * The `beta` query value is a comma-separated list of feature names.
 * Unknown names are skipped and collected in `unknowns`.
 *
 * encode/decode helpers let the link codec carry flags across saves:
 *   const str = F.encode(flags);           // "nominations,opponents" (sorted)
 *   const flags2 = F.decode(str);
 */

(function (root, factory) {
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = factory();
  } else {
    root.DraftFlags = factory();
  }
}(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  // Known feature names. Add here when a new phase introduces a flag.
  var KNOWN = new Set(['opponents', 'nominations', 'snake', 'news']);

  // Features that are on by default for the current milestone.
  // Empty until a milestone's last ticket switches a feature on.
  var DEFAULT_ON = [];

  /**
   * Parse a beta query value (e.g. "opponents,nominations") into a Flags object.
   * @param {string|null|undefined} value - raw ?beta= value from URLSearchParams
   * @returns {{ isOn: Function, unknowns: string[], on: Set<string> }}
   */
  function fromQuery(value) {
    var on = new Set(DEFAULT_ON.filter(function (n) { return KNOWN.has(n); }));
    var unknowns = [];

    if (value && typeof value === 'string') {
      value.split(',').forEach(function (raw) {
        var name = raw.trim();
        if (!name) return;
        if (KNOWN.has(name)) {
          on.add(name);
        } else {
          unknowns.push(name);
        }
      });
    }

    if (unknowns.length > 0) {
      // Report to console so developers notice; never throws.
      if (typeof console !== 'undefined' && console.warn) {
        console.warn('[draft-flags] unknown beta flag(s):', unknowns.join(', '));
      }
    }

    return makeFlags(on, unknowns);
  }

  /**
   * Build a Flags object from a decoded string (from encode()).
   * @param {string} str
   * @returns {{ isOn: Function, unknowns: string[], on: Set<string> }}
   */
  function decode(str) {
    return fromQuery(str);
  }

  /**
   * Encode a Flags object (or any object with an `on` Set) to a string
   * suitable for the ?beta= query value or for embedding in the save link.
   * Returns '' if no flags are on.
   * @param {{ on: Set<string> }} flags
   * @returns {string}
   */
  function encode(flags) {
    if (!flags || !flags.on || flags.on.size === 0) return '';
    // Sort for a stable, canonical string.
    var names = Array.from(flags.on).sort();
    return names.join(',');
  }

  // ------------------------------------------------------------------ private

  function makeFlags(on, unknowns) {
    return {
      on: on,
      unknowns: unknowns,
      /**
       * @param {string} name - feature name
       * @returns {boolean}
       */
      isOn: function (name) {
        return on.has(name);
      }
    };
  }

  /**
   * Extract the raw beta string from a link text (URL or bare fragment).
   * Checks ?beta= (full URL query) first, then &beta= inside a fragment.
   * Returns the raw (URL-encoded) value string if the key is present, or null if absent.
   * Never returns a value that could be an HTML injection vector; callers pass the
   * result to fromQuery/decode which filter to KNOWN names only.
   * @param {string} text - a full URL, a bare fragment ("#s=...&beta=..."), or any string
   * @returns {string|null}
   */
  function betaFromLink(text) {
    var str = String(text || "");
    // Check ?beta= or &beta= in the query portion (before any fragment)
    var hashIdx = str.indexOf("#");
    var queryPart = hashIdx !== -1 ? str.slice(0, hashIdx) : str;
    var qm = /[?&]beta=([^&#]*)/.exec(queryPart);
    if (qm) {
      try { return decodeURIComponent(qm[1]); } catch (e) { return ""; }
    }
    // Check &beta= (or beta= at fragment start) inside the fragment.
    // Strip trailing punctuation the way decodeLink does: the fragment may end
    // with "." or other punctuation (e.g. a pasted link with a trailing period).
    var frag = hashIdx !== -1 ? str.slice(hashIdx) : "";
    var hm = /(?:^#|&)beta=([^&]*)/.exec(frag);
    if (hm) {
      try { return decodeURIComponent(hm[1]).replace(/[^A-Za-z0-9_-]+$/, ""); } catch (e) { return ""; }
    }
    return null; // beta key not present in the link
  }

  return {
    KNOWN: KNOWN,
    DEFAULT_ON: DEFAULT_ON,
    fromQuery: fromQuery,
    encode: encode,
    decode: decode,
    betaFromLink: betaFromLink
  };
}));
