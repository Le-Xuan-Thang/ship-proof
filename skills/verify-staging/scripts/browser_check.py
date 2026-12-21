"""browser_check.py SHOTS_DIR - open every page in real Chrome, desktop and mobile.

Config comes from $SHIP_PROOF_BROWSER (JSON: base, pages, optional cookie
{"name": ..., "env": VAR}); the cookie value is read from that env var so it
never appears in argv. Prints one JSON line: {"ok": bool, "detail": str}.
Fails on: non-200 status, console errors, uncaught exceptions, horizontal
overflow on mobile.
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

VIEWPORTS = {
    "desktop": {"viewport": {"width": 1280, "height": 800}},
    "mobile": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2,
               "is_mobile": True},
}


def main() -> None:
    shots = sys.argv[1]
    cfg = json.loads(os.environ["SHIP_PROOF_BROWSER"])
    base, pages, cookie = cfg["base"].rstrip("/"), cfg["pages"], cfg.get("cookie")
    problems = []
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        for label, opts in VIEWPORTS.items():
            ctx = b.new_context(**opts)
            if cookie:
                ctx.add_cookies([{"name": cookie["name"], "value": os.environ[cookie["env"]],
                                  "url": base}])
            pg = ctx.new_page()
            errs: list[str] = []
            pg.on("console", lambda m, errs=errs: m.type == "error" and errs.append(m.text))
            pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
            for path in pages:
                r = pg.goto(base + path)
                if not r or r.status != 200:
                    problems.append(f"{label} {path} status={r.status if r else None}")
                if label == "mobile" and pg.evaluate(
                        "document.documentElement.scrollWidth > innerWidth"):
                    problems.append(f"mobile {path} overflows horizontally")
                name = path.strip("/").replace("/", "_").replace("?", "_") or "home"
                pg.screenshot(path=f"{shots}/{label}-{name}.png", full_page=label == "desktop")
            problems += [f"{label} js error: {e[:120]}" for e in errs]
            ctx.close()
        b.close()
    print(json.dumps({"ok": not problems,
                      "detail": "; ".join(problems) or f"{len(pages)} pages x {len(VIEWPORTS)} viewports"}))


if __name__ == "__main__":
    main()
