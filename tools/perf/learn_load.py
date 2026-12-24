"""Cold-load measurement of the Learn page (JEG-1762). Usage:

    python3 tools/perf/learn_load.py DIST_DIR_OR_URL LABEL [runs] [out.json]

A directory is served on a local port with gzip (as the CDN compresses), /learn mapped to learn.html; a URL (the live
site) is measured as is. Profiles: desktop (10 Mbps / 40 ms RTT, no CPU throttle, 1350x940) and phone (1.6 Mbps /
150 ms RTT, 4x CPU, 375x812), the Lighthouse desktop and mobile presets, via CDP. Cache off, a fresh context per run,
median of the runs. "text-ready" is when the route's text is in the page (the Writing index's pinned card, the
manifesto's heading, the value pie's title). On the Writing index, "engine-ready" is when the value engine is ready
with no tab interaction, and "open-numbers" the time from opening #numbers/pie (a second after that) to the pie's title. Needs Playwright for Python and its Chromium.
"""
import json
import statistics
import sys

from playwright.sync_api import sync_playwright

TARGET, LABEL = sys.argv[1].rstrip("/"), sys.argv[2]
RUNS = int(sys.argv[3]) if len(sys.argv) > 3 else 3
OUT = sys.argv[4] if len(sys.argv) > 4 else None


def serve_dir(root):
    import gzip
    import http.server
    import os
    import threading
    text = (".html", ".js", ".css", ".json", ".md", ".svg", ".txt")

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            path = self.path.split("?")[0].split("#")[0]
            if path in ("/learn", "/learn/"):
                path = "/learn.html"
            fs = os.path.join(root, path.lstrip("/"))
            if os.path.isdir(fs):
                fs = os.path.join(fs, "index.html")
            if not os.path.isfile(fs):
                self.send_error(404)
                return
            data = open(fs, "rb").read()
            gz = fs.endswith(text) and "gzip" in self.headers.get("Accept-Encoding", "")
            if gz:
                data = gzip.compress(data, 6)
            self.send_response(200)
            self.send_header("Content-Type", self.guess_type(fs))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if gz:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


BASE = TARGET if TARGET.startswith("http") else serve_dir(TARGET)

PROFILES = {
    "desktop": dict(down=10e6 / 8, up=10e6 / 8, rtt=40, cpu=1, vw=1350, vh=940, mobile=False),
    "phone": dict(down=1.6e6 / 8, up=750e3 / 8, rtt=150, cpu=4, vw=375, vh=812, mobile=True),
}
ROUTES = {"index": "/learn", "manifesto": "/learn#/manifesto", "numbers": "/learn#numbers/pie"}
READY = {
    "index": "#learn-featured .feature-card",
    "manifesto": "#learn-reader:not([hidden]) #post-body h1",
    "numbers": "#pie-title:not(:empty)",
}

INIT = """
window.__marks = {};
window.__lt = 0; window.__ltn = 0;
try { new PerformanceObserver(l => { for (const e of l.getEntries()) { window.__lt += e.duration; window.__ltn++; } })
  .observe({type: 'longtask', buffered: true}); } catch (e) {}
const __sels = %s;
const __mo = new MutationObserver(() => {
  for (const [k, s] of Object.entries(__sels)) if (!window.__marks[k] && document.querySelector(s)) window.__marks[k] = performance.now();
});
__mo.observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
const __eng = setInterval(() => { const c = window.TradeValueCurveControls;
  if (c && c.isReady && c.isReady()) { window.__marks.engine = performance.now(); clearInterval(__eng); } }, 25);
""" % json.dumps(READY)


def one(pw_browser, profile, route):
    p = PROFILES[profile]
    ctx = pw_browser.new_context(viewport={"width": p["vw"], "height": p["vh"]}, is_mobile=p["mobile"],
                                 has_touch=p["mobile"], device_scale_factor=2 if p["mobile"] else 1)
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send("Performance.enable")
    cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    cdp.send("Network.emulateNetworkConditions", {"offline": False, "latency": p["rtt"],
                                                  "downloadThroughput": p["down"], "uploadThroughput": p["up"]})
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": p["cpu"]})
    reqs = {}
    cdp.on("Network.requestWillBeSent", lambda e: reqs.setdefault(e["requestId"], {"url": e["request"]["url"], "t0": e["timestamp"]}))
    cdp.on("Network.loadingFinished", lambda e: reqs.get(e["requestId"], {}).update(bytes=e["encodedDataLength"], t1=e["timestamp"]))
    page.add_init_script(INIT)
    sel = READY[route]
    page.goto(BASE + ROUTES[route], wait_until="load", timeout=180000)
    page.wait_for_selector(sel, state="attached", timeout=180000)
    page.wait_for_timeout(1500)
    nav = page.evaluate("""() => { const n = performance.getEntriesByType('navigation')[0];
      const fcp = performance.getEntriesByName('first-contentful-paint')[0];
      const res = performance.getEntriesByType('resource').map(r => ({u: r.name, rb: r.renderBlockingStatus, s: r.startTime, e: r.responseEnd}));
      return {dcl: n.domContentLoadedEventEnd, load: n.loadEventEnd, fcp: fcp ? fcp.startTime : null,
              marks: window.__marks, lt: window.__lt, ltn: window.__ltn, res}; }""")
    metrics = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
    engine_ready = open_numbers = None
    if route == "index":
        # The engine on its own (no tab interaction), then the Numbers tab opened once it is in.
        page.wait_for_function("() => window.__marks.engine", timeout=180000)
        engine_ready = page.evaluate("() => window.__marks.engine")
        page.wait_for_timeout(1000)
        open_numbers = page.evaluate("""() => new Promise(done => { const t0 = performance.now();
          const tick = () => { const el = document.querySelector('#pie-title');
            if (el && el.textContent.trim()) done(performance.now() - t0); else setTimeout(tick, 10); };
          location.hash = '#numbers/pie'; tick(); })""")
    ctx.close()
    ready = nav["marks"].get(route)
    t_start = min(r["t0"] for r in reqs.values())
    same = [r for r in reqs.values() if r.get("bytes") is not None and r["url"].startswith(BASE)]
    before_ready = [r for r in same if ready is not None and (r["t1"] - t_start) * 1000 <= ready]
    return {
        "fcp": nav["fcp"], "ready": ready, "dcl": nav["dcl"], "load": nav["load"],
        "engine_ready": engine_ready, "open_numbers": open_numbers,
        "longtask_ms": nav["lt"], "longtasks": nav["ltn"],
        "script_ms": metrics.get("ScriptDuration", 0) * 1000, "task_ms": metrics.get("TaskDuration", 0) * 1000,
        "requests": len(same), "bytes": sum(r["bytes"] for r in same),
        "bytes_before_ready": sum(r["bytes"] for r in before_ready),
        "render_blocking": [r["u"].replace(BASE, "") for r in nav["res"] if r.get("rb") == "blocking"],
        "waterfall": sorted([{"u": r["url"].replace(BASE, "")[:70], "kb": round(r["bytes"] / 1024, 1),
                              "start": round((r["t0"] - t_start) * 1000), "end": round((r["t1"] - t_start) * 1000)}
                             for r in same], key=lambda x: x["start"]),
    }


def main():
    results = {}
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=["--disable-features=PaintHolding"])
        for profile in PROFILES:
            for route in ROUTES:
                runs = [one(b, profile, route) for _ in range(RUNS)]
                med = {k: statistics.median([r[k] for r in runs if r[k] is not None] or [0])
                       for k in ("fcp", "ready", "dcl", "load", "engine_ready", "open_numbers", "longtask_ms", "script_ms", "task_ms", "requests", "bytes", "bytes_before_ready")}
                med["render_blocking"] = runs[0]["render_blocking"]
                med["waterfall"] = runs[0]["waterfall"]
                results[f"{profile}/{route}"] = med
                print(f"{LABEL:6} {profile:7} {route:9} FCP {med['fcp']:7.0f}  text-ready {med['ready']:7.0f}  DCL {med['dcl']:7.0f}  "
                      f"load {med['load']:7.0f}  longtasks {med['longtask_ms']:6.0f}  script {med['script_ms']:6.0f}  "
                      f"reqs {med['requests']:3.0f}  KB {med['bytes'] / 1024:7.1f}  KB<ready {med['bytes_before_ready'] / 1024:7.1f}"
                      + (f"  engine-ready {med['engine_ready']:6.0f}  open-numbers {med['open_numbers']:5.0f}" if route == "index" else ""),
                      flush=True)
        b.close()
    if OUT:
        json.dump(results, open(OUT, "w"), indent=1)


main()
