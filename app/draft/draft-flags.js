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

  // Features that are on by default for the current milestone (JEG-1960).
  // Snake, opponents and nominations are finished and on by default.
  // news: injury flag display (JEG-1675 part 2), on by default since JEG-2342.
  var DEFAULT_ON = ['opponents', 'nominations', 'snake', 'news'];
  // Fast lookup set for encode().
  var DEFAULT_ON_SET = new Set(DEFAULT_ON);

  /**
   * Parse a beta query value (e.g. "opponents,nominations") into a Flags object.
   *
   * Special token: "none" turns off all DEFAULT_ON features and sets flags.none = true
   * when no other named flags are present. Use ?beta=none as an emergency kill-switch.
   * Old links that carry beta=snake,opponents,... still work (those flags are already on
   * by default; they are simply re-added to the default set).
   *
   * @param {string|null|undefined} value - raw ?beta= value from URLSearchParams
   * @returns {{ isOn: Function, unknowns: string[], on: Set<string>, none: boolean }}
   */
  function fromQuery(value) {
    var on = new Set(DEFAULT_ON.filter(function (n) { return KNOWN.has(n); }));
    var noneMode = false;
    var unknowns = [];

    if (value && typeof value === 'string') {
      var parts = value.split(',');
      // First pass: detect the 'none' sentinel.
      for (var i = 0; i < parts.length; i++) {
        if (parts[i].trim() === 'none') { noneMode = true; break; }
      }
      // 'none' clears all DEFAULT_ON flags before processing named additions.
      if (noneMode) on.clear();

      parts.forEach(function (raw) {
        var name = raw.trim();
        if (!name || name === 'none') return;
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

    // none is true only when 'none' was set AND no flags were explicitly re-added.
    return makeFlags(on, unknowns, noneMode && on.size === 0);
  }

  /**
   * Build a Flags object from a decoded string (from encode()).
   * @param {string} str
   * @returns {{ isOn: Function, unknowns: string[], on: Set<string>, none: boolean }}
   */
  function decode(str) {
    return fromQuery(str);
  }

  /**
   * Encode a Flags object to a string suitable for ?beta= or the save link.
   *
   * Rules:
   * - When a DEFAULT_ON flag is off, returns 'none' and every flag that is on
   *   ('none', 'none,snake'), so what is off stays off after a save.
   * - Otherwise, only flags NOT in DEFAULT_ON are written (default-on flags are
   *   implicit and kept out of links to stay clean).
   * - Returns '' when every on flag is a default.
   *
   * @param {{ on: Set<string>, none: boolean }} flags
   * @returns {string}
   */
  function encode(flags) {
    if (!flags || !flags.on) return '';
    if (DEFAULT_ON.some(function (n) { return !flags.on.has(n); })) return ['none'].concat(Array.from(flags.on).sort()).join(',');
    // Only encode non-default extras; sort for a stable, canonical string.
    var extras = Array.from(flags.on).filter(function (n) { return !DEFAULT_ON_SET.has(n); }).sort();
    return extras.join(',');
  }

  // ------------------------------------------------------------------ private

  function makeFlags(on, unknowns, none) {
    return {
      on: on,
      unknowns: unknowns,
      /** true only when ?beta=none was used with no other flags: the emergency kill-switch. */
      none: !!none,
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
    DEFAULT_ON_SET: DEFAULT_ON_SET,
    fromQuery: fromQuery,
    encode: encode,
    decode: decode,
    betaFromLink: betaFromLink
  };
}));
