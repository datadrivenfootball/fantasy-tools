// JEG-1412: the site's one "even" band (app/v2/trade.js evenBand, JEG-1125, Jeremy 2026-10-29): a net smaller than 1
// point or 3% of the average side, whichever is larger, is even. A copy, because the public connector loads no page
// modules. tests/node/mcp_even_band_check.mjs compares it with trade.js.
const EVEN_FLOOR = 1;
const EVEN_SHARE = 0.03;

export function isEven(give: number, get: number): boolean {
  return Math.abs(get - give) < Math.max(EVEN_FLOOR, EVEN_SHARE * ((give + get) / 2));
}

export const EVEN_BAND_TEXT =
  `${EVEN_FLOOR} point or ${EVEN_SHARE * 100}% of the average side, whichever is larger`;
