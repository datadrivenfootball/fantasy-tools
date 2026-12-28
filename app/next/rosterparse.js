/* Team names from a pasted league rosters page.
   DDF.rosterParse.parse(text, opts) -> {teams:[{name, players}], strategy, confidence}
   DDF.rosterParse.teams(text)       -> just the teams array
   Several independent strategies each try to read the paste; every result is scored (how many teams,
   how evenly the player counts fall, how much each name looks like a team name) and the best one wins.
   Layouts covered: Yahoo (desktop, phone, markdown print), ESPN, CBS, Sleeper and NFL.com style rosters,
   CSV/TSV with a Team column, "Team: player, player, ..." one line per team, and "Team 02" style names.
   When nothing scores well the caller shows an edit box, so a bad guess never blocks the user.
   opts.players: optional array of known player names (lowercase ok). Defaults to the site's player table.
   DDF.rosterParse.defenseRows(lines) -> {index: 1}, the lines that are a defense under its slot label (JEG-2229)
   DDF.rosterParse.slotRows(lines, {names, players}) -> {index: 1}, the lines that are a slot although a team is called the same (JEG-2251)
   DDF.rosterParse.league(text, {teams}) -> {leagueName, leagueId, platform, confidence} from the page header (below). */
(function(){
  /* JEG-1571: QB-eligible flex labels first (Q/W/R/T, W/R/T/Q, QWRT, SUPER_FLEX) so they read as slots, not names */
  var SLOT = 'Q\\/W\\/R\\/T|W\\/R\\/T\\/Q|QWRT|SUPER_FLEX|QB|RB|WR|TE|FLEX|SUPERFLEX|SFLX|W\\/R\\/T|W\\/R|W\\/T|R\\/W\\/T|OP|K|PK|DEF|D\\/ST|DST|BN|BE|BENCH|IR|TAXI|RES|NA';
  var POS = new RegExp('(^|[\\s\\-·|,(])(' + SLOT + ')([\\s\\-·|,)]|$)');
  var SLOT_ONLY = new RegExp('^\\|?\\s*(' + SLOT + ')\\s*(\\||$)', 'i');
  var STOP = /^((team )?rosters?( list)?|team list|starting rosters?|league|team|teams|pos(ition)?|player|players|starters?|bench|reserve|taxi( squad)?|ir|total|proj(ected)?|opp|week \d+|bye|status|slot|name|rank|record|standings|matchup|schedule|scoreboard|home|sleeper|espn|yahoo( sports)?|cbs( sports)?|nfl|fantasy( football)?|my team|all teams|view|edit|trade|add|drop|waivers?|free agents?|transactions?|settings|owners?|managers?|fpts|avg|last|next|rost|%|stats|news|overview|draft|research|stattracker|league chat|email league|trading list|record book|dues|search|menu|log ?in|sign ?in|more|share|print|notes?|videos?|forecast|injuries|points|projected points|actual|rk|ros|pts|bye week|depth chart)$/i;
  var GAMEY = /^(sun|mon|tue|wed|thu|fri|sat)[a-z]*\.?,?\s+\d{1,2}(:\d{2})?\s*(am|pm)\b|\b\d{1,2}:\d{2}\s*(am|pm)\b|^final\s+[wlt]\b|^bye((\s+(week|wk))?\s*:?\s*\d{1,2})?$|^(postponed|in progress)$|^(vs\.?|@)\s|^(week|wk)\s*\d+$/i;

  function words(s){ return String(s).toLowerCase().replace(/[^a-z0-9' .-]/g, ' ').replace(/\s+/g, ' ').trim(); }

  function knownSet(opts){
    var list = opts && opts.players;
    if (!list) {
      try { list = window.DDF && DDF.link && DDF.link.table && DDF.link.table(1); } catch (e) { list = null; }
    }
    var set = {};
    (list || []).forEach(function(r){ var c = String(r).split('|'); if (c[0]) set[words(c[0])] = c[1] || 1; });   /* his position, where the list has it */
    /* kickers on an NFL team now (v2/kdef-names.js): a bare "Jason Sanders" line is a player, not a team name */
    var kd = typeof window !== 'undefined' ? window.TradeValueKDef : null;
    ((kd && kd.kickers) || []).forEach(function(k){ if (k && k.name) set[words(k.name)] = 1; });
    return set;
  }
  /* does the line contain a known player name (2-4 words)? His position or 1. ESPN can copy a name twice, "Josh AllenJosh Allen" (JEG-2262) */
  var TWICE = /^(.{5,})\1$/;
  function hasKnownPlayer(line, set){
    var w = words(line).replace(TWICE, '$1').split(' ');
    for (var n = 4; n >= 2; n--) for (var i = 0; i + n <= w.length; i++) { var k = w.slice(i, i + n).join(' '); if (set[k]) return set[k]; }
    return false;
  }

  var NOTES = /(New |No new )?Player Notes?|Video Forecast/gi;   /* Yahoo's link text, stuck to the name */
  function normalize(text){
    return String(text || '').split(/\r?\n/).map(function(raw){
      var heading = /^\s*#{1,6}\s/.test(raw);
      var l = raw.replace(NOTES, ' ').replace(/\t+/g, ' ').replace(/\*\*|__/g, '').replace(/^\s*[*•·-]\s+/, '').replace(/^\s*#{1,6}\s*/, '').replace(/\s+/g, ' ').trim();
      return l ? {t: l, h: heading, raw: raw} : null;
    }).filter(Boolean);
  }

  /* A rank is cut only as "1. " or "1) ", what league-paste.js nameKey cuts when it looks the name up: "1st and Ten", "12 Monkeys"
     and "2 Legit" keep their number, or the lookup never finds them (JEG-2261). */
  var RANKED = /^(?:[.)\s:-]|#(?!\d)|#?\d{1,2}[.)]\s+)+(?=[#\dA-Za-z])/, NUMBERED = /^[#\d.)\s:-]+(?=[A-Za-z])/;
  var COUNT = /^#?\d[\d.,]*\s*(st|nd|rd|th|%)?(\s+(rostered|started|owned|place|overall|seed|of|in|vs\.?|pts?|points?|proj\w*|teams?|players?|days?|hours?|hrs?|min\w*|weeks?|wks?|years?|yrs?|ago)\b.*)?$/i;   /* "3rd", "12 pts", "98% rostered": no name */
  function unnumbered(s){ return String(s).replace(/^[#\d.)\s:-]*\s(?=\d*[A-Za-z])/, ''); }   /* "1 Josh Allen", "#17 Josh Allen", "24.5 Josh Allen", "10) 49ers" */
  function clean(s){ return String(s).replace(/\s+/g, ' ').replace(RANKED, '').replace(/\s*[\-–—|·:]\s*$/, '').replace(/^\|\s*|\s*\|$/g, '').trim(); }
  function isRow(line){ return POS.test(line); }
  /* A line that is only an NFL defense ("Lions", "Detroit Lions", "Lions D/ST") is a roster row, not a team name.
     In a paste of bare names every team ends with its defense line, which would otherwise read as the next team's name.
     Only the nickname, "City Nickname" and "Nickname D/ST|DST|DEF|Defense" forms count; a city alone stays a possible
     name. strong = the line is a heading, sits above a table header or before a ":" list, or opens the paste, so a
     real team called "Lions" is still read there. */
  var DEFENSE_CODES = {cardinals: 'ARI', falcons: 'ATL', ravens: 'BAL', bills: 'BUF', panthers: 'CAR', bears: 'CHI', bengals: 'CIN', browns: 'CLE',
    cowboys: 'DAL', broncos: 'DEN', lions: 'DET', packers: 'GB', texans: 'HOU', colts: 'IND', jaguars: 'JAX|JAC', chiefs: 'KC', raiders: 'LV', chargers: 'LAC',
    rams: 'LAR|LA', dolphins: 'MIA', vikings: 'MIN', patriots: 'NE', saints: 'NO', giants: 'NYG', jets: 'NYJ', eagles: 'PHI', steelers: 'PIT', '49ers': 'SF',
    seahawks: 'SEA', buccaneers: 'TB', titans: 'TEN', commanders: 'WAS|WSH'};
  var DEFENSE_NICK = Object.keys(DEFENSE_CODES).join('|');
  var DEFENSE_CITY = 'arizona|atlanta|baltimore|buffalo|carolina|chicago|cincinnati|cleveland|dallas|denver|detroit|green bay|houston|indianapolis|jacksonville|kansas city|las vegas|los angeles|miami|minnesota|new england|new orleans|new york|philadelphia|pittsburgh|san francisco|seattle|tampa bay|tennessee|washington' +
    /* JEG-1718: short forms ("NY Giants", "LA Rams", "KC Chiefs", "DET Lions") */
    '|ny|la|ari|atl|bal|buf|car|chi|cin|cle|dal|den|det|gb|hou|ind|jac|jax|kc|lv|lac|lar|mia|min|ne|no|nyg|nyj|phi|pit|sf|sea|tb|ten|was|wsh';
  var DEFENSE_LINE = new RegExp('^(?:(?:' + DEFENSE_CITY + ')\\s+)?(?:' + DEFENSE_NICK + ')(?:\\s+(?:d\\/st|dst|def|defense|defence))?$');
  var DEF_ROW = /(^|[\s\-·|,(])(DEF|D\/ST|DST)([\s\-·|,)]|$)/i;
  /* a bare line that is the full name of a kicker on an NFL team now (v2/kdef-names.js) */
  function isKicker(line){
    var kd = typeof window !== 'undefined' ? window.TradeValueKDef : null, w = words(line);
    return !!(kd && kd.kickers && kd.kickers.some(function(k){ return k && k.name && words(k.name) === w; })) || isKickerInitial(line);
  }
  /* JEG-1718: "K. Boswell" / "C. Boswell", an initial (or the K slot) and the surname of exactly one kicker on an NFL
     team now. Read as a team name it renamed the next team and lost the kicker. */
  function isKickerInitial(line){
    var kd = typeof window !== 'undefined' ? window.TradeValueKDef : null;
    var m = /^([a-z])\.?\s+([a-z][a-z' -]+)$/.exec(words(line));
    if (!m || !kd || !kd.kickers) return false;
    var fits = kd.kickers.filter(function(k){
      var parts = k && k.name ? words(k.name).replace(/\./g, '').split(' ') : [];
      return parts.length > 1 && parts.slice(1).join(' ') === m[2] && (parts[0][0] === m[1] || m[1] === 'k');
    });
    return fits.length === 1;
  }
  /* also after a number, "10 Ravens"; "49ers" as it is */
  function isDefenseLine(s){ return [String(s), unnumbered(s)].some(function(t){ return DEFENSE_LINE.test(t.toLowerCase().replace(/\s+/g, ' ').replace(/[^a-z0-9\/ ]/g, '').trim()); }); }
  /* JEG-2229: a defense printed under its slot label, as Sleeper does: "DEF", "NYJ", "Jets" (or "DEF", "New York Jets",
     "DEF - NYJ"). Read alone, the code looks like the next team's name. Both lines must name the same NFL team, and the
     page must print its players that way too ("QB", "Josh Allen", "QB - BUF"): where a label is under its player, a "KC"
     below "DEF" is the next team. So a team called "KC" or "Jets" is still read.
     lines: the paste's lines, blank ones allowed -> {index: 1} for the two lines under each such label. */
  var LABEL_ALONE = new RegExp('^(' + SLOT + ')$', 'i');
  var DEF_ONLY = /^(DEF|D\/ST|DST)$/i;
  var DEF_LABEL = /^(DEF|D\/ST|DST|BN|BE|BENCH)$/i;
  var PLAYER_CELL = /^((QB|RB|WR|TE|K)[\s\-–]+[A-Z]{2,3}|[A-Z]{2,3}[\s\-–]+(QB|RB|WR|TE|K))$/i;
  var DEF_CELL = /^(?:(?:DEF|D\/ST|DST)[\s\-–]+([A-Z]{2,3})|([A-Z]{2,3})[\s\-–]+(?:DEF|D\/ST|DST))$/i;   /* "DEF - KC", "KC D/ST", Yahoo's "Kc - DEF" */
  /* the same with a real NFL code or FA: "SF - QB", "Atl RB", never "Big TE" or "Te Amo" (JEG-2251) */
  var NFL_CODE = Object.keys(DEFENSE_CODES).map(function(n){ return DEFENSE_CODES[n]; }).join('|') + '|FA', CELL_POS = 'QB|RB|WR|TE|K|DEF|D\\/ST|DST';
  var NFL_CELL = new RegExp('^((' + CELL_POS + ')[\\s\\-–]+(' + NFL_CODE + ')|(' + NFL_CODE + ')[\\s\\-–]+(' + CELL_POS + '))$', 'i');
  var ROW_NAME = new RegExp('^(' + SLOT + ')\\s+[A-Z][A-Za-z.\'-]+\\s+[A-Z]');   /* "WR Josh Downs IND" */
  var HURT = /^(Q|O|D|DTD|IR|IR-R|SSPD|SUSP|PUP|PUP-R|PUP-P|NFI-R|NFI-A|NA|DOUBTFUL|QUESTIONABLE|OUT|PROBABLE)$/i;   /* an injury tag on its own line, between a player and his "WR - ARI" */
  function defenseRows(lines){
    var at = [], out = {};
    (lines || []).forEach(function(l, i){ var t = String(l).replace(/\s+/g, ' ').trim(); if (t) at.push({t: t, i: i}); });
    /* JEG-2260: "Chiefs" or "Kansas City" right over "Kc - DEF" is a defense's row wherever it is printed: over the bench it
       was the next team's name. 2: no slot label above, so it is the row itself. */
    for (var n = 0; n + 1 < at.length; n++) {
      var own = DEF_CELL.exec(at[n + 1].t), code = own && (own[1] || own[2]).toUpperCase();
      if (!own || !(isDefenseOf(at[n].t, code) || isCityOf(at[n].t, code))) continue;
      out[at[n].i] = n && LABEL_ALONE.test(at[n - 1].t) ? 1 : 2; out[at[n + 1].i] = 1;
    }
    /* "DEF" over "Chiefs" or "Los Angeles" with no code or cell: rows when the page does it more than once, and not the other way round */
    var over = [], under = 0;
    at.forEach(function(o, k){
      if (!DEF_ONLY.test(o.t)) return;
      if (at[k + 1] && isDefenseOrCity(at[k + 1].t)) over.push(at[k + 1].i);
      if (k && isDefenseOrCity(at[k - 1].t)) under++;
    });
    if (over.length > 1 && over.length > under) over.forEach(function(i){ out[i] = out[i] || 1; });
    if (!at.some(function(o, k){ return k + 2 < at.length && LABEL_ALONE.test(o.t) && PLAYER_CELL.test(at[k + 2].t); })) return out;
    for (var k = 0; k + 2 < at.length; k++) {
      if (!DEF_LABEL.test(at[k].t)) continue;
      var a = at[k + 1], b = at[k + 2];
      if (isDefenseOf(b.t, unnumbered(a.t))) { out[a.i] = out[b.i] = 1; k += 2; }
    }
    return out;
  }
  /* "Jets", "New York Jets" and the code "NYJ" (capitals, as a page prints it) */
  function isDefenseOf(line, code){
    var nick = isDefenseLine(line) && new RegExp('(' + DEFENSE_NICK + ')').exec(String(line).toLowerCase());
    return !!nick && DEFENSE_CODES[nick[1]].split('|').indexOf(code) >= 0;
  }
  /* "Kansas City", or the code again, over that team's "Kc - DEF" */
  var CITY_CODES = {arizona: 'ARI', atlanta: 'ATL', baltimore: 'BAL', buffalo: 'BUF', carolina: 'CAR', chicago: 'CHI', cincinnati: 'CIN', cleveland: 'CLE', dallas: 'DAL',
    denver: 'DEN', detroit: 'DET', 'green bay': 'GB', houston: 'HOU', indianapolis: 'IND', jacksonville: 'JAX|JAC', 'kansas city': 'KC', 'las vegas': 'LV', 'los angeles': 'LAR|LA|LAC',
    miami: 'MIA', minnesota: 'MIN', 'new england': 'NE', 'new orleans': 'NO', 'new york': 'NYG|NYJ', philadelphia: 'PHI', pittsburgh: 'PIT', 'san francisco': 'SF',
    seattle: 'SEA', 'tampa bay': 'TB', tennessee: 'TEN', washington: 'WAS|WSH'};
  function isDefenseOrCity(line){ return isDefenseLine(line) || !!CITY_CODES[unnumbered(line).toLowerCase()]; }
  function isCityOf(line, code){
    var t = unnumbered(line).toLowerCase();
    return t === code.toLowerCase() || (CITY_CODES[t] || '').split('|').indexOf(code) >= 0;
  }
  /* JEG-2251, JEG-2252: is line i marked as a team's name? Its record on the line ("SF (5-1)") or under it, a "#" heading, a
     "Pos Player" table under it, or an "@handle" under it with the roster right after (over a name, the handle is the next
     team's). lines: no blank ones; player(i): line i holds a player. */
  var RECORD = '\\d{1,2}\\s*-\\s*\\d{1,2}(\\s*-\\s*\\d{1,2})?', RECORD_AFTER = new RegExp('\\S\\s*\\(\\s*' + RECORD + '\\s*\\)$'), RECORD_ALONE = new RegExp('^\\(?\\s*' + RECORD + '\\s*\\)?$');
  var YAHOO_HEAD_ROW = /^\|?\s*pos(ition)?[\s|]+(offense|kickers?|defense(\/special teams)?)\b/i;   /* Yahoo's tables: "Pos Offense", "Pos Kickers", "Pos Defense/Special Teams" */
  function headerMark(lines, i, player){
    var t = String(lines[i]).trim(), n = String(lines[i + 1] || '').trim(), m = String(lines[i + 2] || '').trim();
    if (/^#{1,6}\s/.test(t) || RECORD_AFTER.test(t) || RECORD_ALONE.test(n) || TABLE_HEAD.test(n) || /^pos(ition)?\s+offense\b/i.test(n)) return true;
    return /^@\S/.test(n) && (RECORD_ALONE.test(m) || TABLE_HEAD.test(m) || isRow(m) || player(i + 2));
  }
  /* Which side of its player a page prints a slot label on: 'over' ("QB", "Josh Allen"), 'under', or '' when it shows neither.
     A defense's label is left out: the line by it is no player. So is a marked team called "BN". */
  function labelSide(lines, player){
    var over = 0, under = 0;
    lines.forEach(function(l, i){ if (LABEL_ALONE.test(l) && !DEF_ONLY.test(l) && !headerMark(lines, i, player)) { if (player(i + 1)) over++; if (player(i - 1)) under++; } });
    return over > under ? 'over' : under > over ? 'under' : '';
  }
  /* "SF" alone is a superflex slot when it sits where the page prints its labels, right by a player; else it can be a team
     (LABEL_ALONE has no SF: it is San Francisco's code too) -> {index: 1} */
  function slotLines(lines, player){
    var out = {}, side = labelSide(lines, player);
    if (side) lines.forEach(function(l, i){ if (l === 'SF' && player(side === 'over' ? i + 1 : i - 1) && !headerMark(lines, i, player)) out[i] = 1; });
    return out;
  }
  /* The slot lines a cut at the team names must not stop at: every unmarked "K", "SF" or "Chiefs" when the page marks a team
     called that, and each "SF" that is a slot. lines: the paste's lines, blank ones allowed. */
  function slotRows(lines, opts){
    var at = [], out = {}, marked = {}, isCode = function(n){ return /^SF$/i.test(n) || LABEL_ALONE.test(n) || isDefenseLine(n); };
    var bare = function(t){ return clean(t.replace(new RegExp('\\s*\\(\\s*' + RECORD + '\\s*\\)$'), '')).toLowerCase(); };
    var codes = ((opts && opts.names) || []).map(bare).filter(isCode);
    (lines || []).forEach(function(l, i){ var t = String(l).trim(); if (t) at.push({t: t, i: i}); });
    /* "SF - QB" is a player's team and position, not "SF: QB" */
    at.forEach(function(o){ if (NFL_CELL.test(o.t) && ((opts && opts.names) || []).indexOf(o.t) < 0) out[o.i] = 1; });
    if (!codes.length) return out;
    var set = knownSet(opts);
    var plain = at.map(function(o){ return o.t; });
    var player = function(k){ return !!plain[k] && hasKnownPlayer(plain[k], set); };
    plain.forEach(function(t, k){ if (headerMark(plain, k, player)) marked[bare(t)] = 1; });
    var slots = slotLines(plain, player);
    at.forEach(function(o, k){
      var code = bare(o.t.split('\t')[0]), is = codes.some(function(n){ return n === code; });
      if (slots[k] || (is && marked[code] && !headerMark(plain, k, player))) out[o.i] = 1;
    });
    return out;
  }
  /* Mark the lines that are players though the table does not hold them: L[i].player, or .row / .team as evidence for byBlocks.
     JEG-2252: opts.priced, lines that are exactly a priced player's name. The player table does not hold them all, and a team
     can have a player's name, so such a line is a player only when the page prints it as one: with its "WR - ARI" under it
     where the page prints that, or its slot label on the page's side. A page with empty slots prints a label over the next
     team's name too, and a list of bare names shows nothing: there every other team's name must be marked, and it not. And
     unless the label and the marks both say so, a line that splits a roster half again the size of the others stays a team.
     Every line with the name must be a player's. Otherwise it stays what it was. */
  function markPlayers(L, set, priced){
    var lines = L.map(function(o){ return o.raw.trim(); }), plain = L.map(function(o){ return o.t; }), at = {};
    (priced || []).forEach(function(n){ n = words(n); if (n && !hasKnownPlayer(n, set)) at[n] = []; });
    plain.forEach(function(l, i){ var w = words(unnumbered(l)); if (at[w]) at[w].push(i); });
    var names = Object.keys(at).filter(function(n){ return at[n].length; });
    var known = plain.map(function(l){ return hasKnownPlayer(l, set); }), player = function(i){ return !!known[i] || !!(plain[i] && at[words(unnumbered(plain[i]))]); };
    var cells = 0, alone = 0, inRow = 0, cell = function(i){ return PLAYER_CELL.test(plain[HURT.test(plain[i + 1] || '') ? i + 2 : i + 1] || ''); }, side = labelSide(plain, player);
    var label = function(l){ return LABEL_ALONE.test(l || '') || l === 'SF'; };
    var empty = plain.some(function(l, i){ return label(l) && label(plain[i + 1]) || EMPTY.test(l); });
    plain.forEach(function(l, i){ if (player(i)) { if (isRow(l)) inRow++; else { alone++; if (cell(i)) cells++; } } else if (ROW_NAME.test(l)) inRow++; });
    /* where the page prints "RB - TB" under its players, the line over one is a player, also one in no list (JEG-2260); so is ESPN's doubled name */
    var over = function(i){ return PLAYER_CELL.test(plain[i - 1] || ''); }, lean = 0;
    plain.forEach(function(l, i){ if (player(i) && !isRow(l) && cell(i) !== over(i)) lean += cell(i) ? 1 : -1; });
    plain.forEach(function(l, i){
      if (cell(i) && (lean > 0 || TWICE.test(l)) && !isRow(l) && !HURT.test(l) && !headerMark(lines, i, player)) L[i].player = true;
    });
    var printed = cells > alone / 2 ? cell : side === 'over' ? function(i){ return label(plain[i - 1]); } : side === 'under' ? function(i){ return label(plain[i + 1]); } : null;
    /* the same for a slot label on the page's side, when no slot is empty: byBlocks uses it where the teams are marked */
    if (printed && printed !== cell && !empty) plain.forEach(function(l, i){ if (printed(i) && !isRow(l)) L[i].row = true; });
    var starts = null;
    names.forEach(function(n){
      if (at[n].some(function(i){ return headerMark(lines, i, player); })) return;
      if (printed ? !at[n].every(printed) : inRow > alone) { at[n].forEach(function(i){ L[i].team = true; }); return; }   /* the page shows its players otherwise */
      if (printed !== cell) {
        starts = starts || startsOf(L, set, at, lines, player);
        if ((!printed || empty) && !starts.marked) return;
        if (!(printed && starts.marked && !empty) && at[n].some(function(i){ return splitsTwo(i, starts.at, L.length) && !insideRoster(L, set, i, starts.at); })) return;
      }
      at[n].forEach(function(i){ L[i].player = true; });
    });
  }
  /* The first line of each team when the lines in `known` are players, and whether every one is marked */
  function startsOf(L, set, known, lines, player){
    var others = byBlocks(L.map(function(o){ return known[words(unnumbered(o.t))] ? {t: o.t, h: o.h, raw: o.raw, player: true} : o; }), set, true), first = {};
    L.forEach(function(o, i){ var n = clean(o.t), m = headerMark(lines, i, player); if (!first[n] || m && !first[n].m) first[n] = {i: i, m: m}; });
    return {at: others.map(function(t){ return first[t.name]; }).filter(Boolean).map(function(f){ return f.i; }).sort(function(a, b){ return a - b; }),
      marked: others.length > 1 && others.every(function(t){ return t.mark; })};
  }
  /* The first slot or position under line i: "QB", or "RB" for "Bijan Robinson" or his "RB - ATL" */
  function opening(L, set, i){
    for (var k = i + 1; k < i + 5 && k < L.length; k++) {
      var l = L[k].t, m = /^\S+/.exec(l)[0], c = PLAYER_CELL.exec(l), p = LABEL_ALONE.test(m) ? m : c ? c[2] || c[3] : hasKnownPlayer(l, set);
      if (p) return p === 1 ? '' : String(p).toUpperCase();
    }
    return '';
  }
  /* Rosters open the same way, mostly with a QB. A line with another position after it is inside a roster, however deep that one
     is (JEG-2262). starts: the lines of the teams' names; agree: say so only where three in four rosters open the same way. */
  function insideRoster(L, set, i, starts, agree){
    if (/^@\S/.test(L[i + 1] ? L[i + 1].t : '')) return false;   /* its manager */
    if (starts.indexOf(i + 1) >= 0) return true;   /* the next team's name is right under it */
    var p = opening(L, set, i), firsts = starts.map(function(k){ return opening(L, set, k); }), usual = firsts[0];
    if (!p || !usual) return false;
    return firsts.filter(function(f){ return f === usual; }).length >= 0.75 * firsts.length ? p !== usual : !agree && firsts.indexOf(p) < 0;
  }
  /* Is line i in a block over half again as long as the middle one? Then it can be a team of its own. */
  function splitsTwo(i, starts, end){
    var sizes = starts.map(function(a, k){ return (k + 1 < starts.length ? starts[k + 1] : end) - a; }), own = -1;
    starts.forEach(function(a, k){ if (a < i) own = k; });
    return own < 0 || tooLong(sizes, own, 1.5);
  }
  function tooLong(sizes, own, times){
    var rest = sizes.filter(function(_, k){ return k !== own; }).sort(function(a, b){ return a - b; });
    return !rest.length || sizes[own] > times * rest[Math.floor((rest.length - 1) / 2)];
  }
  function candidate(line, set, strong){
    var s = clean(line), rest = s.replace(NUMBERED, '');   /* "12 Players", "2 QB": judged without the number too */
    if (s.length < 2 || s.length > 42) return '';
    if (rest !== s && (STOP.test(rest) || GAMEY.test(rest) || isRow(rest) || isKickerInitial(rest))) return '';
    if (!/[A-Za-z]/.test(s)) return '';
    if (STOP.test(s) || GAMEY.test(s)) return '';
    if (isRow(s)) return '';
    if (!strong && (isDefenseLine(s) || isDefenseLine(line))) return '';   /* raw line too: clean() strips the "49" of "49ers" */
    if (/^\|/.test(line)) return '';
    if (/\b\d+-\d+(-\d+)?\b/.test(s) && s.length < 14 && !RECORD_AFTER.test(s)) return '';   /* "5-1 | 3rd", not "Chiefs (5-1)" */
    if (set && hasKnownPlayer(s, set)) return '';
    if (isKickerInitial(s)) return '';
    return s;
  }
  var TABLE_HEAD = /^\|?\s*(pos(ition)?|slot|rk|#)\s*\|?\s*(player|name)\b/i;

  /* A: team name directly above a "Pos  Player" table header (Yahoo and similar) */
  function byTableHeader(L, set){
    var out = [], cur = null;
    for (var i = 0; i < L.length; i++) {
      if (i + 1 < L.length && TABLE_HEAD.test(L[i + 1].t) && !TABLE_HEAD.test(L[i].t)) {
        var name = candidate(L[i].t, set, true);
        if (name) { cur = {name: name, players: 0}; out.push(cur); i++; continue; }
      }
      if (cur && SLOT_ONLY.test(L[i].t)) cur.players++;
    }
    return out;
  }

  /* JEG-2251: a team can be called what a slot is ("OP") or have one in its name ("Special K"), which isRow takes for a
     roster row. A mark tells them apart, except a heading that is only a position or a section ("## QB", "## Bench"). */
  function slotTeam(line, heading, set){
    if (NFL_CELL.test(line) || hasKnownPlayer(line, set) || /^\||\t/.test(line)) return false;
    return !(heading && LABEL_ALONE.test(line) && !/^OP$/i.test(line));
  }

  /* Lines a page prints for a row, never a team: an empty slot, a superflex slot with its player, a table's heading, and "Free Agency" under a player where
     the page prints how each one was added (JEG-2260) */
  var EMPTY = /^[(\-–\s]*empty( slot)?[)\-–\s]*$/i, ADDED = /^(draft|free agency|waivers?|trade|keeper)$/i;
  function rowText(plain){
    var added = [], out = {}, sf = [], rows = 0;
    plain.forEach(function(l, i){
      if (EMPTY.test(l) || YAHOO_HEAD_ROW.test(l)) out[i] = 1;
      else if (i && ADDED.test(l) && (NFL_CELL.test(plain[i - 1]) || isDefenseOrCity(plain[i - 1]))) added.push(i);
      else if (/^SF\s+[A-Z]/.test(l)) sf.push(i);
      else if (ROW_NAME.test(l)) rows++;
    });
    if (sf.length > 1 && rows > sf.length) sf.forEach(function(i){ out[i] = 1; });   /* "SF Josh Allen BUF" beside "QB Drake Maye NE" */
    if (added.length > 1) added.forEach(function(i){ out[i] = 1; });
    return out;
  }

  /* B: heading line (markdown # or a lone short line) before a block of player rows */
  function byBlocks(L, set, playersAsRows){
    var known = function(i){ return !!L[i] && !!(L[i].player || (set && hasKnownPlayer(L[i].t, set))); };
    var plain = L.map(function(o){ return o.t; }), lines = L.map(function(o){ return o.raw.trim(); });
    var out = [], seen = {}, cur = null, run = [], first = L[0], curDef = false, def = defenseRows(plain);
    var slots = slotLines(plain, known), rowOnly = rowText(plain);
    L.forEach(function(o, i){
      if (rowOnly[i] && !headerMark(lines, i, known)) return;
      if (RECORD_ALONE.test(o.t)) return;   /* the record under a team's name */
      if (def[i] === 1) { curDef = true; return; }   /* the slot label above them, or the line above, was the row */
      var line = o.t, rowLike = def[i] || isRow(line) || slots[i] || (playersAsRows && known(i));
      if ((rowLike || LABEL_ALONE.test(line)) && !slots[i] && slotTeam(line, o.h, set) && headerMark(lines, i, known)) { run = [{name: clean(line), h: o.h, mark: true, i: i}]; return; }
      if (known(i) && RECORD_AFTER.test(lines[i])) { run = [{name: clean(line), h: o.h, mark: true, i: i}]; return; }   /* "Josh Allen (5-1)" is a team */
      if (rowLike) {
        if (run.length) curDef = false;
        if (def[i] || DEF_ROW.test(line)) curDef = true;
        if (run.length) {
          var heads = run.filter(function(r){ return r.h; });
          var marked = run.filter(function(r){ return r.mark; });   /* the marked line is the name, not a menu's word above it */
          var head = heads.length ? heads[heads.length - 1] : marked[0] || run[0], name = head.name, key = name.toLowerCase();
          var was = seen[key];
          if (was && was.d && !was.mark && head.mark && out[0] !== was) {   /* an earlier roster's "Chiefs", now the team called that */
            out[out.indexOf(was) - 1].players += was.players; out.splice(out.indexOf(was), 1); was = seen[key] = null;
          }
          if (!was) { seen[key] = {name: name, players: 0, mark: head.mark, d: head.d, team: head.team, row: head.row, i: head.i}; out.push(seen[key]); }
          cur = seen[key]; run = [];
        }
        if (cur) cur.players++;
        return;
      }
      if (known(i)) return;
      if (TABLE_HEAD.test(line) || /^\|/.test(o.raw.trim())) return;
      /* a defense-like line is the current team's defense only while that team has none yet, and then only when it
         follows a kicker or no player line follows it (a team name is followed by its players; a Yahoo Starting
         Rosters page puts the bench after the defense). Otherwise it is a team named like a defense. */
      var nxt = L[i + 1], prev = L[i - 1];
      var beforePlayer = !!nxt && (isRow(nxt.t) || known(i + 1));
      var afterKicker = !!prev && isKicker(prev.t);
      var mark = headerMark(lines, i, known);
      var c = candidate(line, set, mark || o.h || o === first || curDef || (beforePlayer && !afterKicker));
      if (!c && (isDefenseLine(clean(line)) || isDefenseLine(line))) curDef = true;
      if (c && !mark && COUNT.test(line)) return;
      if (c) { run.push({name: c, h: o.h, mark: mark, team: o.team, row: o.row, d: isDefenseLine(line), i: i}); if (run.length > 4) run.shift(); } else run = [];
    });
    /* "2 trades" between two rows is no team: one that starts with a number opens its roster as the others do (JEG-2261). Nor is
       "64 DJ Rogers" in a plain list with a number before every player, or with his slot label by it. */
    var counted = function(l){ return /^#?\d+([.,]\d+)?\s/.test(l); }, list = plain.filter(counted).length > plain.length / 2;
    var plainAt = out.filter(function(t){ return !NUMBERED.test(t.name); }).map(function(t){ return t.i; });
    out = out.filter(function(t, i){
      if (!i || t.mark || !NUMBERED.test(t.name) || !((list || t.row) && counted(t.name) || insideRoster(L, set, t.i, plainAt, true))) return true;
      out[i - 1].players += t.players;
      return false;
    });
    /* where the page marks its teams' names, a name with no mark is a line of the roster over it ("Chiefs", a player in no
       list), unless that roster is then half again as long as the others and no slot label is by it: then it is a team of its own */
    var rest = out.filter(function(t){ return t.mark; });
    if (rest.length < 2 || rest.length === out.length || !out[0].mark) return out;
    var bare = plain.filter(function(l){ return PLAYER_CELL.test(l); }).length < 3, at = rest.map(function(t){ return t.i; });   /* where players have cells, an odd line is less likely one of them */
    var inside = function(t){ return (bare || isDefenseOrCity(plain[t.i])) && insideRoster(L, set, t.i, at); };
    var own = -1, sizes = [], owner = out.map(function(t){ if (t.mark) own++; sizes[own] = (sizes[own] || 0) + t.players; return own; });
    var lone = out.length - rest.length === 1;   /* the page's only one, called what a defense is: a quarter longer is enough to keep it */
    /* in chat, with no player table, a bare list shows only its defenses: count its lines then */
    if (sizes.slice().sort(function(a, b){ return a - b; })[sizes.length >> 1] < 3) sizes = at.map(function(a, k){ return (k + 1 < at.length ? at[k + 1] : L.length) - a; });
    var keep = out.map(function(t, i){ return !!t.mark || !!t.team || !t.row && !inside(t) && tooLong(sizes, owner[i], lone && t.d ? 1.25 : 1.5); });
    out.forEach(function(t, i){ if (!keep[i]) { var k = i - 1; while (!keep[k]) k--; out[k].players += t.players; } });
    return out.filter(function(t, i){ return keep[i]; });
  }

  /* C: "Team name: player, player, player" (or " - ", " – ") on one line */
  function byInlineLists(L, set){
    var out = [];
    L.forEach(function(o){
      var m = /^(.{2,42}?)\s*(?::|\s[-–—]\s)\s*(.+)$/.exec(o.t);
      if (!m) return;
      var items = m[2].split(/\s*[,;|•·]\s*|\s{2,}/).filter(Boolean);
      if (items.length < 4) return;
      var known = set ? items.filter(function(i){ return hasKnownPlayer(i, set); }).length : 0;
      if (known < 3 && items.filter(function(i){ return isRow(i); }).length < 3) return;
      var name = candidate(m[1], set, true); if (name) out.push({name: name, players: items.length});
    });
    return out;
  }

  /* D: spreadsheet style, a header row with a Team (or Owner) column, rows grouped by it */
  function byTable(rawLines){
    var lines = rawLines.filter(function(l){ return l.trim(); });
    if (lines.length < 3) return [];
    var delim = /\t/.test(lines[0]) ? '\t' : (/,/.test(lines[0]) ? ',' : (/\|/.test(lines[0]) ? '|' : ''));
    if (!delim) return [];
    var cells = function(l){ return l.split(delim).map(function(c){ return c.replace(/^\s*"|"\s*$/g, '').trim(); }); };
    var head = cells(lines[0]).map(function(c){ return c.toLowerCase(); });
    var col = -1;
    ['team name', 'team', 'owner', 'manager', 'fantasy team'].some(function(k){ var i = head.indexOf(k); if (i >= 0) { col = i; return true; } });
    if (col < 0) return [];
    var out = [], idx = {};
    lines.slice(1).forEach(function(l){
      var c = cells(l)[col]; if (!c || c.length > 42) return;
      var k = c.toLowerCase(); if (!(k in idx)) { idx[k] = {name: c, players: 0}; out.push(idx[k]); }
      idx[k].players++;
    });
    return out;
  }

  /* E: "Team 02", "Team 7" style names */
  function byNumbered(text){
    var seen = {}, out = [];
    (String(text).match(/\bTeam\s*0?\d{1,2}\b/gi) || []).forEach(function(t){
      var n = t.replace(/\s+/g, ' ').replace(/^team /i, 'Team '); if (!seen[n.toLowerCase()]) { seen[n.toLowerCase()] = 1; out.push({name: n, players: 0}); }
    });
    return out;
  }

  /* how believable is a result? 0 = reject */
  function score(teams, set, bonus){
    if (!teams || teams.length < 2 || teams.length > 32) return 0;
    var names = {}, ok = 0;
    teams.forEach(function(t){
      var k = t.name.toLowerCase(); names[k] = (names[k] || 0) + 1;
      if (t.name.length <= 40 && /[A-Za-z]/.test(t.name) && !GAMEY.test(t.name) && (t.mark || !STOP.test(t.name)) && !(set && hasKnownPlayer(t.name, set))) ok++;
    });
    if (Object.keys(names).length !== teams.length) return 0;
    var quality = ok / teams.length;
    if (quality < 0.8) return 0;
    var counts = teams.map(function(t){ return t.players; }).filter(function(n){ return n > 0; });
    var balance = 0.6;
    if (counts.length === teams.length) {
      var mean = counts.reduce(function(a, b){ return a + b; }, 0) / counts.length;
      var sd = Math.sqrt(counts.reduce(function(a, b){ return a + (b - mean) * (b - mean); }, 0) / counts.length);
      balance = 1 - Math.min(sd / (mean || 1), 1) * 0.6;
    }
    return Math.min(teams.length, 16) * quality * balance + (bonus || 0);
  }

  function parse(text, opts){
    var set = knownSet(opts), raw = String(text || ''), L = normalize(raw);
    markPlayers(L, set, opts && opts.priced);
    var tries = [
      ['table-header', byTableHeader(L, set), 3],
      ['spreadsheet', byTable(raw.split(/\r?\n/)), 3],
      ['inline-lists', byInlineLists(L, set), 2],
      ['blocks', byBlocks(L, set), 0],
      ['blocks-players', byBlocks(L, set, true), -0.5],
      ['numbered', byNumbered(raw), -1]
    ];
    var best = null;
    tries.forEach(function(t){ var s = score(t[1], set, t[2]); if (s > 0 && (!best || s > best.s)) best = {s: s, teams: t[1], how: t[0]}; });
    if (!best) return {teams: [], strategy: 'none', confidence: 0};
    var confidence = Math.max(0.1, Math.min(1, best.s / (best.teams.length + 3)));
    return {teams: best.teams, strategy: best.how, confidence: Math.round(confidence * 100) / 100};
  }

  function teams(text, opts){ return parse(text, opts).teams; }

  /* League name, league ID and platform from the page header (JEG-1564). Formats read from real pages:
     Yahoo   "**USO Season XVIII (ID# 848938)**" above the rosters (markdown or plain);
     ESPN    the line after "League Rosters" on the League Rosters page; "League ID" then the number (League Info);
             leagueId=<n> in a pasted ESPN address.
     Sleeper and CBS: platform only (their header layout is not verified). A section heading ("Starting Rosters",
     "Settings") or a team name is never taken as the league name.
     -> {leagueName, leagueId, platform, confidence}; leagueName/leagueId null when not found. */
  var YAHOO_HEAD = /^[*_#\s]*(.{2,60}?)\s*\(\s*ID#\s*(\d{3,12})\s*\)[*_\s]*$/i;
  function league(text, opts){
    var raw = String(text || ''), lines = raw.split(/\r?\n/).map(function(l){ return l.replace(/\t+/g, ' ').trim(); });
    var teamNames = {};
    ((opts && opts.teams) || []).forEach(function(t){ teamNames[String(t.name || t).toLowerCase()] = 1; });
    var plat = /\(\s*ID#\s*\d/.test(raw) || /^\s*\**\s*Yahoo Sports/im.test(raw) || /fantasysports\.yahoo\.com/i.test(raw) ? 'yahoo'
      : /^\s*ESPN( Fantasy)?\s*$/im.test(raw) || /espn\.com/i.test(raw) ? 'espn'
      : /^\s*Sleeper\s*$/im.test(raw) || /sleeper\.(com|app)/i.test(raw) ? 'sleeper'/*<private>*/
      : /CBS Sports/i.test(raw) ? 'cbs' : null;/*</private>*//*<public>
      : null;</public>*/
    var out = {leagueName: null, leagueId: null, platform: plat, confidence: 0};
    var okName = function(n){
      n = clean(n || '');
      if (n.length < 2 || n.length > 60 || !/[A-Za-z]/.test(n) || STOP.test(n) || GAMEY.test(n) || teamNames[n.toLowerCase()]) return '';
      if (/^(league rosters|starting rosters|league home|league info|basic settings)$/i.test(n)) return '';
      return n;
    };
    for (var i = 0; i < lines.length; i++) {
      var m = YAHOO_HEAD.exec(lines[i]);
      if (m && okName(m[1])) { out.leagueName = okName(m[1]); out.leagueId = m[2]; out.platform = 'yahoo'; out.confidence = 0.9; return out; }
    }
    for (var j = 0; j < lines.length - 1; j++) {
      if (/^league rosters$/i.test(lines[j])) {
        var k = j + 1; while (k < lines.length && !lines[k]) k++;
        var n = okName(lines[k]);
        if (n && !isRow(lines[k]) && !/\(\s*\d{1,2}\s*-\s*\d{1,2}/.test(lines[k])) { out.leagueName = n; out.confidence = 0.75; break; }
      }
    }
    for (var q = 0; q < lines.length; q++) {
      var id = /^league id\s*:?\s*(\d{3,12})?$/i.exec(lines[q]);
      if (id) { var v = id[1] || ((lines[q + 1] || '').match(/^(\d{3,12})$/) || [])[1]; if (v) { out.leagueId = v; break; } }
    }
    if (!out.leagueId) { var u = /[?&]leagueId=(\d{3,12})/i.exec(raw) || /fantasysports\.yahoo\.com\/f1\/(\d{3,12})/i.exec(raw) || /sleeper\.(?:com|app)\/leagues\/(\d{6,20})/i.exec(raw); if (u) out.leagueId = u[1]; }
    if (!out.confidence && out.leagueId) out.confidence = 0.3;
    return out;
  }
  window.DDF = window.DDF || {};
  window.DDF.rosterParse = {parse: parse, teams: teams, league: league, defenseRows: defenseRows, slotRows: slotRows};
  if (typeof module !== 'undefined') module.exports = window.DDF.rosterParse;
})();
