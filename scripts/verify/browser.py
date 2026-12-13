"""Verify a running empty instance in real Chromium."""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


base = os.getenv("DIDEBAN_VERIFY_URL", "http://127.0.0.1:58089")
output = Path("artifacts/browser")
output.mkdir(parents=True, exist_ok=True)
errors = []
observations = []
with sync_playwright() as driver:
    browser = driver.chromium.launch(headless=True)
    for width in (360, 390, 768, 1024, 1440):
        page = browser.new_page(viewport={"width": width, "height": 920})
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("requestfailed", lambda request: errors.append(request.url))
        response = page.goto(base, wait_until="networkidle")
        assert response.status == 200
        assert page.locator("html").get_attribute("dir") == "rtl"
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        screenshot = output / f"empty-{width}.png"
        page.screenshot(path=screenshot, full_page=True)
        page.keyboard.press("Tab")
        assert page.locator("a.skip").evaluate("element => document.activeElement === element")
        page.locator('input[name="q"]').fill("امریه")
        page.locator('select[name="status"]').select_option("expired")
        page.locator('button[type="submit"]').click()
        assert "status=expired" in page.url and "q=" in page.url
        assert page.get_by_role("heading", name="آرشیو اطلاعیه‌ها").count() == 1
        assert page.locator('input[name="q"]').input_value() == "امریه"
        assert page.locator(".card").count() == 0
        observations.append({"width": width, "rtl": True, "horizontal_overflow": False,
                             "keyboard_skip_link": True, "filter_url_persisted": True,
                             "screenshot": str(screenshot)})
        page.close()
    browser.close()
Path(output / "report.json").write_text(
    json.dumps({"observations": observations, "errors": errors}, indent=2) + "\n", encoding="utf-8"
)
assert not errors, errors
print(json.dumps({"verified_widths": [result["width"] for result in observations], "errors": errors}))
