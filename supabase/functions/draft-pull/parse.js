// Draft tool daily pull (JEG-1667, Phase 0): pure parsers shared by the
// edge function (index.ts, Deno) and the local runner (tools/draft_pull.mjs,
// Node). No network, no database. Every row carries the season the source
// itself states; a page for another season fails closed.

export const SEASON = 2026;

// Source credit every page must show next to these numbers (Jeremy,
// 2026-11-27: FantasyPros "with attribution").
export const CREDITS = {
  fantasypros_ecr: "Rankings: FantasyPros consensus (fantasypros.com)",
  espn: "Auction values and ADP: ESPN Fantasy",
  ffc_adp: "ADP: Fantasy Football Calculator (fantasyfootballcalculator.com)",
};

// FantasyPros draft cheat sheets (public HTML; robots.txt allows /nfl/rankings/,
// Crawl-delay 5). The full consensus is embedded as `var ecrData = {...}`.
export const FP_ECR_PAGES = {
  STD: "https://www.fantasypros.com/nfl/rankings/consensus-cheatsheets.php",
  HALF: "https://www.fantasypros.com/nfl/rankings/half-point-ppr-cheatsheets.php",
  PPR: "https://www.fantasypros.com/nfl/rankings/ppr-cheatsheets.php",
};
export const FP_CRAWL_DELAY_MS = 6000;

// ESPN's public player list for the season (the same call its draft room
// makes; no sign-in): published auction values, average auction value and ADP.
export const ESPN_URL = (season) =>
  `https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/${season}/segments/0/leaguedefaults/3?view=kona_player_info`;
export const ESPN_FILTER = JSON.stringify({
  players: { limit: 600, sortDraftRanks: { sortPriority: 100, sortAsc: true, value: "PPR" } },
});

// The JSON object that starts at text[start], matched brace by brace
// (strings and escapes respected).
export function balancedObject(text, start) {
  let depth = 0, inStr = false, esc = false;
  for (let i = start; i < text.length; i += 1) {
    const c = text[i];
    if (inStr) {
      if (esc) esc = false;
      else if (c === "\\") esc = true;
      else if (c === '"') inStr = false;
      continue;
    }
    if (c === '"') inStr = true;
    else if (c === "{") depth += 1;
    else if (c === "}" && --depth === 0) return text.slice(start, i + 1);
  }
  throw new Error("unbalanced JSON object");
}

const num = (v) => {
  const n = Number(v);
  return v === null || v === undefined || v === "" || !isFinite(n) ? null : n;
};

// -> {season, scoring, sourceUpdatedAt, rows}. Throws on a missing table, a
// season other than `season`, a scoring other than `scoring`, or under 150 rows.
export function parseFpEcr(html, scoring, season = SEASON) {
  const m = /ecrData\s*=\s*/.exec(html);
  if (!m) throw new Error("fantasypros: ecrData not found");
  const d = JSON.parse(balancedObject(html, m.index + m[0].length));
  if (Number(d.year) !== season) throw new Error(`fantasypros: page season ${d.year}, expected ${season}`);
  if (d.ranking_type_name !== "draft") throw new Error(`fantasypros: ranking type ${d.ranking_type_name}`);
  if (d.scoring !== scoring) throw new Error(`fantasypros: scoring ${d.scoring}, expected ${scoring}`);
  const rows = (d.players || []).map((p) => ({
    source: "fantasypros_ecr",
    credit: CREDITS.fantasypros_ecr,
    season,
    scoring,
    source_player_id: String(p.player_id),
    player_name: p.player_name,
    pos: p.player_position_id === "DST" ? "DST" : p.player_position_id,
    team: p.player_team_id || null,
    bye: num(p.player_bye_week),
    rank_overall: num(p.rank_ecr),
    rank_pos: p.pos_rank || null,
    tier: num(p.tier),
    rank_sd: num(p.rank_std),
    dollars: null,
    aav: null,
    adp: null,
  }));
  if (rows.length < 150) throw new Error(`fantasypros: only ${rows.length} players`);
  return {
    season,
    scoring,
    sourceUpdatedAt: d.last_updated_ts ? new Date(Number(d.last_updated_ts) * 1000).toISOString() : null,
    rows,
  };
}

const ESPN_POS = { 1: "QB", 2: "RB", 3: "WR", 4: "TE", 5: "K", 16: "DST" };
const ESPN_TEAMS = {
  1: "ATL", 2: "BUF", 3: "CHI", 4: "CIN", 5: "CLE", 6: "DAL", 7: "DEN", 8: "DET", 9: "GB", 10: "TEN",
  11: "IND", 12: "KC", 13: "LV", 14: "LAR", 15: "MIA", 16: "MIN", 17: "NE", 18: "NO", 19: "NYG", 20: "NYJ",
  21: "PHI", 22: "ARI", 23: "PIT", 24: "LAC", 25: "SF", 26: "SEA", 27: "TB", 28: "WAS", 29: "CAR", 30: "JAX",
  33: "BAL", 34: "HOU",
};

// -> {season, rows}: one row per player per ESPN format (STD, PPR). dollars =
// ESPN's published auction value (the platform price); aav = average price
// paid in ESPN auctions; adp = average draft position.
export function parseEspn(doc, season = SEASON) {
  const players = (doc && doc.players) || [];
  const rows = [];
  players.forEach((r) => {
    const p = r.player || {};
    const pos = ESPN_POS[p.defaultPositionId];
    if (!pos) return;
    const ranks = p.draftRanksByRankType || {};
    const own = p.ownership || {};
    [["STD", "STANDARD"], ["PPR", "PPR"]].forEach(([scoring, key]) => {
      const rk = ranks[key];
      if (!rk) return;
      rows.push({
        source: "espn",
        credit: CREDITS.espn,
        season,
        scoring,
        source_player_id: String(p.id),
        player_name: p.fullName,
        pos,
        team: ESPN_TEAMS[p.proTeamId] || null,
        bye: null,
        rank_overall: num(rk.rank),
        rank_pos: null,
        tier: null,
        rank_sd: null,
        dollars: num(rk.auctionValue),
        aav: num(own.auctionValueAverage),
        adp: num(own.averageDraftPosition),
      });
    });
  });
  if (rows.length < 300) throw new Error(`espn: only ${rows.length} rows`);
  return { season, rows };
}

// Fantasy Football Calculator average draft position (JEG-2156). Its help page
// offers this service free, also for commercial use, asks for a link back, and
// says the data updates once a day. Jeremy, 2026-12-24: use it, once a day,
// with a credit link. 12-team drafts, the default league size.
export const FFC_TEAMS = 12;
export const FFC_DELAY_MS = 2000;
const FFC_FORMATS = {
  STD: { path: "standard", type: "Non-PPR" },
  HALF: { path: "half-ppr", type: "Half-PPR" },
  PPR: { path: "ppr", type: "PPR" },
};
export const FFC_ADP_URLS = (season) => Object.fromEntries(Object.entries(FFC_FORMATS).map(([scoring, f]) =>
  [scoring, `https://fantasyfootballcalculator.com/api/v1/adp/${f.path}?teams=${FFC_TEAMS}&year=${season}`]));
const FFC_POS = { QB: "QB", RB: "RB", WR: "WR", TE: "TE", PK: "K", DEF: "DST" };

// -> {season, scoring, sourceUpdatedAt, drafts, rows}. adp is the average
// overall pick, adp_sd its spread in picks, pick_high and pick_low the earliest
// and latest pick. Throws on another season, format or league size, or a short
// list. The answer states no season, so its draft dates must fall in `season`.
export function parseFfcAdp(doc, scoring, season = SEASON) {
  const want = FFC_FORMATS[scoring];
  if (!want) throw new Error(`ffc: unknown scoring ${scoring}`);
  const meta = (doc && doc.meta) || {};
  if (!doc || doc.status !== "Success") throw new Error(`ffc: status ${doc && doc.status}`);
  if (meta.type !== want.type) throw new Error(`ffc: format ${meta.type}, expected ${want.type}`);
  if (Number(meta.teams) !== FFC_TEAMS) throw new Error(`ffc: ${meta.teams} teams, expected ${FFC_TEAMS}`);
  [meta.start_date, meta.end_date].forEach((d) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(String(d)) || Number(String(d).slice(0, 4)) !== season) {
      throw new Error(`ffc: drafts dated ${d}, expected season ${season}`);
    }
  });
  const rows = [];
  (doc.players || []).forEach((p) => {
    const pos = FFC_POS[p.position], adp = num(p.adp);
    if (!pos || p.player_id == null || !p.name || adp === null || adp < 1) return;
    rows.push({
      source: "ffc_adp",
      credit: CREDITS.ffc_adp,
      season,
      scoring,
      teams: FFC_TEAMS,
      source_player_id: String(p.player_id),
      player_name: p.name,
      pos,
      team: p.team && p.team !== "FA" ? p.team : null,
      bye: num(p.bye),
      adp,
      adp_sd: num(p.stdev),
      pick_high: num(p.high),
      pick_low: num(p.low),
      times_drafted: num(p.times_drafted),
      drafts_from: meta.start_date,
      drafts_to: meta.end_date,
    });
  });
  if (rows.length < 100) throw new Error(`ffc: only ${rows.length} players`);
  return { season, scoring, sourceUpdatedAt: `${meta.end_date}T00:00:00.000Z`, drafts: num(meta.total_drafts), rows };
}

// All three formats, or an error and nothing: get(url) -> the JSON answer.
export async function pullFfcAdp(get, pause, season = SEASON) {
  const rows = [], drafts = {}, stamps = [];
  for (const [scoring, url] of Object.entries(FFC_ADP_URLS(season))) {
    if (stamps.length) await pause(FFC_DELAY_MS);
    const parsed = parseFfcAdp(await get(url), scoring, season);
    drafts[scoring] = parsed.drafts;
    stamps.push(parsed.sourceUpdatedAt);
    rows.push(...parsed.rows);
  }
  return { rows, sourceUpdatedAt: stamps.sort().at(-1), detail: { drafts } };
}
