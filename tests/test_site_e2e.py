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
VIEWS = ["home", "router", "lab", "trace", "compare", "savings", "credits", "workflow", "regions", "feed", "method"]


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
