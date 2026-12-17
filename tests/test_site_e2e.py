"""Browser tests of the built website (docs/index.html) with Playwright.

Checks every page at desktop and phone widths for console errors, horizontal overflow and
empty content, and exercises the main interactions. Skipped when Playwright or Chromium is missing.
Run: python -m pytest -q tests/test_site_e2e.py
"""
import os
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
SITE = (Path(__file__).resolve().parents[1] / "docs" / "index.html").as_uri()
VIEWS = ["home", "datacenters", "clean",
         "router", "lab", "research", "trace", "compare", "savings", "credits", "workflow", "regions", "feed", "method", "dukegpt", "extension"]


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        b = None
        for kw in ({}, {"executable_path": os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")}):
            try:
                b = p.chromium.launch(**kw)
                break
            except Exception as e:  # pragma: no cover
                err = e
        if b is None:  # pragma: no cover
            pytest.skip(f"Chromium not available: {err}")
        yield b
        b.close()


def _open(browser, width, view):
    ctx = browser.new_context(viewport={"width": width, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.goto(f"{SITE}#{view}")
    page.wait_for_timeout(300)
    return ctx, page, errors


@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("view", VIEWS)
def test_view_renders_without_errors_or_overflow(browser, view, width):
    ctx, page, errors = _open(browser, width, view)
    sec = page.locator(f"#v-{view}")
    assert sec.is_visible()
    assert len(sec.inner_text()) > 200
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 1, f"{view} at {width}px overflows by {overflow}px"
    assert not errors, errors
    ctx.close()


def test_lab_chart_table_and_csv(browser):
    ctx, page, errors = _open(browser, 1280, "lab")
    assert page.locator("#lb-chart circle, #lb-chart rect, #lb-chart path").count() >= 4
    assert page.locator("#lb-tab tbody tr").count() >= 4
    assert "★" in page.locator("#lb-chart").text_content()
    page.select_option("#lb-x", "sec")
    page.select_option("#lb-cat", "agent")
    with page.expect_download() as d:
        page.click("#rx-csv")
    path = d.value.path()
    lines = Path(path).read_text().splitlines()
    assert lines[0].startswith("src,model") and len(lines) > 100
    assert not errors, errors
    ctx.close()


def test_lab_simulated_run_never_plots_or_charges(browser):
    ctx, page, errors = _open(browser, 1280, "lab")
    page.check("#lv-sim")
    page.select_option("#lv-cat", "classification")
    page.click("#lv-run")
    page.wait_for_function("document.querySelector('#lv-log').textContent.includes('Done')", timeout=10000)
    log = page.locator("#lv-log").inner_text()
    assert "SIMULATED" in log and "$0" in log
    assert "(your run)" not in page.locator("#lb-tab").inner_text()  # simulated rows are never plotted
    assert not errors, errors
    ctx.close()


def test_lab_refuses_without_key(browser):
    ctx, page, errors = _open(browser, 1280, "lab")
    page.click("#lv-run")
    assert "Paste an API key" in page.locator("#lv-log").inner_text()
    ctx.close()


def test_core_interactions(browser):
    ctx, page, errors = _open(browser, 1280, "router")
    page.select_option("#r-task", index=3)
    page.goto(f"{SITE}#trace")
    page.select_option("#t-model", "deepseek-flash")
    assert "China" in page.locator("#t-tab").inner_text()
    page.select_option("#t-model", "mistral-large-3")
    page.goto(f"{SITE}#workflow")
    n = page.locator("#w-steps .step").count()
    page.click("#w-add")
    assert page.locator("#w-steps .step").count() == n + 1
    page.goto(f"{SITE}#credits")
    n = page.locator("#k-pools .step").count()
    page.click("#k-addp")
    assert page.locator("#k-pools .step").count() == n + 1
    assert not errors, errors
    ctx.close()


def test_trace_paste_prompt_sizes_request_locally(browser):
    ctx, page, errors = _open(browser, 1280, "trace")
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.click("#t-pp summary")
    page.fill("#t-prompt", "Please summarize this report in three bullet points. " + "Revenue grew and emissions fell. " * 60)
    page.wait_for_timeout(500)
    info = page.locator("#t-pinfo").inner_text()
    assert "input tokens" in info and "Summarize" in info
    assert page.locator("#t-task").input_value() == "summarize"
    assert "at list price" in page.locator("#t-sum").inner_text()
    page.fill("#t-reply", "One. Two. Three.")
    page.wait_for_timeout(500)
    assert page.locator("#t-tok").input_value() in ("4", "5")
    assert "counted from the answer" in page.locator("#t-pinfo").inner_text()
    assert not [u for u in requests if not u.startswith("file:")], "the prompt page must not make network requests"
    stored = page.evaluate("localStorage.getItem('cc-trace')")
    assert "Revenue grew" not in (stored or "")
    page.click("#t-pclear")
    page.wait_for_timeout(400)
    assert page.locator("#t-pinfo").inner_text() == ""
    assert not errors, errors
    ctx.close()


def test_home_ask_estimate_is_local_labeled_and_never_zero_water(browser):
    ctx, page, errors = _open(browser, 1280, "home")
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    page.fill("#a-task", "CONFIDENTIAL: draft replies to 50 customer emails")
    page.click("#a-go")
    page.wait_for_timeout(400)
    out = page.locator("#a-out-wrap").inner_text()
    assert "50 tasks" in out and "L4" in out and "Unknown" in out
    assert page.locator(".ecard").count() == 6
    assert page.locator(".ecard details.how").count() == 6
    assert page.locator(".ecard .src").count() == 6  # "Where this comes from" always visible
    assert page.locator(".ecard .src").first.is_visible()
    # water: unknown is never shown as zero
    water = page.locator(".ecard").nth(2).inner_text()
    assert "Unknown" in water and "0 mL" not in water
    # Bedrock in-Region with N/A water region
    page.click("#a-adv summary")
    page.select_option("#a-path", "bedrock-in-region")
    page.select_option("#a-reg", "ap-south-1")
    page.click("#a-go")
    page.wait_for_timeout(300)
    assert "Not applicable" in page.locator(".ecard").nth(2).inner_text()
    assert "L2" in page.locator(".a-loc").inner_text()
    # cross-Region profile is pending until CloudTrail
    page.select_option("#a-path", "bedrock-us-profile")
    page.click("#a-go")
    page.wait_for_timeout(300)
    assert "pending verification" in page.locator(".a-loc").inner_text()
    with page.expect_download() as d:
        page.click("#a-csv")
    csv = Path(d.value.path()).read_text()
    assert csv.startswith("created_at,") and "CONFIDENTIAL" not in csv
    page.click("#a-best")
    page.wait_for_timeout(300)
    assert page.locator("#a-out-wrap table tbody tr").count() >= 2
    assert "CONFIDENTIAL" not in (page.evaluate("JSON.stringify(localStorage)") or "")
    assert not [u for u in requests if not u.startswith(("file:", "data:", "blob:", "https://fonts.gstatic.com/"))], requests
    assert not [u for u in requests if "CONFIDENTIAL" in u or "customer" in u]
    assert not errors, errors
    ctx.close()


def test_home_calculate_what_i_used(browser, tmp_path):
    ctx, page, errors = _open(browser, 1280, "home")
    page.click("#tab-used")
    page.fill("#u-in", "120000")
    page.fill("#u-out", "40000")
    page.fill("#u-req", "200")
    page.click("#u-go")
    page.wait_for_timeout(300)
    assert "Your actual usage" in page.locator("#a-out-wrap").inner_text()
    assert page.locator(".ecard .src").count() == 6
    page.check("input[name=u-how][value=credits]")
    page.fill("#u-cred", "5000")
    page.fill("#u-cpc", "0.01")
    page.click("#u-go")
    page.wait_for_timeout(300)
    assert "worked back from $50" in page.locator("#a-out-wrap").inner_text()
    page.select_option("#u-model", "__custom")
    page.click("#u-go")
    page.wait_for_timeout(200)
    assert "size of your model" in page.locator("#a-out-wrap").inner_text()
    page.fill("#u-csize", "70")
    page.check("input[name=u-how][value=tokens]")
    page.click("#u-go")
    page.wait_for_timeout(300)
    assert "70 B, size you entered" in page.locator("#a-out-wrap").inner_text()
    f = tmp_path / "usage.csv"
    f.write_text("model,input_tokens,output_tokens,num_requests,cost_usd\nclaude-haiku-5-5,120000,40000,200,0.032\nunknown-x,1000,500,1,0\n")
    page.check("input[name=u-how][value=file]")
    page.set_input_files("#u-file", str(f))
    page.wait_for_timeout(300)
    assert "2 model(s)" in page.locator("#u-finfo").inner_text()
    page.click("#u-go")
    page.wait_for_timeout(300)
    assert page.locator("#a-out-wrap tbody tr").count() == 2
    assert "stand-in" in page.locator("#a-out-wrap").inner_text()
    assert not errors, errors
    ctx.close()


def test_usage_export_department_breakdown(browser):
    sample = Path(__file__).resolve().parents[1] / "data_sources" / "samples" / "sample_usage_log.csv"
    ctx, page, errors = _open(browser, 1280, "home")
    page.click("#tab-used")
    page.check("input[name=u-how][value=file]")
    page.set_input_files("#u-file", str(sample))
    page.wait_for_timeout(400)
    page.click("#u-go")
    page.wait_for_timeout(500)
    txt = page.locator("#a-out-wrap").inner_text()
    assert "By department" in txt
    for d in ("Finance", "Marketing", "Engineering", "Sustainability"):
        assert d in txt
    assert "example text that will be dropped" not in txt
    assert not errors, errors
    ctx.close()
