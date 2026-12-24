"""Browser integration test. Run against a disposable project only."""

import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright


@contextmanager
def disposable():
    with tempfile.TemporaryDirectory() as folder:
        proc = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).with_name("cathedral.py")),
                "review",
                "--no-browser",
                "--port",
                "0",
                "--project",
                folder,
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            for line in proc.stdout:
                if line.startswith("Review at "):
                    yield line.split()[-1]
                    return
            raise RuntimeError("Review server failed to start")
        finally:
            proc.terminate()
            proc.wait()


with disposable() as url, sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    p = browser.new_page(viewport={"width": 1360, "height": 920})
    p.set_default_timeout(6500)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(url)
    p.wait_for_selector("#overview[data-ready]")
    p.locator("#queue button").first.click()
    p.wait_for_selector('#crop2[data-ready="15"]')
    p.wait_for_function(
        "document.querySelector('#values').innerText.includes('12.444')"
    )
    p.locator("label").filter(has=p.locator("#entry")).hover()
    assert "sorting rail" in p.inner_text("#fieldTip")
    p.keyboard.press("Escape")
    assert p.is_hidden("#fieldTip")
    p.focus("#travel")
    assert "selected branch" in p.inner_text("#fieldTip")
    p.fill("#note", "Tutorial draft")
    p.click("#firstTime")
    p.wait_for_selector("#guideTitle")
    assert p.locator("#guide li").count() == 5
    p.keyboard.press("ArrowRight")
    p.click("#finishGuide")
    assert p.input_value("#note") == "Tutorial draft"
    assert p.input_value("#jump") == "13"
    p.select_option("#routeZoom", "2")
    print(p.locator("#metrics").inner_text())
    p.focus("#scrub")
    for key, page in [
        ("ArrowRight", 16),
        ("Shift+ArrowLeft", 15),
        ("Shift+ArrowRight", 16),
        ("ArrowLeft", 13),
    ]:
        p.keyboard.press(key)
        p.wait_for_selector(f'#overview[data-ready="{page}"]')
        assert p.locator("#crop2").get_attribute("data-ready") == "15"
        assert p.locator("#detail").is_visible()
    p.click("#next3")
    p.wait_for_selector('#overview[data-ready="16"]')
    p.locator("#overview").click(position={"x": 180, "y": 100}, modifiers=["Shift"])
    p.select_option("#travel", "U")
    p.fill("#note", "Check route")
    p.click("#save")
    p.wait_for_function(
        "document.querySelector('#msg').innerText.includes('Saved page')"
    )
    p.reload()
    p.locator("#queue button").first.click()
    assert p.input_value("#travel") == "U"
    assert p.input_value("#note") == "Check route"
    p.click("#new")
    for tool, y in [("fluid", 80), ("bg", 30)]:
        p.click("#" + tool)
        for idx in [1, 2]:
            p.locator("#crop" + str(idx)).click(position={"x": 110, "y": y})
    p.wait_for_function("document.querySelector('#values').innerText.includes('9')")
    p.click("#undo")
    p.locator("#crop2").click(position={"x": 110, "y": 30})
    p.click("#draft")
    p.wait_for_function(
        "document.querySelector('#msg').innerText.includes('Saved page')"
    )
    p.click("#export")
    p.wait_for_function(
        "document.querySelector('#msg').innerText.includes('events.csv')"
    )
    assert p.is_visible("#exportNotice")
    assert p.inner_text("#exportText") == p.inner_text("#msg")
    assert "manifest.json" in p.inner_text("#exportText")
    p.click("#dismissExport")
    assert p.is_hidden("#exportNotice")
    assert not errors, errors
    print("Saved, reloaded, created, edited and exported")
    browser.close()
