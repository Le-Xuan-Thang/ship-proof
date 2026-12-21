"""browser_check.py SHOTS_DIR - open every page in real Chrome, desktop and mobile.

Config comes from $SHIP_PROOF_BROWSER (JSON: base, pages, optional cookie
{"name": ..., "env": VAR}); the cookie value is read from that env var so it
never appears in argv. Prints one JSON line: {"ok": bool, "detail": str}.
Fails on: non-200 status, console errors, uncaught exceptions.
Also measures layout rules U-1..U-5 (layout_rules.js) and U-6 (overlays) on every page and
viewport; optional "layout" settings: primary (CSS selector of primary
buttons), max_primary, title_max (fraction of the phone screen), min_tap (px),
controls (selector of tappable controls), overlays (selector of <details>
popovers and menus that must close on Escape and on an outside click, U-6).
Prints one JSON line: {"ok", "detail", "layout": [{"code", "ok", "detail"}]}.
"""
import json
import os
import sys

from pathlib import Path

from playwright.sync_api import sync_playwright

RULES = (Path(__file__).with_name("layout_rules.js")).read_text()
LAYOUT = {"primary": "button.primary, .btn.primary, [data-primary]", "max_primary": 2,
          "title_max": 1 / 3, "min_tap": 40,
          "controls": "button, select, input:not([type=checkbox]):not([type=radio])"
                      ":not([type=hidden]), [role=button], nav a",
          "overlays": "details[data-overlay]"}
NAMES = {"U-1": "page fits the window", "U-2": "nothing clipped on desktop",
         "U-3": "content first on a phone", "U-4": "few primary buttons per screen",
         "U-5": "tap targets big enough on a phone",
         "U-6": "menus and popovers close on Escape and outside click"}


def overlay_problems(pg, selector: str) -> list[str]:
    """Open each overlay, press Escape, reopen, click outside: it must close both
    times and Escape must give focus back to its trigger (APG menu button)."""
    out = []
    items = pg.locator(selector)
    for i in range(items.count()):
        d = items.nth(i)
        trigger = d.locator("summary").first
        if not trigger.is_visible():
            continue
        name = (trigger.inner_text() or "").strip().replace("\n", " ")[:24]
        is_open = lambda: d.evaluate("e => e.open")
        trigger.click()
        if not is_open():
            out.append(f'"{name}" does not open')
            continue
        pg.keyboard.press("Escape")
        if is_open():
            out.append(f'"{name}" stays open after Escape')
            d.evaluate("e => { e.open = false; }")
        elif not trigger.evaluate("e => document.activeElement === e"):
            out.append(f'"{name}" does not return focus to its trigger after Escape')
        trigger.click()
        spot = pg.evaluate("""(d) => {
            const box = d.getBoundingClientRect();
            const h = [...document.querySelectorAll('h1, main p, main')].find(
                (e) => !d.contains(e) && !e.contains(d) && e.getBoundingClientRect().height > 0);
            const r = h ? h.getBoundingClientRect() : {left: innerWidth - 4, top: innerHeight - 4, width: 2, height: 2};
            return {x: r.left + Math.min(4, r.width / 2), y: r.top + Math.min(4, r.height / 2)};
        }""", d.element_handle())
        pg.mouse.click(spot["x"], spot["y"])
        if is_open():
            out.append(f'"{name}" stays open after an outside click')
            d.evaluate("e => { e.open = false; }")
    return out

VIEWPORTS = {
    "desktop": {"viewport": {"width": 1280, "height": 800}},
    "mobile": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2,
               "is_mobile": True},
}


def main() -> None:
    shots = sys.argv[1]
    cfg = json.loads(os.environ["SHIP_PROOF_BROWSER"])
    base, pages, cookie = cfg["base"].rstrip("/"), cfg["pages"], cfg.get("cookie")
    lay = {**LAYOUT, **cfg.get("layout", {})}
    problems, found = [], {code: [] for code in NAMES}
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
                for f in pg.evaluate(RULES, {
                        "mobile": label == "mobile", "primary": lay["primary"],
                        "maxPrimary": lay["max_primary"], "titleMax": lay["title_max"],
                        "minTap": lay["min_tap"], "controls": lay["controls"]}):
                    found[f["code"]].append(f"{label} {path}: {f['problem']}")
                found["U-6"] += [f"{label} {path}: {p}" for p in overlay_problems(pg, lay["overlays"])]
                name = path.strip("/").replace("/", "_").replace("?", "_") or "home"
                pg.screenshot(path=f"{shots}/{label}-{name}.png", full_page=label == "desktop")
            problems += [f"{label} js error: {e[:120]}" for e in errs]
            ctx.close()
        b.close()
    layout = [{"code": code, "name": NAMES[code], "ok": not hits,
               "detail": "; ".join(hits[:6]) + (f" (+{len(hits) - 6} more)" if len(hits) > 6 else "")}
              for code, hits in found.items()]
    print(json.dumps({"ok": not problems,
                      "detail": "; ".join(problems) or f"{len(pages)} pages x {len(VIEWPORTS)} viewports",
                      "layout": layout}))


if __name__ == "__main__":
    main()
