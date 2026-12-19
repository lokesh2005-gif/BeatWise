"""Playwright end-to-end tests for BDM mobile flow (390x844) and Manager view."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
REAL_DB = ROOT / "data" / "processed" / "app.db"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory):
    db_path = tmp_path_factory.mktemp("e2e") / "e2e.db"
    shutil.copy2(REAL_DB, db_path)
    port = _free_port()
    env = os.environ.copy()
    env["BEATWISE_DB"] = str(db_path)

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "src.api.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://127.0.0.1:{port}"
    for _ in range(40):
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.25)
    yield base_url, db_path
    proc.terminate()
    proc.wait(timeout=5)


def test_bdm_full_flow_and_offline_sync(live_server) -> None:
    base_url, _ = live_server
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()

        # 1. Choose BDM002
        page.goto(f"{base_url}/?demo=1")
        page.locator("button[data-code='BDM002']").click()
        page.wait_for_selector("article[data-stop]")

        # 2. Open first stop
        first_card = page.locator("article[data-stop]").first
        first_code = first_card.get_attribute("data-stop")
        first_card.get_by_role("link", name="Open").click()
        page.wait_for_selector("#btn-start-checkin")

        # 3. Check in with simulated exact location
        page.locator("#btn-start-checkin").click()
        page.wait_for_selector("#demo-geo-select")
        page.select_option("#demo-geo-select", "exact")
        page.wait_for_selector("#btn-go-visit, #btn-confirm-shop")
        if page.locator("#btn-go-visit").count():
            page.locator("#btn-go-visit").click()
        else:
            page.locator("#btn-confirm-shop").click()

        # 4. Checklist: answer 2, skip 1, finish
        page.wait_for_selector("#btn-skip")
        page.locator("#btn-skip").click()
        page.locator(".option-chip").first.click()
        page.locator("#btn-next").click()
        page.locator("#btn-finish-main").click()
        page.wait_for_selector("#btn-submit-complete")
        page.locator("#btn-submit-complete").click()
        page.wait_for_selector("text=Visit completed")

        # 5. My Day shows it
        page.goto(f"{base_url}/#/summary")
        page.wait_for_selector(f"text={first_code}")

        # 6. Beat no longer lists it as pending
        page.goto(f"{base_url}/#/beat")
        page.wait_for_selector("article[data-stop]")
        assert page.locator(f"article[data-stop='{first_code}']").count() == 0

        # 7. Offline test on second stop -> reconnect syncs
        second_card = page.locator("article[data-stop]").first
        second_card.get_by_role("link", name="Open").click()
        page.wait_for_selector("#btn-start-checkin")
        ctx.set_offline(True)
        page.locator("#btn-start-checkin").click()
        page.wait_for_selector("#btn-cont-nogps")
        page.locator("#btn-cont-nogps").click()
        page.wait_for_selector("#btn-quick-attempt")
        page.locator("#btn-quick-attempt").click()
        page.locator("#btn-submit-complete").click()
        ctx.set_offline(False)
        page.wait_for_timeout(1500)

        # 8. Manager page
        page.goto(f"{base_url}/manager.html")
        page.wait_for_selector("text=BeatWise Manager Overview")
        browser.close()
