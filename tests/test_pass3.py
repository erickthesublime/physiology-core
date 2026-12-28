from pathlib import Path
import base64
import sqlite3
import tempfile
import unittest
from fastapi.testclient import TestClient
from backend.app import SCHEMA, create_app
from backend import pass2

ASSETS=Path(__file__).resolve().parents[1]/"anatomy/generated"
DATE="2026-12-28T10:00:00-06:00"
GIF=base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

class Pass3(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=Path(self.tmp.name)/"test.sqlite3"
        self.client=TestClient(create_app(self.db,ASSETS));self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None);self.tmp.cleanup()
    def post(self,path,p,code=200):
        r=self.client.post("/api"+path,json=p);self.assertEqual(r.status_code,code,r.text);return r.json()
    def get(self,path):
        r=self.client.get("/api"+path);self.assertEqual(r.status_code,200,r.text);return r.json()
    def movement(self,name="Curl"):return self.post("/movements",{"name":name},201)
    def test_identity_fork_reuse_and_sessions(self):
        m=self.movement();n=self.movement("Row")
        s={"movement_id":m["id"],"resistance":20,"unit":"lb","repetitions":8}
        p=self.post("/prescriptions",{"name":"Pull","sets":[s]})
        same=self.post("/prescriptions",{"name":"Different label","sets":[dict(s,resistance=20.0,id="temporary")],"source_id":p["id"]})
        self.assertEqual(same["id"],p["id"]);self.assertEqual(same["derivations"],[])
        fork=self.post("/prescriptions",{"name":"Pull B","sets":[dict(s,repetitions=9)],"source_id":p["id"]})
        self.assertNotEqual(fork["id"],p["id"])
        back=self.post("/prescriptions",{"name":"Pull again","sets":[s],"source_id":fork["id"]})
        self.assertEqual(back["id"],p["id"]);self.assertEqual(len(back["derivations"]),2);self.assertEqual(back["derivations"][-1]["reused"],1)
        reverse=self.post("/prescriptions",{"name":"Order","sets":[dict(s,movement_id=n["id"]),s],"source_id":p["id"]})
        ordered=self.post("/prescriptions",{"name":"Order","sets":[s,dict(s,movement_id=n["id"])],"source_id":reverse["id"]})
        self.assertNotEqual(ordered["id"],reverse["id"])
        w1=self.post("/prescriptions/"+p["id"]+"/schedule",{"scheduled_at":DATE},201)
        w2=self.post("/workouts",{"name":"Repeat","scheduled_at":DATE,"sets":[s]},201)
        self.assertEqual(w1["prescription_id"],w2["prescription_id"]);self.assertNotEqual(w1["id"],w2["id"]);self.assertNotEqual(w1["sets"][0]["id"],w2["sets"][0]["id"])
        self.post("/workouts/"+w1["id"]+"/state",{"action":"start"})
        self.post("/executions",{"movement_id":m["id"],"workout_id":w1["id"],"planned_set_id":w1["sets"][0]["id"],"resistance":15,"unit":"lb","repetitions":5,"performed_at":DATE},201)
        self.assertEqual(self.get("/workouts/"+w2["id"])["executions"],[])
        self.assertEqual(self.get("/prescriptions/"+p["id"])["sets"][0]["resistance"],20)
        edit=self.client.put("/api/workouts/"+w2["id"],json={"name":"Repeat","scheduled_at":DATE,"sets":[dict(s,id=w2["sets"][0]["id"],repetitions=9)],"revision":0})
        self.assertEqual(edit.status_code,200,edit.text);self.assertEqual(edit.json()["prescription_id"],fork["id"])
        self.assertEqual(len(self.get("/prescriptions")),4)
    def test_program_order_schedule_and_retirement(self):
        m=self.movement();s={"movement_id":m["id"],"resistance":0,"unit":"kg","repetitions":10}
        p=self.post("/prescriptions",{"name":"A","sets":[s]})
        g=self.post("/programs",{"name":"Cycle","days":[{"label":"Push","prescription_id":p["id"]},{"label":"Rest"},{"label":"Repeat","prescription_id":p["id"]}]},201)
        a,b,c=g["days"]
        w=self.post("/prescriptions/"+p["id"]+"/schedule",{"scheduled_at":DATE,"program_day_id":a["id"]},201)
        self.assertEqual(w["program_id"],g["id"])
        self.post("/prescriptions/"+p["id"]+"/schedule",{"scheduled_at":DATE,"program_day_id":b["id"]},409)
        update={"name":"Cycle","revision":0,"days":[c,b]}
        r=self.client.put("/api/programs/"+g["id"],json=update);self.assertEqual(r.status_code,200,r.text);self.assertEqual([d["id"] for d in r.json()["days"]],[c["id"],b["id"]])
        self.assertEqual(self.client.put("/api/programs/"+g["id"],json=update).status_code,409)
        self.assertEqual(self.get("/workouts/"+w["id"])["program_day_id"],a["id"])
        self.post("/prescriptions/"+p["id"]+"/schedule",{"scheduled_at":DATE,"program_day_id":a["id"]},409)
        ctx=self.get("/delegations/program/"+g["id"]);self.assertEqual(len(ctx["movements"]),1)
    def test_research_media_and_review(self):
        m=self.movement();n=self.movement("Another")
        r=self.post("/resources",{"title":"Fixture","kind":"video","url":"https://example.org/demo"})
        self.assertEqual(self.post("/resources",{"title":"Duplicate","kind":"video","url":r["url"]})["id"],r["id"])
        self.post("/resources",{"title":"Bad","kind":"web","url":"javascript:alert(1)"},422)
        for move in (m,n):self.post("/movements/"+move["id"]+"/resources",{"resource_id":r["id"]})
        self.assertEqual(len(self.get("/resources/"+r["id"])["movements"]),2)
        endpoint="/movements/"+m["id"]
        self.post(endpoint+"/demonstrations",{"resource_id":r["id"],"title":"Clip","kind":"link","url":r["url"],"start_seconds":5,"end_seconds":10},201)
        self.post(endpoint+"/demonstrations",{"resource_id":r["id"],"title":"Invalid clip","kind":"link","url":r["url"],"start_seconds":10,"end_seconds":5},422)
        res=self.post(endpoint+"/demonstrations",{"resource_id":r["id"],"title":"Local clip","kind":"gif","media_type":"image/gif","media_base64":base64.b64encode(GIF).decode(),"media_name":"../../unsafe.gif"},201)
        d=res["demonstrations"][-1];self.assertEqual(d["media_name"],"unsafe.gif")
        self.assertEqual(self.client.get("/api/media/"+d["id"]).content,GIF)
        r2=self.client.put("/api"+endpoint+"/preferred-demonstration",json={"demonstration_id":d["id"]});self.assertEqual(r2.status_code,200,r2.text)
        self.assertEqual(r2.json()["demonstrations"][0]["id"],d["id"])
        self.assertEqual(self.client.put("/api/movements/"+n["id"]+"/preferred-demonstration",json={"demonstration_id":d["id"]}).status_code,422)
        self.post(endpoint+"/technique",{"body":"Fixture cue","resource_id":r["id"],"author":"Tester"},201)
        aid=self.get("/anatomy")[0]["id"]
        proposal=self.post(endpoint+"/associations",{"anatomy_id":aid,"role":"Fixture role","resource_ids":[r["id"]],"author":"Agent"},201)
        self.post("/associations/proposals/"+proposal["revision_id"]+"/review",{"decision":"accept"})
        hist=self.get(endpoint+"/associations")[0]["history"]
        self.assertEqual([x["resource_ids"] for x in hist],[[r["id"]],[r["id"]]])
        for scope,ident in [("movement",m["id"]),("resource",r["id"]),("anatomy",aid)]:
            ctx=self.get("/delegations/"+scope+"/"+ident);self.assertTrue(ctx["movements"]);self.assertNotIn("executions",ctx["movements"][0])
        with TestClient(create_app(self.db,ASSETS)) as c:
            self.assertEqual(c.get("/api/media/"+d["id"]).content,GIF)
            self.assertEqual(c.get("/api"+endpoint+"/research").json()["demonstrations"][0]["preferred"],1)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_v2_migration(self):
        db=Path(self.tmp.name)/"v2.sqlite3"
        with sqlite3.connect(db) as c:
            c.row_factory=sqlite3.Row;c.executescript(SCHEMA);pass2.migrate(c,0)
            c.execute("INSERT INTO movements VALUES ('m','Legacy','',?)",(DATE,))
            c.execute("INSERT INTO workouts(id,name,scheduled_at,status,created_at) VALUES ('w','Old',?,'completed',?)",(DATE,DATE))
            c.execute("INSERT INTO planned_sets(id,workout_id,movement_id,movement_name,position,resistance,unit,repetitions) VALUES ('s','w','m','Legacy',0,20,'lb',8)")
            c.execute("INSERT INTO executions(id,movement_id,movement_name,performed_at,resistance,unit,repetitions,notes,workout_id,planned_set_id) VALUES ('e','m','Legacy',?,15,'lb',5,'old','w','s')",(DATE,))
        with TestClient(create_app(db,ASSETS)) as c:
            w=c.get("/api/workouts/w").json()
            self.assertEqual(w["sets"][0]["id"],"s");self.assertEqual(w["executions"][0]["id"],"e");self.assertEqual(w["status"],"completed")
            pid=w["prescription_id"];self.assertEqual(c.get("/api/prescriptions/"+pid).json()["sets"][0]["resistance"],20)
        backup=list(db.parent.glob("v2.sqlite3.pre-pass3-*.bak"));self.assertEqual(len(backup),1)
        with sqlite3.connect(backup[0]) as c:self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],2)
        with TestClient(create_app(db,ASSETS)) as c:self.assertEqual(c.get("/api/workouts/w").json()["prescription_id"],pid)
        self.assertEqual(len(list(db.parent.glob("v2.sqlite3.pre-pass3-*.bak"))),1)
        with sqlite3.connect(db) as c:self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
