"""Take the welcome-guide screenshots of the running test app (port 8790) with Edge.

Writes raw/<name>.png and raw/<name>.json (CSS-pixel rectangles of the things to
point at, relative to the shot). annotate.py then draws the red marks.
"""
import json
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8790"
OUT = Path(__file__).parent / "raw"
OUT.mkdir(exist_ok=True)
SCALE = 1.5


def api(method, path, body=None, ctype="application/json"):
    req = urllib.request.Request(BASE + "/api" + path, data=body, method=method,
                                 headers={"Content-Type": ctype} if body else {})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read() or b"null")


def rect(page, locator):
    b = locator.bounding_box()
    return {"x": b["x"], "y": b["y"], "w": b["width"], "h": b["height"]}


def shot(page, name, clip, targets):
    """clip: dict x,y,w,h (viewport CSS px); targets: list of (kind, rect) in viewport px."""
    page.screenshot(path=str(OUT / f"{name}.png"), clip={"x": clip["x"], "y": clip["y"],
                                                         "width": clip["w"], "height": clip["h"]})
    rel = [{"kind": k, "x": r["x"] - clip["x"], "y": r["y"] - clip["y"], "w": r["w"], "h": r["h"]}
           for k, r in targets]
    (OUT / f"{name}.json").write_text(json.dumps({"scale": SCALE, "targets": rel}, indent=1))
    print("shot", name)


def pad(r, p=10):
    return {"x": r["x"] - p, "y": r["y"] - p, "w": r["w"] + 2 * p, "h": r["h"] + 2 * p}


def union(*rs, p=0):
    x0 = min(r["x"] for r in rs); y0 = min(r["y"] for r in rs)
    x1 = max(r["x"] + r["w"] for r in rs); y1 = max(r["y"] + r["h"] for r in rs)
    return pad({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}, p)


with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge", headless=True)
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=SCALE)
    ctx.add_init_script("localStorage.setItem('fec-welcome-guide-seen','1')")
    page = ctx.new_page()

    # 1. Start an analysis
    page.goto(BASE + "/batches/")
    page.wait_for_selector("text=Recent analyses")
    page.wait_for_timeout(800)
    label = page.locator("input[placeholder^='e.g. Patient']")
    label.fill("Slide 13 – participant 046")
    card = page.locator("form").locator("xpath=ancestor::div[contains(@class,'rounded-xl')][1]")
    epg = page.get_by_label("EPG multiplier")
    drop = page.get_by_text("Drop images or a ZIP here").locator("xpath=ancestor::*[contains(@class,'border-dashed')][1]")
    start = page.get_by_role("button", name="Start analysis")
    shot(page, "1-upload", pad(rect(page, card), 16),
         [("1", rect(page, label)), ("2", rect(page, epg)), ("3", rect(page, drop)), ("4", rect(page, start))])

    # 2. Counting: a real batch in progress
    data = Path(sys.argv[1]).read_bytes()
    b = api("POST", "/batches", json.dumps({"name": "Slide 13 – participant 046", "epg_factor": 24}).encode())
    bd = uuid.uuid4().hex
    body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"p.zip\"\r\n"
            f"Content-Type: application/zip\r\n\r\n").encode() + data + f"\r\n--{bd}--\r\n".encode()
    api("POST", f"/batches/{b['id']}/upload", body, f"multipart/form-data; boundary={bd}")
    api("POST", f"/batches/{b['id']}/run-inference")
    page.goto(BASE + f"/batches/view/?id={b['id']}")
    page.wait_for_selector("text=Running YOLOv8 detection", timeout=30000)
    page.wait_for_timeout(2500)
    prog = page.locator(".w-72").first
    shot(page, "2-progress", {"x": 340, "y": 220, "w": 600, "h": 330}, [("ring", rect(page, prog))])
    # wait for this batch to finish so it doesn't run during the other shots
    while api("GET", f"/batches/{b['id']}/status")["status"] != "done":
        time.sleep(2)
    page.wait_for_selector("text=Overlap check", timeout=120000)
    page.wait_for_timeout(1500)
    bar = page.get_by_text("Checking for overlapping images").locator("xpath=ancestor::div[contains(@class,'border-b')][1]")
    if bar.count():
        shot(page, "2b-overlap-running", {"x": 0, "y": 0, "w": 1280, "h": 420}, [("ring", rect(page, bar))])
    while api("GET", f"/batches/{b['id']}/dedup")["state"] == "running":
        time.sleep(2)

    # 3. Final: green bar on the batch with eggs (batch 1)
    page.goto(BASE + "/batches/view/?id=1")
    page.wait_for_selector("text=Overlap check finished", timeout=60000)
    page.wait_for_timeout(1500)
    green = page.get_by_text("Overlap check finished").locator("xpath=ancestor::div[contains(@class,'border-b')][1]")
    shot(page, "3-final", {"x": 0, "y": 0, "w": 1280, "h": 470}, [("ring", rect(page, green))])

    # 4. Review: the first photo needs review; select its amber box
    boxes = page.locator("div[style*='cursor: pointer'][style*='position: absolute']")
    page.wait_for_timeout(1500)
    n = boxes.count()
    print("boxes on first photo:", n)
    picked = None
    for i in range(n):
        bx = boxes.nth(i)
        st = bx.get_attribute("style") or ""
        if "245, 158, 11" in st or "f59e0b" in st.lower() or "217, 119, 6" in st:
            picked = bx
            break
    if picked is None and n:
        picked = boxes.first
    picked.scroll_into_view_if_needed()
    picked.click()
    page.wait_for_timeout(800)
    confirm = page.get_by_role("button", name="✓ Confirm").first
    remove = page.get_by_role("button", name="✕ Remove").first
    confirm.scroll_into_view_if_needed()
    page.wait_for_timeout(500)
    listpanel = page.locator(".w-64").first
    vp = page.viewport_size
    targets = [("1", rect(page, listpanel)), ("2", rect(page, picked)),
               ("3", rect(page, confirm)), ("3", rect(page, remove))]
    page.screenshot(path=str(OUT / "4-review-full.png"))
    shot(page, "4-review", {"x": 0, "y": 0, "w": vp["width"], "h": vp["height"]}, targets)
    addbox = page.get_by_role("button", name="Add box").first
    markrev = page.get_by_role("button", name="Mark reviewed").first
    page.evaluate("window.scrollTo(0, 0)")
    addbox.scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    tb = union(rect(page, addbox), rect(page, markrev), p=0)
    shot(page, "4b-tools", {"x": max(0, tb["x"] - 420), "y": max(0, tb["y"] - 60), "w": min(1280, tb["w"] + 520), "h": 160},
         [("1", rect(page, markrev)), ("2", rect(page, addbox))])

    # 5. Download + 6. Finish (toolbar at the top)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(400)
    excel = page.get_by_role("button", name="Excel")
    csv = page.get_by_role("button", name="CSV")
    finish = page.get_by_role("button", name="Finish batch")
    tool = union(rect(page, excel), rect(page, finish))
    clip = {"x": 560, "y": 0, "w": 720, "h": 150}
    shot(page, "5-download", clip, [("1", rect(page, excel)), ("2", rect(page, csv))])
    shot(page, "6-finish-button", clip, [("1", rect(page, finish))])
    finish.click()
    page.wait_for_selector("text=Have you finished checking", timeout=5000)
    page.wait_for_timeout(500)
    dlg = page.locator("[role=dialog] > div").first
    yes = page.get_by_role("button", name="Yes, I'm done")
    keep = page.get_by_role("button", name="No, keep checking")
    shot(page, "6-finish-dialog", pad(rect(page, dlg), 30), [("1", rect(page, yes)), ("2", rect(page, keep))])
    keep.click()   # don't actually finish the test batch

    browser.close()
