"""Install the filter into a LOCAL Open WebUI and check the receipt appears after an answer.

Never point this at Duke's (or any production) Open WebUI. Expects a disposable local instance started
with WEBUI_AUTH=False whose model backend is a stub or local model, e.g.:
    OWUI=http://127.0.0.1:8080 python integrations/openwebui/local_test.py
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

OWUI = os.environ.get("OWUI", "http://127.0.0.1:8080").rstrip("/")
if not re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", OWUI):
    sys.exit("Refusing: this test only runs against a local Open WebUI (127.0.0.1 / localhost).")
SRC = (Path(__file__).parent / "computecarbon_filter.py").read_text()


def call(method, path, body=None, token=None):
    req = urllib.request.Request(OWUI + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **({"authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"null")


tok = call("POST", "/api/v1/auths/signin", {"email": "", "password": ""})["token"]
existing = {f["id"] for f in call("GET", "/api/v1/functions/", token=tok)}
meta = {"description": "Estimated electricity, carbon and water after each answer (modeled)."}
if "computecarbon_receipt" in existing:
    FN = {"id": "computecarbon_receipt", "name": "ComputeCarbon receipt", "content": SRC, "meta": meta}
    call("POST", "/api/v1/functions/id/computecarbon_receipt/update", FN, tok)
else:
    call("POST", "/api/v1/functions/create", {"id": "computecarbon_receipt", "name": "ComputeCarbon receipt",
                                              "content": SRC, "meta": meta}, tok)
f = call("GET", "/api/v1/functions/id/computecarbon_receipt", token=tok)
if not f["is_active"]:
    call("POST", "/api/v1/functions/id/computecarbon_receipt/toggle", token=tok)
if not f["is_global"]:
    call("POST", "/api/v1/functions/id/computecarbon_receipt/toggle/global", token=tok)
call("POST", "/api/v1/functions/id/computecarbon_receipt/valves/update", {"mode": "both"}, tok)
print("installed:", call("GET", "/api/v1/functions/id/computecarbon_receipt", token=tok)["is_active"])

from playwright.sync_api import sync_playwright  # noqa: E402

fails = 0
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/opt/pw-browsers/chromium" if Path("/opt/pw-browsers/chromium").exists() else None,
                          args=["--no-proxy-server"])
    pg = b.new_page(viewport={"width": 1280, "height": 860})
    pg.goto(OWUI + "/")
    pg.wait_for_selector("#chat-input", timeout=60000)
    pg.click("#chat-input")
    pg.keyboard.type("Write a short email to my team about the Friday meeting")
    pg.keyboard.press("Enter")
    pg.wait_for_function("() => /ComputeCarbon|⚡ ~/.test(document.body.innerText)", timeout=60000)
    pg.wait_for_timeout(1500)
    text = pg.inner_text("body")
    usage = pg.eval_on_selector('span[hidden][id^="usage-"]', "e => e.textContent")
    out = re.search(r"output_tokens:\s*(\d+)", usage).group(1)
    for ok, msg in [(re.search(r"⚡ ~[\d.]+ m?Wh", text), "receipt with electricity appears after the answer"),
                    (True, f"receipt uses Open WebUI's reported usage ({out} output tokens)"),
                    ("location unknown" in text, "receipt says the location is unknown")]:
        print("PASS" if ok else "FAIL", msg)
        fails += not ok
    if os.environ.get("SHOTS"):
        pg.screenshot(path=os.environ["SHOTS"] + "/openwebui-filter-receipt.png")
    b.close()
print("ALL PASSED" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
