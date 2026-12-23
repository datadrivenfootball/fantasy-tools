/* Injury status rule (public week-12 site): a status shows only when the copy is dated and at most 6 days old, and only
 * when the player key, NFL team and position all match the row. No status means no chip, never "healthy". The week-12
 * copy is frozen (status.frozen): its age is measured at its own date, so the chips stay as they were that week. */
(function (root) {
  "use strict";
  const finite = value => typeof value === "number" && Number.isFinite(value);

  const STATUS_MAX_AGE_DAYS = 6;
  const DAY_MS = 24 * 60 * 60 * 1000;
  const statusDay = ms => new Intl.DateTimeFormat("en-US", {month: "short", day: "numeric", timeZone: "UTC"}).format(new Date(ms));

  function statusFreshness(status, nowMs) {
    const at = status && typeof status.as_of === "string" ? Date.parse(status.as_of) : NaN;
    if (status && status.frozen && Number.isFinite(at)) nowMs = at;
    if (!Number.isFinite(at) || !finite(nowMs)) {
      return {shown: false, asOf: null, ageDays: null, label: null, text: "Injury status is not shown: the status copy has no date."};
    }
    const ageDays = Math.max(0, (nowMs - at) / DAY_MS);
    const day = statusDay(at);
    const daily = status.by_id;
    if (at > nowMs || ageDays > STATUS_MAX_AGE_DAYS) {
      const old = Math.floor(ageDays);
      return {shown: false, asOf: status.as_of, ageDays, label: null,
        text: `Injury status is not shown: the latest status is from ${day}, ${old} day${old === 1 ? "" : "s"} old.`};
    }
    const dated = daily ? `${day}, ${new Date(at).toISOString().slice(11, 16)} UTC` : day;
    return {shown: true, asOf: status.as_of, ageDays, byId: daily,
      label: `Injury status as of ${dated}`, text: `Injury status as of ${dated}.`};
  }

  function statusOf(row, freshness) {
    if (!freshness || !freshness.shown || !row) return null;
    if (freshness.byId) {
      const p = freshness.byId[String(row.player_key)];
      const team = t => ({JAC: "JAX", LAR: "LA", WSH: "WAS", LVR: "LV"}[t] || t);
      if (!p || !row.team || team(p.team) !== team(row.team) || p.pos !== row.pos) return null;
      return ["Questionable", "Doubtful", "Out", "IR", "PUP", "Sus"].includes(p.injury_status) ? p.injury_status : null;
    }
    return row.injury_status && !["Active", "Inactive"].includes(row.injury_status) ? row.injury_status : null;
  }
  const api = {STATUS_MAX_AGE_DAYS, statusFreshness, statusOf};
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  root.DDFStatusRule = api;
})(typeof globalThis !== "undefined" ? globalThis : typeof self !== "undefined" ? self : this);
