"""Actual UI + CLI regression; use a separate empty PHYSIOLOGY_DB server."""
import json, os, subprocess, sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
URL=os.environ["PHYSIOLOGY_TEST_URL"]
ROOT=Path(__file__).resolve().parents[1]
expect.set_options(timeout=15000)

def cli(*args,body=None):
    r=subprocess.run([sys.executable,str(ROOT/"agent.py"),"--url",URL,*args],
                     input=json.dumps(body) if body is not None else None,text=True,capture_output=True)
    assert r.returncode==0,r.stderr
    return json.loads(r.stdout)

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--enable-unsafe-swiftshader","--use-angle=swiftshader"])
    page=browser.new_page(viewport={"width":1440,"height":900});errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    a=cli("register-movement","Fidelity press")
    b=cli("register-movement","Fidelity curl")
    page.goto(URL)
    page.get_by_role("button",name="Programs",exact=True).click()
    page.locator(".workout-library").get_by_role("button",name="+ New",exact=True).last.click()
    page.get_by_label("Prescription name").fill("Fidelity superset")
    for i,m in enumerate((a,b),1):
        page.get_by_label("Prescription movement").select_option(m["id"])
        page.get_by_role("button",name="+ Add set").click()
        page.get_by_label(f"Prescription repetitions {i}",exact=True).fill("8" if i==1 else "12")
        page.get_by_label(f"Prescription superset {i}",exact=True).fill("A")
    page.get_by_label("Prescription maximum repetitions 1").fill("10")
    page.get_by_label("Prescription resistance 2").fill("0")
    expect(page.get_by_label("Prescription resistance 1")).to_have_value("")
    page.get_by_role("button",name="Save prescription").click()
    expect(page.get_by_role("status")).to_contain_text("Saved distinct prescription")
    expect(page.locator(".workout-content")).to_contain_text("Unspecified resistance × 8–10 reps")
    expect(page.locator(".workout-content")).to_contain_text("0 lb × 12 reps")
    expect(page.locator(".workout-content").get_by_text("Superset 1",exact=True)).to_have_count(2)
    original=next(x for x in cli("prescriptions") if x["name"]=="Fidelity superset")
    page.get_by_role("button",name="Fork draft").click()
    expect(page.get_by_label("Prescription resistance 1")).to_have_value("")
    expect(page.get_by_label("Prescription maximum repetitions 1")).to_have_value("10")
    page.get_by_label("Prescription superset 1").fill("renamed")
    page.get_by_label("Prescription superset 2").fill("renamed")
    page.get_by_role("button",name="Save prescription").click()
    expect(page.get_by_role("status")).to_contain_text("Unchanged: reused original")
    page.get_by_role("button",name="Schedule session").click()
    expect(page.locator(".workout-set").first).to_contain_text("Unspecified resistance × 8–10 reps")
    page.get_by_role("button",name="Begin workout").click()
    page.get_by_role("button",name="Record set",exact=True).first.click()
    expect(page.get_by_label("Actual resistance")).to_have_value("")
    expect(page.get_by_label("Actual repetitions")).to_have_value("")
    page.get_by_label("Actual resistance").fill("35")
    page.get_by_label("Actual repetitions").fill("9")
    page.get_by_role("button",name="Save actual set").click()
    expect(page.locator(".workout-set").first).to_contain_text("35 lb × 9 reps")
    expect(page.locator(".workout-set").first.get_by_text("deviation",exact=True)).to_have_count(0)
    page.get_by_role("button",name="Record set",exact=True).click()
    expect(page.get_by_label("Actual resistance")).to_have_value("0")
    page.get_by_label("Actual repetitions").fill("13")
    page.get_by_role("button",name="Save actual set").click()
    expect(page.locator(".workout-set").last).to_contain_text("deviation")
    page.get_by_role("button",name="Finish workout").click()
    expect(page.locator(".workout-title")).to_contain_text("completed")
    page.reload()
    page.get_by_role("button",name="Programs",exact=True).click()
    page.locator(".workout-library").get_by_role("button",name="Fidelity superset",exact=False).click()
    expect(page.locator(".workout-content")).to_contain_text("8–10 reps")
    # Agent creation/fork/scheduling/recording through the same validated API.
    same=cli("save-prescription","--file","-",body={"name":"Same","source_id":original["id"],"sets":original["sets"]})
    assert same["id"]==original["id"]
    varied=[dict(x) for x in original["sets"]];varied[0]["repetitions_max"]=11
    fork=cli("save-prescription","--file","-",body={"name":"CLI fork","source_id":original["id"],"sets":varied})
    assert fork["id"]!=original["id"]
    w=cli("schedule-prescription",fork["id"],"2026-12-28T12:00:00Z")
    assert w["sets"][0]["repetitions_max"]==11 and w["sets"][0]["resistance"] is None
    cli("workout-state",w["id"],"start")
    result=cli("record-execution","--file","-",body={"workout_id":w["id"],"planned_set_id":w["sets"][0]["id"],"movement_id":a["id"],"resistance":None,"unit":"lb","repetitions":10,"performed_at":"2026-12-28T12:00:00Z"})
    assert result["resistance"] is None
    cli("skip-set",w["id"],w["sets"][1]["id"])
    cli("workout-state",w["id"],"finish")
    # Direct dated workout editor uses the same fidelity fields.
    page.get_by_role("button",name="Workouts",exact=True).click()
    page.get_by_role("button",name="+ New workout").click()
    page.get_by_label("Name",exact=True).fill("Direct grouped plan")
    page.get_by_label("Movement to add").select_option(a["id"])
    page.get_by_role("button",name="+ Add set").click()
    page.get_by_label("Planned repetitions 1",exact=True).fill("6")
    page.get_by_label("Planned maximum repetitions 1").fill("8")
    page.get_by_label("Planned superset 1").fill("round")
    page.get_by_label("Movement to add").select_option(b["id"])
    page.get_by_role("button",name="+ Add set").click()
    page.get_by_label("Planned repetitions 2",exact=True).fill("10")
    page.get_by_label("Planned superset 2").fill("round")
    page.get_by_label("Planned resistance 2").fill("0")
    page.get_by_role("button",name="Save plan").click()
    expect(page.locator(".workout-set").first).to_contain_text("Unspecified resistance × 6–8 reps")
    expect(page.locator(".workout-set").last).to_contain_text("0 lb × 10 reps")
    page.get_by_role("button",name="Edit plan").click()
    expect(page.get_by_label("Planned maximum repetitions 1")).to_have_value("8")
    expect(page.get_by_label("Planned resistance 1")).to_have_value("")
    expect(page.get_by_label("Planned superset 1")).to_have_value("1")
    page.get_by_role("button",name="Save plan").click()
    expect(page.locator(".workout-set")).to_have_count(2)
    assert not errors,errors
    browser.close()
print("PASS: prescription UI, grouped range/zero/unknown, exact actuals, deviations, reload, CLI fork/schedule/record")
