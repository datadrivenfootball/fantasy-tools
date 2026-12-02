"""JEG-1730: source-name check for the public version (app/public-preview/).

Scans every html, js, css and json file under a folder, minus the review strip, for value-source names,
source counts and comparison wording. The public version must read TOTAL 0.
Usage: python3 tools/public_preview_denycheck.py app/public-preview [-v]"""
import re, sys, os, html
DENY = [r"cbs", r"usa ?today", r"\busat\b", r"fantasy ?pros", r"fantasy ?calc", r"razzball", r"dynasty ?process", r"keep ?trade ?cut",
 r"\bktc\b", r"analyst", r"live market", r"trade charts?", r"published charts?", r"\bindexed\b", r"rescaled", r"projection sources?",
 r"held source", r"chart depth", r"espn-implied", r"four charts", r"three projections", r"\b[0-4] of [0-4]\b", r"\b[0-4]/4\b",
 r"\bchart [a-d]\b", r"player pool", r"virtual partner", r"illustrative", r"\bdemo\b", r"\bmock\b", r"github\.io", r"supabase",
 r"fantasy-tools", r"source freshness", r"buy / sell"]
CHART_EXEMPT = {"tradechart.js", "tradechart.css", "values-chart.js"}
REVIEW = [r"\bmarket\b", r"\bespn\b", r"yahoo", r"sleeper", r"projection", r"\bsources?\b"]
tot = 0
for root, _, files in os.walk(sys.argv[1]):
    for f in sorted(files):
        if not f.endswith((".html", ".js", ".css", ".json")): continue
        p = os.path.join(root, f); s = open(p, errors="ignore").read()
        s = re.sub(r"(?s)<!--REVIEW-START-->.*?<!--REVIEW-END-->", "", s); s = html.unescape(s)
        # slide/step counters ("1 of 3:" slide titles, "Step 1 of 3" status) are UI, not blend counts
        STEP_CTX = re.compile(r'(slide-title">|aria-atomic="true">(Step )?|Step )$')
        hits = [(d, s[max(0, m.start()-40):m.end()+40].replace("\n", " ")) for d in DENY for m in re.finditer(d, s, re.I)
                if not (" of " in d and STEP_CTX.search(s[max(0, m.start()-30):m.start()]))]
        # "chart" anywhere (word, key, identifier). Drawing-code files are exempt from the count but still listed for review.
        ch = [("chart", s[max(0, m.start()-40):m.end()+40].replace("\n", " ")) for m in re.finditer(r"chart", s, re.I)]
        # The Values line chart and the trade waterfall are drawings: their UI words, ids and filenames may stay.
        DRAW = re.compile(r"(tradechart|values-chart|vchart|vfs-chart|chart-[a-z]|panel-chart|tab-chart|vaw-chart|\bchart:|\|chart\||landscape chart|verdict, chart|value chart|values chart|on the chart|depth chart|>chart<|'chart'|\"chart\"|#chart|chart and value curve|the chart\b)", re.I)
        allowed = [c for c in ch if DRAW.search(c[1])]
        if f in CHART_EXEMPT or allowed:
            n = len(ch) if f in CHART_EXEMPT else len(allowed)
            print(f"   chart-allowed {f}: {n} (drawing UI/ids/filenames)")
        if f not in CHART_EXEMPT:
            hits += [c for c in ch if not DRAW.search(c[1])]
        tot += len(hits); print(f"== {os.path.relpath(p, sys.argv[1])}: {len(hits)} hits")
        for h in hits[:40]: print("   HIT", h)
        if "-v" in sys.argv:
            for d in REVIEW:
                for m in re.finditer(d, s, re.I): print(f"   review {d}:", s[max(0, m.start()-40):m.end()+40].replace("\n", " "))
print("TOTAL", tot)
