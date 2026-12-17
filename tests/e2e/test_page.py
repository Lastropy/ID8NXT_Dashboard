"""Browser smoke test. Run with `python run.py e2e`; skipped when Playwright is missing."""

import socket
import threading
import time

import pytest

# pytest passes fixtures in by parameter name, so tests reuse the fixture names.
# Test names say what they check.
# pylint: disable=redefined-outer-name,missing-function-docstring

pytest.importorskip("playwright")
# pylint: disable=wrong-import-position  # imports must follow importorskip
import uvicorn
from playwright.sync_api import expect, sync_playwright

from app.main import app

# pylint: enable=wrong-import-position


@pytest.fixture(scope="module")
def base_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(browser, base_url):
    page = browser.new_page()
    page.errors = []
    page.on("console", lambda m: m.type == "error" and page.errors.append(m.text))
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(base_url)
    page.wait_for_selector("#services tbody tr[data-service]")
    yield page
    page.close()


def test_loads_cleanly_and_flags_search(page):
    expect(page.locator(".alert", has_text="search").filter(has_text="Critical")).to_be_visible()
    expect(page.locator("#services tbody tr").first).to_have_attribute("data-service", "search")
    assert page.errors == []


def test_service_filter_updates_table_and_url(page):
    page.select_option("#f-service", "ledger")
    expect(page.locator("#services tbody tr")).to_have_count(1)
    assert "service=ledger" in page.url


def test_from_after_to_shows_error(page):
    page.fill("#f-end", "2026-10-10")
    page.fill("#f-start", "2026-10-20")
    expect(page.locator("#error")).to_be_visible()
