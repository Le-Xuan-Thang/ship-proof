"""Layout rules U-1..U-5 of browser_check.py, against two fixture pages in real Chrome.

    python3 tests/test_layout.py      (needs uv and Google Chrome; skips otherwise)
"""
import functools
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/verify-staging/scripts/browser_check.py"

GOOD = """<!doctype html><html><head><meta name="viewport" content="width=device-width"><link rel="icon" href="data:,">
<style>body{margin:0;font:16px sans-serif} main{padding:16px;max-width:900px}
button{height:44px} table{width:100%}</style></head><body><main>
<h1>Keys</h1><button class="primary">New key</button>
<details data-overlay><summary>Account</summary><div>Sign out</div></details>
<script>
document.addEventListener("keydown", e => { if (e.key === "Escape") for (const d of document.querySelectorAll("details[open]")) { d.open = false; d.querySelector("summary").focus(); } });
document.addEventListener("click", e => { for (const d of document.querySelectorAll("details[open]")) if (!d.contains(e.target)) d.open = false; });
</script>
<div style="overflow-x:auto"><table><tr><td>a</td><td>b</td></tr></table></div>
</main></body></html>"""

BAD = """<!doctype html><html><head><meta name="viewport" content="width=device-width"><link rel="icon" href="data:,">
<style>body{margin:0;font:16px sans-serif} header{height:600px;background:#eee}
.tiny{height:20px;font-size:11px} .wide{width:2400px}
.over{display:none} @media (min-width:800px){.over{display:block;width:1500px}}</style></head><body>
<header>logo, switcher, twelve icons</header>
<details data-overlay><summary>Account</summary><div>Sign out</div></details>
<main><h1>Logs</h1>
<button class="primary">One</button><button class="primary">Two</button>
<button class="primary">Three</button><button class="tiny">x</button>
<div style="overflow-x:auto"><table class="wide"><tr><td>wide</td></tr></table></div>
<div class="over">page overflow on desktop only</div>
</main></body></html>"""


def chrome_available() -> bool:
    return bool(shutil.which("uv")) and any(
        Path(p).exists() for p in ("/opt/google/chrome/chrome", "/usr/bin/google-chrome",
                                   "/Applications/Google Chrome.app"))


@unittest.skipUnless(chrome_available(), "needs uv and Google Chrome")
class Layout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        (cls.dir / "good.html").write_text(GOOD)
        (cls.dir / "bad.html").write_text(BAD)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(cls.dir))
        handler.log_message = lambda *a: None
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.dir)

    def run_check(self, page: str) -> dict:
        shots = self.dir / f"shots-{page}"
        shots.mkdir()
        spec = {"base": f"http://127.0.0.1:{self.srv.server_port}", "pages": [f"/{page}.html"],
                "layout": {"primary": ".primary"}}
        r = subprocess.run(["uv", "run", "-q", "--with", "playwright", "python", "-I",
                            str(SCRIPT), str(shots)], text=True, capture_output=True,
                           env={**os.environ, "SHIP_PROOF_BROWSER": json.dumps(spec)}, timeout=300)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_good_page_passes_every_rule(self):
        res = self.run_check("good")
        self.assertTrue(res["ok"], res)
        self.assertEqual({u["code"] for u in res["layout"]}, {"U-1", "U-2", "U-3", "U-4", "U-5", "U-6"})
        self.assertTrue(all(u["ok"] for u in res["layout"]), res["layout"])

    def test_bad_page_fails_each_rule_with_a_reason(self):
        res = self.run_check("bad")
        failed = {u["code"]: u["detail"] for u in res["layout"] if not u["ok"]}
        self.assertEqual(set(failed), {"U-1", "U-2", "U-3", "U-4", "U-5", "U-6"}, res["layout"])
        self.assertIn("/bad.html", failed["U-2"])
        self.assertIn("3 primary", failed["U-4"])
        self.assertIn("Escape", failed["U-6"])


if __name__ == "__main__":
    unittest.main()
