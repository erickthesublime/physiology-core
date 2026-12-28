from pathlib import Path
import sqlite3,tempfile,unittest
from fastapi.testclient import TestClient
from backend.app import SCHEMA, create_app
ASSETS=Path(__file__).resolve().parents[1]/"anatomy/generated"
DATE="2026-12-28T10:00:00-06:00"
class Pass2(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.db=Path(self.tmp.name)/"test.sqlite3"
        self.c=TestClient(create_app(self.db,ASSETS));self.c.__enter__()
    def tearDown(self):
        self.c.__exit__(None,None,None);self.tmp.cleanup()
    def post(self,path,p,code=201):
        r=self.c.post("/api"+path,json=p);self.assertEqual(r.status_code,code,r.text);return r.json()
    def movement(self,name="Curl"):return self.post("/movements",{"name":name})
    def execution(self,m,**kwargs):
        p={"movement_id":m["id"],"resistance":25,"unit":"lb","repetitions":8,"performed_at":DATE};p.update(kwargs)
        return self.post("/executions",p)
    def proposal(self,m,a,**kw):
        p={"anatomy_id":a,"role":"Elbow flexion","sources":["Test citation, fixture only"],"author":"Test agent"};p.update(kw)
        return self.post("/movements/"+m["id"]+"/associations",p)
    def review(self,p,decision="accept",code=200):
        return self.post("/associations/proposals/"+p["revision_id"]+"/review",{"decision":decision,"reviewer":"Tester"},code)
    def test_agent_knowledge_and_unmapped_execution(self):
        m=self.movement();e=self.execution(m)
        a=self.post("/anatomy",{"name":"Test structure","kind":"muscle","laterality":"right"})
        self.assertEqual(a["has_geometry"],0)
        p=self.proposal(m,a["id"])
        self.assertEqual(self.c.get("/api/anatomy/"+a["id"]).json()["executions"],[])
        self.review(p)
        d=self.c.get("/api/anatomy/"+a["id"]).json()
        self.assertEqual(d["executions"][0]["id"],e["id"]);self.assertEqual(d["executions"][0]["anatomy_ids"],[]);self.assertEqual(d["executions"][0]["association_basis"],"current")
        future=self.execution(m);self.assertEqual(future["anatomy_ids"],[a["id"]])
        h=self.c.get("/api/movements/"+m["id"]+"/associations").json()[0]["history"]
        self.assertEqual([x["status"] for x in h],["proposed","accepted"]);self.assertEqual(h[0]["author_kind"],"agent")
        self.assertEqual(h[1]["proposal_id"],h[0]["id"])
        self.review(p,code=409)
        stale=self.proposal(m,a["id"]);fresh=self.proposal(m,a["id"])
        self.review(fresh);self.review(stale,code=409);self.review(stale,"reject")
    def test_workout_lifecycle(self):
        m=self.movement();n=self.movement("Second")
        p=lambda move:{"movement_id":move["id"],"resistance":20,"unit":"lb","repetitions":10}
        w=self.post("/workouts",{"name":"Session","scheduled_at":DATE,"sets":[p(m),p(n)]})
        a,b=w["sets"];wid=w["id"]
        update={"name":"Session","scheduled_at":DATE,"revision":0,"sets":[dict(p(n),id=b["id"]),dict(p(m),id=a["id"])]}
        r=self.c.put("/api/workouts/"+wid,json=update);self.assertEqual(r.status_code,200,r.text);self.assertEqual([s["id"] for s in r.json()["sets"]],[b["id"],a["id"]])
        self.assertEqual(self.c.put("/api/workouts/"+wid,json=update).status_code,409)
        self.post("/workouts/"+wid+"/state",{"action":"start"},200)
        self.assertEqual(self.c.put("/api/workouts/"+wid,json=update).status_code,409)
        e=self.execution(n,workout_id=wid,planned_set_id=b["id"],resistance=25)
        self.assertEqual(e["planned_set_id"],b["id"])
        self.assertEqual(self.c.post("/api/executions",json={"movement_id":n["id"],"workout_id":wid,"planned_set_id":b["id"],"resistance":1,"unit":"lb","repetitions":1,"performed_at":DATE}).status_code,409)
        self.post("/workouts/"+wid+"/state",{"action":"finish"},409)
        self.post("/workouts/"+wid+"/sets/"+a["id"]+"/skip",{"note":"test"},200)
        extra=self.execution(m,workout_id=wid)
        done=self.post("/workouts/"+wid+"/state",{"action":"finish"},200)
        self.assertEqual(done["status"],"completed");self.assertEqual(done["sets"][0]["resistance"],20);self.assertEqual([x["id"] for x in done["executions"]],[e["id"],extra["id"]])
        with TestClient(create_app(self.db,ASSETS)) as d:self.assertEqual(d.get("/api/workouts/"+wid).json()["status"],"completed")
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_starter_idempotent(self):
        first=self.post("/movements/starter",{},200);self.assertGreater(len(first["added"]),0)
        self.assertEqual(self.post("/movements/starter",{},200)["added"],[])
    def test_migrate_v1(self):
        db=Path(self.tmp.name)/"legacy.sqlite3"
        with sqlite3.connect(db) as c:
            c.executescript(SCHEMA)
            c.execute("INSERT INTO anatomy VALUES ('FMA37684','Legacy','muscle','right','FJ1512','BP5558',NULL)")
            c.execute("INSERT INTO notes VALUES ('n','FMA37684','old note',?)",(DATE,))
            c.execute("INSERT INTO movements VALUES ('m','Legacy movement','',?)",(DATE,))
            c.execute("INSERT INTO movement_anatomy VALUES ('m','FMA37684')")
            c.execute("INSERT INTO executions VALUES ('e','m','Legacy movement',?,10,'lb',8,'')",(DATE,))
            c.execute("INSERT INTO execution_anatomy VALUES ('e','FMA37684')")
            c.execute("PRAGMA user_version=1")
        with TestClient(create_app(db,ASSETS)) as c:
            d=c.get("/api/anatomy/FMA37684").json();self.assertEqual(d["notes"][0]["id"],"n");self.assertEqual(d["executions"][0]["id"],"e")
            h=c.get("/api/movements/m/associations").json()[0];self.assertEqual(h["active"]["author_kind"],"migration")
        backups=list(db.parent.glob("legacy.sqlite3.pre-pass2-*.bak"));self.assertEqual(len(backups),1)
        with sqlite3.connect(backups[0]) as c:self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],1)
        with sqlite3.connect(db) as c:self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],2);self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
        with TestClient(create_app(db,ASSETS)) as c:self.assertEqual(len(c.get("/api/movements/m/associations").json()[0]["history"]),1)
if __name__=="__main__":unittest.main()
