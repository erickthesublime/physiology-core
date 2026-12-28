"""Optional real-browser integration test. Run against app with an isolated test DB."""
import os
from playwright.sync_api import sync_playwright, expect
URL=os.environ.get("PHYSIOLOGY_TEST_URL")
if not URL:
    raise SystemExit("Set PHYSIOLOGY_TEST_URL to a server running with a separate temporary PHYSIOLOGY_DB.")
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--enable-unsafe-swiftshader","--use-angle=swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":900},device_scale_factor=1)
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(URL)
    expect(page.locator(".structure")).to_have_count(11)
    expect(page.locator(".viewer-status")).to_have_count(0,timeout=20000)
    canvas=page.locator("canvas");expect(canvas).to_be_visible()
    # Select actual geometry by raycast; probe interior of centered model until hit.
    bounds=canvas.bounding_box()
    found=False
    for dx,dy in [(0,0),(-40,0),(40,0),(0,-70),(0,70),(-60,-70),(60,70),(-80,80),(80,-80)]:
        page.mouse.click(bounds["x"]+bounds["width"]/2+dx,bounds["y"]+bounds["height"]/2+dy)
        try:
            page.locator(".detail-heading").wait_for(timeout=700);found=True;break
        except Exception: pass
    assert found,"Geometry raycast did not select an anatomical object"
    page.get_by_role("button",name="Isolate",exact=True).click()
    expect(page.get_by_text("Isolated structure")).to_be_visible()
    page.get_by_role("button",name="Show all").click()
    page.get_by_role("button",name="short head of biceps brachii",exact=True).click()
    expect(page.locator(".detail-heading")).to_contain_text("FMA37684")
    page.get_by_label("New anatomical note").fill("Browser smoke test note")
    page.get_by_role("button",name="Save note").click()
    expect(page.get_by_text("Browser smoke test note",exact=True)).to_be_visible()
    page.get_by_role("button",name="+ New",exact=True).click()
    page.get_by_label("Name",exact=True).fill("Browser right curl")
    page.get_by_label("right brachialis",exact=True).check()
    page.get_by_role("button",name="Save movement").click()
    expect(page.get_by_text("Browser right curl",exact=True).first).to_be_visible()
    page.get_by_role("button",name="Record",exact=True).click()
    page.get_by_label("Resistance",exact=True).fill("25")
    page.get_by_label("Repetitions",exact=True).fill("8")
    page.get_by_role("button",name="Record execution").click()
    expect(page.get_by_text("Execution saved.")).to_be_visible()
    page.reload()
    page.get_by_role("button",name="brachialis",exact=True).click()
    expect(page.locator(".inspector")).to_contain_text("25 lb × 8 reps")
    page.get_by_role("button",name="short head of biceps brachii",exact=True).click()
    expect(page.locator(".inspector")).to_contain_text("Browser smoke test note")
    expect(page.locator(".inspector")).to_contain_text("25 lb × 8 reps")
    page.screenshot(path="/tmp/physiology-smoke.png")
    assert not errors,errors
    browser.close()
print("PASS: real WebGL raycast, isolation, notes, movement, execution, reload, shared anatomy history")
