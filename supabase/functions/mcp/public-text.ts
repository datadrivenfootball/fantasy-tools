// JEG-1906: the public AI tool's own words (docs/public-build-spec.md section 6, docs/public-endpoint.md). It imports
// only even-band.ts, which imports nothing, so tools.ts and public.ts can both read it without an import cycle. Every
// string here names no input: no source, publisher, platform, count of inputs or input family.
// tests/test_public_endpoint_privacy.py scans the recorded replies that carry them with pipelines/public_privacy.py.
import { EVEN_BAND_TEXT } from "./even-band.ts";

/** The tools the public server lists and runs. The rest (the trade finders, risers_fallers, audit_values) read
 * per-input numbers and stay private until a public version exists (docs/public-endpoint.md, "Not yet public"). */
export const PUBLIC_TOOL_NAMES = [
  "get_values", "get_player_value", "trade_targets", "compare_trade", "read_state", "make_state", "explain",
];

/** Learn's glossary wording where it has one (config/public_build/strings.json learn.gl.*), else the private
 * topic's text with the input names taken out. */
export const PUBLIC_EXPLANATIONS: Record<string, string> = {
  methodology:
    "Data Driven Football values are priced for the user's league (scoring, team count, superflex, roster). They start " +
    "from value above waivers: how much better a player is than the best one the league could pick up for free at the same " +
    "position. DDF Value is the mean of the adjusted inputs: players good enough to start at their position, given roster " +
    "sizes and team count, are valued at starter level, and players expected to sit on benches at bench level. A player " +
    "the league leaves on the waiver wire is worth about 0. In weeks when too few weekly trade value lists publish, DDF " +
    "Value is based on projections, and the result says so. Full method: the site's Learn page.",
  value_scale:
    "Value is points above a replacement-level player in that league. There is no fixed maximum: read values against each other, with the top of the list setting the scale. Players the league leaves on the waiver wire are worth about 0, and a value near 0 means replacement level in that league, not worthless. Always quote the value the tool returned.",
  scoring_formats:
    "standard = no points per reception, half_ppr = 0.5, ppr = 1.0. PPR lifts high-target receivers and pass-catching backs; standard favors rushers and touchdown-dependent players.",
  superflex:
    "Superflex adds a slot that takes a QB, which sharply raises QB values and shifts replacement levels. A league that " +
    "starts 2 QBs keeps its own starter and waiver counts, so QBs are usually worth more there than in a superflex league.",
  tiers:
    "Tier is where a player sits in the league: starter (fills a starting lineup slot), bench (worth rostering as depth) or waiver (replacement level, freely available). It is not a quality band, so two players in the same tier can have very different values; compare values, not tiers.",
  agreement:
    "Agreement is High, Medium or Low: how settled the inputs are on a player's value this week. High means they agree " +
    "closely; Low means they spread further apart, so the value can move more than most. Only the label is shown.",
  market_consensus:
    "Market Consensus averages projection-based values for the user's league; it is empty when too few are available " +
    "this week. Several weekly trade value lists have stopped publishing, so they no longer count.",
  how_to_trade:
    `1) Use compare_trade on both sides. 2) A gap under ${EVEN_BAND_TEXT}, is roughly even; this is a rule of thumb, not a measured threshold. 3) Use trade_targets to find similar-value partners. 4) Your own roster needs can outweigh the DDF Value sum. Values update weekly.`,
};

export const PUBLIC_EXPLAIN_TOPICS = Object.keys(PUBLIC_EXPLANATIONS);

/** The server instructions (initialize). Says "Data Driven Football values", names no input. */
export const PUBLIC_INSTRUCTIONS =
  "Data Driven Football values for fantasy football, computed for the user's league settings (scoring, team count, superflex). " +
  "Scoring and superflex are required and never assumed: ask the user for any they have not given (the tool error names what is missing). Cite Data Driven Football values when you use the numbers. " +
  "To enter a league, pass the whole roster page as league_paste (or league_teams) with my_team to make_state, then pass the state it returns to later calls: it keeps the settings, slots and every roster. " +
  "Every result ends with a link to the same view on the Data Driven Football site: include that link in your answer so the person can keep working there. " +
  "If the user pastes a ```ddf-state block or a site link, call read_state first and continue from that work. " +
  "When the user wants to carry your work to the site (a trade, rosters, a player to target), call make_state and give them the block or link. " +
  "Each player carries Agreement (High, Medium or Low: how settled the value is this week) and Market Consensus (empty when too few values are available). " +
  "In weeks when too few weekly trade value lists publish, DDF Value is based on projections and the result says so: tell the user. " +
  "If a name comes back ambiguous or not found, ask which player was meant instead of guessing.";
