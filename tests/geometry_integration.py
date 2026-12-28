"""Opt-in real BodyParts3D/Blender/CLI/browser test; never uses real database.

Run from repository root with python tests/geometry_integration.py
Requires generated baseline, Blender, Playwright and Chromium.
"""
import json, math, os, shutil, socket, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from anatomy.geometry import activate, verify
from fastapi.testclient import TestClient
from backend.app import create_app
from playwright.sync_api import sync_playwright, expect

PARENT="FMA13373"
PART="FMA34690"
LABEL="clavicular part of right pectoralis major"

def post(client,path,data):
    r=client.post("/api"+path,json=data)
    assert r.status_code==201,r.text
    return r.json()

def start(db,assets,port):
    code=f"from backend.app import create_app; import uvicorn; uvicorn.run(create_app({str(db)!r},{str(assets)!r}),host='127.0.0.1',port={port},log_level='warning')"
    proc=subprocess.Popen([sys.executable,"-c",code],cwd=ROOT)
    url=f"http://127.0.0.1:{port}"
    for _ in range(100):
        if proc.poll() is not None:raise RuntimeError("Test server exited")
        try:
            with urlopen(url+"/api/manifest",timeout=0.5):return proc,url
        except OSError:time.sleep(.1)
    proc.terminate();proc.wait();raise RuntimeError("Test server not ready")

def stop(proc):
    proc.terminate();proc.wait(timeout=15)

def cli(url,assets,raw,aid):
    return subprocess.run([sys.executable,str(ROOT/"agent.py"),"--url",url,"acquire-geometry",aid,"--anatomy-root",str(assets.parent)],cwd=ROOT,text=True,capture_output=True)

def projected_center(parts,target,rect):
    # Match the viewer's default perspective framing using the official GLB bounds.
    def glb_bounds(p):
        a,b=p["bounds_blender_m"]
        return (a[0],a[2],-b[1]),(b[0],b[2],-a[1])
    def dot(a,b):return sum(x*y for x,y in zip(a,b))
    def norm(a):
        length=math.sqrt(dot(a,a));return [x/length for x in a]
    def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    bounds=[glb_bounds(p) for p in parts]
    lo=[min(b[0][i] for b in bounds) for i in range(3)]
    hi=[max(b[1][i] for b in bounds) for i in range(3)]
    center=[(a+b)/2 for a,b in zip(lo,hi)]
    radius=math.sqrt(sum((b-a)**2 for a,b in zip(lo,hi)))/2
    aspect=rect["width"]/rect["height"];tan=math.tan(math.radians(20))
    distance=radius/math.sin(math.atan(tan*min(aspect,1)))*1.1
    direction=norm([.45,.1,1]);right=norm(cross([0,1,0],direction));up=cross(direction,right)
    a,b=glb_bounds(target)
    relative=[(x+y)/2-c for x,y,c in zip(a,b,center)]
    depth=distance-dot(relative,direction)
    return (rect["x"]+rect["width"]*(1+dot(relative,right)/(depth*tan*aspect))/2,
            rect["y"]+rect["height"]*(1-dot(relative,up)/(depth*tan))/2)

def main():
    source=ROOT/"anatomy/generated"
    # Prefer retained original legacy files, even if this installation was expanded.
    if (ROOT/"anatomy/generated.previous/manifest.json").exists():
        previous=ROOT/"anatomy/generated.previous"
        if PART not in {p["id"] for p in json.loads((previous/"manifest.json").read_text())["parts"]}:source=previous
    baseline=json.loads((source/"manifest.json").read_text())
    assert PART not in {p["id"] for p in baseline["parts"]},"Test requires a baseline without the clavicular part"
    with tempfile.TemporaryDirectory(prefix="physiology-geometry-test-") as temp:
        tmp=Path(temp);assets=tmp/"generated";assets.mkdir();raw=tmp/"raw";db=tmp/"test.sqlite3"
        for fname in ("manifest.json","right_upper_limb.glb"):shutil.copy2(source/fname,assets/fname)
        shutil.copytree(source/"parts",assets/"parts")
        shutil.copytree(ROOT/"anatomy/raw",raw)
        if (raw/"geometry-subset.zip").exists() and not (raw/"geometry-cache.zip").exists():
            shutil.copy2(raw/"geometry-subset.zip",raw/"geometry-cache.zip")
        with TestClient(create_app(db,assets)) as c:
            for aid,label in ((PARENT,"right pectoralis major"),(PART,LABEL)):
                post(c,"/anatomy",{"id":aid,"name":label,"kind":"muscle","laterality":"right"})
                post(c,f"/anatomy/{aid}/notes",{"body":"Retained test note "+aid})
            movement=post(c,"/movements",{"name":"Fixture press","anatomy_ids":[PARENT,PART]})
            execution=post(c,"/executions",{"movement_id":movement["id"],"resistance":10,"unit":"lb","repetitions":8,"performed_at":"2026-12-28T12:00:00-06:00"})
            post(c,f"/movements/{movement['id']}/associations",{"anatomy_id":PART,"role":"Fixture role","sources":["Fixture source"],"author":"Fixture agent"})
            before=c.get("/api/movements/"+movement["id"]+"/associations").json()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        proc,url=start(db,assets,port)
        try:
            missing=cli(url,assets,raw,PARENT)
            assert missing.returncode==3 and json.loads(missing.stdout)["status"]=="unavailable",missing.stderr
            assert not (tmp/"generated.pending").exists()
            unregistered=cli(url,assets,raw,"FMA999999999")
            assert unregistered.returncode!=0 and not (tmp/"generated.pending").exists()
            result=cli(url,assets,raw,PART)
            assert result.returncode==0,result.stdout+result.stderr
            pending=tmp/"generated.pending"
            new=json.loads((pending/"manifest.json").read_text())
            assert len(new["parts"])==len(baseline["parts"])+1
            part=next(p for p in new["parts"] if p["id"]==PART)
            assert part["element_id"]=="FJ1447" and part["representation_id"]=="BP5582"
            for old in baseline["parts"]:
                assert next(p for p in new["parts"] if p["id"]==old["id"])==old
                assert (pending/old["asset"]).read_bytes()==(assets/old["asset"]).read_bytes()
            assert new["source_members"]["FJ1447"]["concept_id"]==PART
            verify(pending)
            assert "already_staged" in cli(url,assets,raw,PART).stdout
            with urlopen(url+"/api/manifest") as f:assert len(json.load(f)["parts"])==len(baseline["parts"])
        finally:stop(proc)
        activate(tmp)
        proc,url=start(db,assets,port)
        try:
            with sync_playwright() as p:
                b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--enable-unsafe-swiftshader","--use-angle=swiftshader"])
                page=b.new_page(viewport={"width":1440,"height":900})
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(url);expect(page.locator(".viewer-status")).to_have_count(0,timeout=20000)
                expect(page.locator(".structure")).to_have_count(len(new["parts"])+1)
                page.locator(f'button[title*="{PARENT}"]').click()
                expect(page.locator(".anatomy-inspection")).to_have_attribute("data-anatomy-id",PARENT)
                expect(page.get_by_role("button",name="Isolate",exact=True)).to_be_disabled()
                page.locator(f'button[title*="{PART}"]').click()
                expect(page.locator(".anatomy-inspection")).to_contain_text("Exact geometry available")
                expect(page.locator(".inspector")).to_contain_text("Retained test note "+PART)
                expect(page.locator(".inspector")).to_contain_text("10 lb × 8 reps")
                page.get_by_role("button",name="Isolate",exact=True).click()
                expect(page.get_by_text("Isolated structure")).to_be_visible()
                # Exact mesh visibility is also exercised by hide/show.
                page.get_by_role("button",name="Hide "+LABEL).click()
                expect(page.get_by_role("button",name="Show "+LABEL)).to_be_visible()
                page.get_by_role("button",name="Show all").click()
                canvas=page.locator("canvas");expect(canvas).to_be_visible()
                bounds=canvas.bounding_box();found=False
                for dx,dy in [(0,0),(-40,0),(40,0),(0,-70),(0,70),(-60,-70),(60,70),(-80,80),(80,-80)]:
                    page.mouse.click(bounds["x"]+bounds["width"]/2+dx,bounds["y"]+bounds["height"]/2+dy)
                    if page.locator(".anatomy-inspection").get_attribute("data-anatomy-id") in {p["id"] for p in baseline["parts"]}:
                        found=True;break
                assert found,"Combined GLB raycast did not select another identity"
                # Leave only the newly acquired mesh visible and select the geometry-free
                # parent. A click on the new mesh must return the exact subdivision ID.
                for old in baseline["parts"]:
                    page.get_by_role("button",name="Hide "+old["name"],exact=True).click()
                page.locator(f'button[title*="{PARENT}"]').click()
                page.get_by_role("button",name="Frame",exact=True).click()
                page.wait_for_timeout(350)
                x,y=projected_center(new["parts"],part,canvas.bounding_box())
                for dx,dy in [(0,0),(-8,0),(8,0),(0,-8),(0,8),(-15,0),(15,0),(-12,-12),(12,12)]:
                    page.mouse.click(x+dx,y+dy)
                    if page.locator(".anatomy-inspection").get_attribute("data-anatomy-id")==PART:break
                expect(page.locator(".anatomy-inspection")).to_have_attribute("data-anatomy-id",PART)
                assert not errors,errors
                b.close()
        finally:stop(proc)
        with TestClient(create_app(db,assets)) as c:
            for aid in (PARENT,PART):
                d=c.get("/api/anatomy/"+aid).json()
                assert bool(d["anatomy"]["has_geometry"])==(aid==PART)
                assert d["notes"][0]["body"]=="Retained test note "+aid
                assert d["executions"][0]["id"]==execution["id"]
            after=c.get("/api/movements/"+movement["id"]+"/associations").json()
            for association in before:
                if association["anatomy_id"]==PART:association["has_geometry"]=1
            assert after==before,(after,before)
        expanded=tmp/"expanded"
        assets.rename(expanded)
        (tmp/"generated.previous").rename(assets)
        with TestClient(create_app(db,assets)) as c:
            d=c.get("/api/anatomy/"+PART).json()
            assert not d["anatomy"]["has_geometry"] and d["executions"][0]["id"]==execution["id"]
        assets.rename(tmp/"restored-baseline")
        expanded.rename(assets)
        with TestClient(create_app(db,assets)) as c:
            assert c.get("/api/anatomy/"+PART).json()["anatomy"]["has_geometry"]
        with sqlite3.connect(db) as c:
            assert c.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert not c.execute("PRAGMA foreign_key_check").fetchall()
        print("PASS: exact refusal, CLI acquisition, 12-model viewer, history, rollback, integrity")
if __name__=="__main__":main()
