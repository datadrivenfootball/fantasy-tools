// ESPN: public leagues by league ID, no cookies (private leagues need the later
// browser-extension step). Read-only.
import { AppError, Fetch, getJSON } from "./errors.ts";
import { closestSize, DdfSettings, FreeAgent, int, LeagueSummary, Missing, num, pts, settleWeek, SUMMARY_VERSION, TeamSummary, Transaction } from "./shape.ts";

const API = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/";

// deno-lint-ignore no-explicit-any
type J = any;

// Mirrors app/next/espn-import.js.
export const PRO_TEAM: Record<number, string> = {
  1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET", 9: "GB", 10: "TEN", 11: "IND", 12: "KC",
  13: "LV", 14: "LAR", 15: "MIA", 16: "MIN", 17: "NE", 18: "NO", 19: "NYG", 20: "NYJ", 21: "PHI", 22: "ARI", 23: "PIT",
  24: "LAC", 25: "SF", 26: "SEA", 27: "TB", 28: "WAS", 29: "CAR", 30: "JAX", 33: "BAL", 34: "HOU",
};
const POS: Record<number, string> = { 1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "DEF" };
const SLOT = { QB: 0, RB: 2, RBWR: 3, WR: 4, WRTE: 5, TE: 6, OP: 7, DST: 16, K: 17, BENCH: 20, IR: 21, FLEX: 23 };
const SLOT_NAME: Record<number, string> = {
  0: "QB", 2: "RB", 3: "RB/WR", 4: "WR", 5: "WR/TE", 6: "TE", 7: "OP", 16: "D/ST", 17: "K", 20: "BN", 21: "IR", 23: "FLEX",
};
const REC_STAT = 53;

export function espnSeasonNow(now = new Date()) {
  return now.getUTCMonth() < 2 ? now.getUTCFullYear() - 1 : now.getUTCFullYear();
}

export function parseEspnLeagueId(text: string): { id: string; season: number | null } | null {
  const t = String(text || "").trim();
  const season = /[?&]seasonId=(\d{4})\b/i.exec(t);
  const m = /[?&]leagueId=(\d{1,12})\b/i.exec(t) || /^(\d{4,12})$/.exec(t.replace(/[?#].*$/, "").replace(/\/+$/, ""));
  return m ? { id: m[1], season: season ? Number(season[1]) : null } : null;
}

function recPoints(lg: J) {
  const items = lg?.settings?.scoringSettings?.scoringItems;
  const item = (Array.isArray(items) ? items : []).find((s: J) => s && s.statId === REC_STAT);
  return item ? { points: Number(item.points) || 0, te: item.pointsOverrides && Number(item.pointsOverrides[SLOT.TE]) } : { points: 0, te: NaN };
}

// app/next/espn-import.js settingsOf, server side (tests pin parity with the site's copy).
export function espnDdfSettings(lg: J): DdfSettings | null {
  if (!lg || !lg.settings) return null;
  const c = lg.settings.rosterSettings?.lineupSlotCounts;
  const counts = c && typeof c === "object" ? c : null;
  const n = (k: keyof typeof SLOT) => {
    const v = Number((counts || {})[SLOT[k]]);
    return isFinite(v) && v > 0 ? Math.floor(v) : 0;
  };
  const rec = recPoints(lg).points;
  const out: DdfSettings = { scoring: rec >= 1 ? "ppr" : rec >= 0.5 ? "half_ppr" : "standard", superflex: false };
  const roster: Record<string, number> = { QB: n("QB"), RB: n("RB"), WR: n("WR"), TE: n("TE"), FLEX: n("FLEX") + n("RBWR") + n("WRTE"), BENCH: n("BENCH") };
  for (const k of Object.keys(roster)) roster[k] = Math.min(20, roster[k]);
  roster.K = Math.min(3, n("K"));
  roster.DST = Math.min(3, n("DST"));
  const sf = n("OP");
  out.superflex = sf > 0;
  if (sf >= 2) out.superflexSlots = 2;
  if (counts && roster.QB >= 1) out.roster = roster as DdfSettings["roster"];
  const size = Number(lg.settings.size);
  if (isFinite(size) && size >= 2) out.teams = closestSize(size);
  return out;
}

const VIEWS = ["mSettings", "mTeam", "mRoster", "mMatchup", "mStatus"];

// ESPN's own session cookies for a private league. The browser extension will send these;
// on staging they can be pasted once from a computer. Stored sealed, like Yahoo tokens.
export type EspnSession = { espn_s2: string; swid: string };

export function validEspnSession(x: { espn_s2?: unknown; swid?: unknown }): EspnSession {
  const s2 = String(x.espn_s2 ?? "").trim().replace(/^espn_s2=/, "");
  let swid = String(x.swid ?? "").trim().replace(/^SWID=/i, "");
  if (/^[0-9A-F-]{36}$/i.test(swid)) swid = `{${swid}}`;
  if (!/^[A-Za-z0-9%+/=._-]{60,2000}$/.test(s2)) throw new AppError(400, "bad_espn_s2", "That espn_s2 value doesn't look right. Copy the whole value of the espn_s2 cookie.");
  if (!/^\{[0-9A-F-]{36}\}$/i.test(swid)) throw new AppError(400, "bad_swid", "That SWID doesn't look right. It looks like {1A2B3C4D-....}, with the curly brackets.");
  return { espn_s2: s2, swid: swid.toUpperCase() };
}

export async function readEspnLeague(f: Fetch, id: string, season: number, session?: EspnSession) {
  const url = `${API}${season}/segments/0/leagues/${encodeURIComponent(id)}?${VIEWS.map((v) => "view=" + v).join("&")}`;
  const headers: Record<string, string> = { accept: "application/json" };
  if (session) headers.cookie = `espn_s2=${session.espn_s2}; SWID=${session.swid}`;
  const got = await getJSON(f, url, { headers }, "ESPN");
  if (got.status === 401 || got.status === 403) {
    throw session
      ? new AppError(403, "espn_session_rejected", "ESPN refused those session keys for this league. Sign in to ESPN on a computer, copy espn_s2 and SWID again, and make sure you are in this league.")
      : new AppError(403, "espn_private", "This ESPN league is private: ESPN shows it only to members who are signed in. Add your ESPN session keys below (on a computer), or wait for the DDF browser extension.");
  }
  if (got.status === 404 || !got.body) throw new AppError(404, "league_not_found", `We could not find ESPN league ${id} for ${season}.`);
  return got.body as J;
}

// The signed-in user's ESPN fantasy football leagues, from ESPN's fan profile (the endpoint ESPN's own
// site and Flaim use). Needs the user's session cookies; lists leagues so nobody types an ID.
const FAN_API = "https://fan.api.espn.com/apis/v2/fans/";
export async function espnFanLeagues(f: Fetch, session: EspnSession, season: number) {
  const url = `${FAN_API}${encodeURIComponent(session.swid)}?displayEvents=false&displayNow=false&displayRecs=false&context=fantasy&source=espncom-fantasy&lang=en&section=espn&region=us`;
  const got = await getJSON(f, url, { headers: { accept: "application/json", cookie: `espn_s2=${session.espn_s2}; SWID=${session.swid}` } }, "ESPN");
  if (got.status === 401 || got.status === 403 || !got.body) {
    throw new AppError(403, "espn_session_rejected", "ESPN didn't accept your sign-in. Sign in at espn.com again, then press Find my ESPN leagues.");
  }
  const seen = new Set<string>();
  const leagues: { league_key: string; name: string; season: number; teams: number | null; team_name: string | null }[] = [];
  for (const pref of (got.body as J).preferences || []) {
    const entry = pref?.metaData?.entry;
    if (!entry) continue;
    const football = String(entry.abbrev || "").toUpperCase() === "FFL" || entry.gameId === 1;
    if (!football || (int(entry.seasonId) ?? season) !== season) continue;
    for (const g of entry.groups || []) {
      const id = String(g?.groupId ?? "");
      if (!/^\d{1,12}$/.test(id) || seen.has(id)) continue;
      seen.add(id);
      const teamName = [entry.entryLocation, entry.entryNickname].filter(Boolean).join(" ") || null;
      leagues.push({ league_key: id, name: String(g.groupName || `ESPN league ${id}`).slice(0, 80), season, teams: int(g.groupSize, 1, 64), team_name: teamName });
    }
  }
  return { season, leagues };
}

// What a pull reads beside the league itself: the free-agent pool and recent transactions.
// Either part can fail on its own; the league still loads and the gap is listed in missing.
export type EspnExtras = {
  free_agents: FreeAgent[] | null;
  transactions: Transaction[] | null;
  tx_weeks: number[];
  tx_partial: boolean;
  raw: { free_agents: J; transactions: J[] };
};
export const ESPN_FREE_AGENT_LIMIT = 300;
export const ESPN_TX_WEEKS = 4;
const FA_SLOTS = [0, 2, 4, 6, 16, 17]; // QB RB WR TE D/ST K

function cookieHeaders(session?: EspnSession, filter?: unknown) {
  const h: Record<string, string> = { accept: "application/json" };
  if (session) h.cookie = `espn_s2=${session.espn_s2}; SWID=${session.swid}`;
  if (filter) h["x-fantasy-filter"] = JSON.stringify(filter);
  return h;
}

export function espnFreeAgents(body: J): FreeAgent[] {
  const out: FreeAgent[] = [];
  for (const e of body?.players || []) {
    const p = e?.player || {};
    const team = PRO_TEAM[p.proTeamId] ?? null;
    if (!e?.id && !p.id) continue;
    if (!team) continue; // proTeamId 0: not on an NFL team, so no projection to plan with
    const slots: number[] = Array.isArray(p.eligibleSlots) ? p.eligibleSlots : [];
    out.push({
      player_id: String(p.id ?? e.id),
      name: String(p.fullName || ""),
      position: POS[p.defaultPositionId] ?? null,
      nfl_team: team,
      status: p.injuryStatus && p.injuryStatus !== "ACTIVE" ? String(p.injuryStatus) : null,
      eligible_positions: [...new Set(slots.map((x) => SLOT_NAME[x]).filter((x): x is string => !!x && x !== "BN" && x !== "IR"))],
      percent_owned: num(p.ownership?.percentOwned),
      availability: e.status === "WAIVERS" ? "waivers" : e.status === "FREEAGENT" ? "free_agent" : null,
    });
  }
  return out;
}

const TX_TYPE: Record<string, string> = { FREEAGENT: "free_agent", WAIVER: "waiver", TRADE_ACCEPT: "trade" };
export function espnTransactions(rows: J[]): Transaction[] {
  const seen = new Set<string>();
  const out: Transaction[] = [];
  for (const t of rows) {
    const type = TX_TYPE[t?.type];
    if (!type || t.status !== "EXECUTED") continue;
    if (t.id && seen.has(String(t.id))) continue;
    if (t.id) seen.add(String(t.id));
    const ms = num(t.processDate) ?? num(t.proposedDate);
    if (ms === null) continue;
    const items: J[] = Array.isArray(t.items) ? t.items : [];
    const teams = new Set<string>();
    if (int(t.teamId, 1, 999) !== null) teams.add(String(t.teamId));
    for (const it of items) for (const k of [it.fromTeamId, it.toTeamId]) if (int(k, 1, 999) !== null) teams.add(String(k));
    const bid = int(t.bidAmount, 0, 100000);
    out.push({
      at: new Date(ms).toISOString(),
      type,
      team_keys: [...teams],
      adds: items.filter((i) => i.type === "ADD").map((i) => String(i.playerId)),
      drops: items.filter((i) => i.type === "DROP").map((i) => String(i.playerId)),
      note: type === "waiver" && bid !== null ? `FAAB bid ${bid}` : null,
    });
  }
  return out.sort((a, b) => b.at.localeCompare(a.at));
}

export async function readEspnExtras(f: Fetch, id: string, season: number, session: EspnSession | undefined, week: number | null): Promise<EspnExtras> {
  const base = `${API}${season}/segments/0/leagues/${encodeURIComponent(id)}`;
  const wk = week !== null && week >= 1 ? Math.min(week, 18) : 1;
  const filter = { players: { filterStatus: { value: ["FREEAGENT", "WAIVERS"] }, filterSlotIds: { value: FA_SLOTS }, limit: ESPN_FREE_AGENT_LIMIT, sortPercOwned: { sortPriority: 1, sortAsc: false } } };
  const ok = (g: { status: number; body: unknown }) => (g.status >= 200 && g.status < 300 ? g.body as J : null);
  const faBody = await getJSON(f, `${base}?view=kona_player_info&scoringPeriodId=${wk}`, { headers: cookieHeaders(session, filter) }, "ESPN").then(ok).catch(() => null);
  const txWeeks = Array.from({ length: Math.min(ESPN_TX_WEEKS, wk) }, (_, i) => wk - i).reverse();
  const txBodies = await Promise.all(
    txWeeks.map((w) => getJSON(f, `${base}?view=mTransactions2&scoringPeriodId=${w}`, { headers: cookieHeaders(session) }, "ESPN").then(ok).catch(() => null)),
  );
  const txLoaded = txBodies.filter((b) => b !== null);
  return {
    free_agents: faBody ? espnFreeAgents(faBody) : null,
    transactions: txLoaded.length ? espnTransactions(txLoaded.flatMap((b) => b.transactions || [])) : null,
    tx_weeks: txWeeks,
    tx_partial: txLoaded.length > 0 && txLoaded.length < txBodies.length,
    raw: { free_agents: faBody, transactions: txBodies },
  };
}

// ESPN waiver order: waiverOrderReset true resets to reverse standings each week; false is a rolling list.
export function espnWaiverType(acq: J): string | null {
  if (acq?.isUsingAcquisitionBudget === true) return "faab";
  if (acq?.waiverOrderReset === true) return "reverse_standings";
  if (acq?.waiverOrderReset === false) return "rolling";
  return null;
}

export function summarizeEspn(lg: J, id: string, season: number, now = new Date(), opts: { swid?: string | null; extras?: EspnExtras | null } = {}) {
  const s = lg.settings || {};
  const miss = new Missing();
  const members: Record<string, J> = {};
  for (const m of lg.members || []) if (m?.id) members[m.id] = m;
  const memberName = (mid: string) => {
    const m = members[mid];
    return m ? (m.displayName || [m.firstName, m.lastName].filter(Boolean).join(" ") || null) : null;
  };
  const acq = s.acquisitionSettings || {};
  const usesBudget = acq.isUsingAcquisitionBudget === true;
  const budget = usesBudget ? int(acq.acquisitionBudget, 0, 100000) : null;
  const sched = s.scheduleSettings || {};
  const regularWeeks = int(sched.matchupPeriodCount, 1, 22);
  if (regularWeeks === null) miss.add("settings.last_regular_week", "ESPN did not return matchupPeriodCount");
  const deadlineMs = num(s.tradeSettings?.deadlineDate);
  const tradeDeadline = deadlineMs && deadlineMs > 0
    ? { week: null, date: new Date(deadlineMs).toISOString(), none: false, source: "espn:settings.tradeSettings.deadlineDate" }
    : (miss.add("settings.trade_deadline", "ESPN returned no trade deadline date"), { week: null, date: null, none: false, source: null });

  const teams: TeamSummary[] = (lg.teams || []).map((t: J) => {
    const rec = t.record?.overall || {};
    const name = t.name || [t.location, t.nickname].filter(Boolean).join(" ") || t.abbrev || `Team ${t.id}`;
    return {
      team_key: String(t.id),
      name: String(name).slice(0, 80),
      managers: (t.owners || []).map((o: string) => ({ id: String(o), name: memberName(o) })),
      standings: {
        wins: int(rec.wins, 0, 99), losses: int(rec.losses, 0, 99), ties: int(rec.ties, 0, 99),
        points_for: pts(rec.pointsFor), points_against: pts(rec.pointsAgainst),
        rank: int(t.playoffSeed, 1, 64) ?? int(t.rankCalculatedFinal, 1, 64),
        rank_source: t.playoffSeed ? "espn:teams.playoffSeed" : t.rankCalculatedFinal ? "espn:teams.rankCalculatedFinal" : null,
      },
      // a missing spent amount is unknown, not 0
      faab_remaining: budget !== null && int(t.transactionCounter?.acquisitionBudgetSpent, 0, 100000) !== null
        ? budget - int(t.transactionCounter?.acquisitionBudgetSpent, 0, 100000)! : null,
      waiver_priority: int(t.waiverRank, 1, 64),
      roster: (t.roster?.entries || []).map((e: J) => {
        const p = e.playerPoolEntry?.player || {};
        return {
          player_id: String(e.playerId),
          name: p.fullName ?? null,
          position: POS[p.defaultPositionId] ?? null,
          nfl_team: PRO_TEAM[p.proTeamId] ?? null,
          slot: SLOT_NAME[e.lineupSlotId] ?? String(e.lineupSlotId),
          status: p.injuryStatus ?? null,
        };
      }),
    };
  });
  if (!teams.length) miss.add("teams", "ESPN returned no teams");
  if (budget !== null && teams.some((t) => t.faab_remaining === null)) miss.add("teams[].faab_remaining", "ESPN returned no acquisitionBudgetSpent for some teams");
  if (teams.length && teams.every((t) => t.waiver_priority === null)) miss.add("teams[].waiver_priority", "ESPN returned no waiverRank");

  // Matchups after the current one are not played yet: ESPN sends 0 there, which is not a score.
  const curWeek = int(lg.status?.currentMatchupPeriod, 0, 30);
  const byWeek: Record<number, LeagueSummary["schedule"][number]> = {};
  for (const m of lg.schedule || []) {
    const wk = int(m.matchupPeriodId, 1, 30);
    if (wk === null) continue;
    const sides = [m.home, m.away].filter(Boolean);
    (byWeek[wk] ||= { week: wk, matchups: [] }).matchups.push({
      team_keys: sides.map((x: J) => String(x.teamId)),
      points: sides.map((x: J) => pts(x.totalPoints)),
      projected_points: sides.map((x: J) => pts(x.totalProjectedPointsLive)),
      is_playoffs: Boolean(m.playoffTierType && m.playoffTierType !== "NONE"),
      status: "live",
    });
  }
  for (const w of Object.values(byWeek)) settleWeek(w.week, curWeek, w.matchups);
  if (curWeek === null) miss.add("current_week", "ESPN returned no currentMatchupPeriod; unplayed weeks are told apart only by all-zero scores");
  const pos = s.rosterSettings?.lineupSlotCounts || {};
  const sources = VIEWS.map((v) => "espn:view=" + v);
  if (typeof acq.waiverOrderReset === "boolean" && !usesBudget) sources.push("espn:settings.acquisitionSettings.waiverOrderReset (true = reverse standings each week, false = rolling)");

  // My team: ESPN team owners are member SWIDs, so a signed-in session names its own team.
  const swid = opts.swid ? String(opts.swid).toUpperCase() : null;
  const owned = swid ? (lg.teams || []).find((t: J) => (t.owners || []).some((o: string) => String(o).toUpperCase() === swid)) : null;
  const myTeam: string | null = owned && owned.id != null ? String(owned.id) : null;
  if (!swid) miss.add("my_team_key", "a public ESPN league without your ESPN sign-in does not say which team is yours");
  else if (myTeam === null) miss.add("my_team_key", "your ESPN account does not own a team in this league");

  const ex = opts.extras ?? null;
  if (ex) {
    if (ex.free_agents) sources.push(`espn:view=kona_player_info (free agents and waivers, top ${ESPN_FREE_AGENT_LIMIT} by percent owned)`);
    else miss.add("free_agents", "ESPN's free-agent list did not load");
    if (ex.transactions) sources.push(`espn:view=mTransactions2 (weeks ${ex.tx_weeks.join(", ")})`);
    if (ex.tx_partial) miss.add("transactions", "some ESPN transaction weeks did not load");
    else if (!ex.transactions) miss.add("transactions", "ESPN's transaction list did not load");
  } else {
    miss.add("free_agents", "this ESPN pull did not read the free-agent list");
    miss.add("transactions", "this ESPN pull did not read transactions");
  }
  const summary: LeagueSummary = {
    shape: SUMMARY_VERSION,
    platform: "espn",
    league_key: id,
    season,
    name: String(s.name || `ESPN league ${id}`).slice(0, 80),
    pulled_at: now.toISOString(),
    current_week: int(lg.status?.currentMatchupPeriod, 0, 30),
    settings: {
      num_teams: int(s.size, 1, 64),
      ddf: espnDdfSettings(lg),
      fit: null,
      roster_positions: Object.entries(pos).flatMap(([k, v]) => Array(Math.max(0, Number(v) || 0)).fill(SLOT_NAME[Number(k)] ?? `slot${k}`)),
      scoring_raw: s.scoringSettings ?? null,
      playoff_start_week: regularWeeks !== null ? regularWeeks + 1 : null,
      playoff_teams: int(sched.playoffTeamCount, 1, 64),
      last_regular_week: regularWeeks,
      trade_deadline: tradeDeadline,
      waiver_type: espnWaiverType(acq) ?? miss.add("settings.waiver_type", "ESPN returned neither a FAAB budget nor waiverOrderReset"),
      faab_budget: budget,
    },
    teams,
    my_team_key: myTeam,
    schedule: Object.values(byWeek).sort((a, b) => a.week - b.week),
    free_agents: ex?.free_agents ?? undefined,
    transactions: ex?.transactions ?? undefined,
    missing: miss.rows,
    sources,
  };
  return summary;
}
