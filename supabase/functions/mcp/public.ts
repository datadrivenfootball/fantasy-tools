// JEG-1906: the public AI tool's tool list (tools/list on mcp-public). The private TOOLS stay as they are: this file
// copies the public tools' schemas and rewrites only what names an input or a league platform. Pure data, no Deno
// APIs (node tests import it).

import { TOOLS } from "./tools.ts";
import { PUBLIC_EXPLAIN_TOPICS, PUBLIC_TOOL_NAMES } from "./public-text.ts";

// deno-lint-ignore no-explicit-any
type Json = any;

const DESCRIPTIONS: Record<string, string> = {
  get_values:
    "Current fantasy football trade values for the user's league settings: Data Driven Football values. DDF Value is value above waivers, priced for the league; the result says when it is based on projections. Returns name, position, DDF Value, tier, Agreement (High, Medium or Low: how settled the player's value is this week) and Market Consensus, best first. Values have no fixed maximum.",
  get_player_value:
    "Look up one or more players by name and return their Data Driven Football values: DDF Value, tier, Agreement and Market Consensus. Partial names work. A name that fits more than one player is reported as ambiguous instead of guessed. Typos and missing hyphens are matched when only one player is close.",
  compare_trade:
    "Compare a trade for the user with Data Driven Football values: what they give against what they get, by the sum of DDF Values (a comma before Jr, Sr, II, III, IV or V stays with the name). The reply opens with one line: whether the user wins or loses and by how much. The verdict is a DDF Value sum: it is not lineup-aware. With the user's roster (mine, or a league with my_team, or a state that saved them) it adds how their starting lineup changes.",
  explain:
    "Explain how Data Driven Football values work: methodology, value scale, scoring formats, superflex, tiers, Agreement, Market Consensus, how to use values in trades.",
};

const PROPERTY_DESCRIPTIONS: Record<string, string> = {
  league_paste:
    "The whole league as copied from the league's roster page (or typed): each team's name on a line, then its players one per line (\"WR George Pickens\" and \"K Brandon McManus\" are fine). Read by the site's paste reader. Use with my_team.",
  week:
    "Optional: the NFL week to price. Leave it out for the site's default week. During a week transition two weeks can be asked for (the newest, and the week before); a week with no values is an error that lists the weeks there are.",
};

/** One private tool's schema, rewritten for the public server. */
function publicTool(name: string): Json {
  const tool = TOOLS.find((t) => t.name === name);
  if (!tool) throw new Error(`public tool ${name} has no private schema`);
  const schema: Json = JSON.parse(JSON.stringify(tool.inputSchema));
  const props: Json = schema.properties ?? {};
  delete props.by_source;
  for (const [key, description] of Object.entries(PROPERTY_DESCRIPTIONS)) {
    if (props[key]) props[key] = { ...props[key], description };
  }
  if (name === "explain") props.topic = { ...props.topic, enum: PUBLIC_EXPLAIN_TOPICS };
  return {
    name,
    description: DESCRIPTIONS[name] ?? tool.description,
    inputSchema: schema,
    annotations: { ...tool.annotations },
  };
}

/** tools/list on mcp-public, in the private list's order. */
export const PUBLIC_TOOLS = PUBLIC_TOOL_NAMES.map(publicTool);
