"""Prescription fidelity and migration regression tests."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from fastapi.testclient import TestClient
from backend.app import SCHEMA, create_app
from backend import pass2,pass3

ASSETS=Path(__file__).resolve().parents[1]/"anatomy/generated"
DATE="2026-12-28T12:00:00Z"

class FidelityTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=Path(self.temp.name)/"test.sqlite3"
        self.c=TestClient(create_app(self.db,ASSETS));self.c.__enter__()
        self.a=self.post("/movements",{"name":"A","anatomy_ids":["FMA37684"]})["id"]
        self.b=self.post("/movements",{"name":"B"})["id"]
    def tearDown(self):self.c.__exit__(None,None,None);self.temp.cleanup()
    def post(self,path,body,status=None):
        r=self.c.post("/api"+path,json=body)
        self.assertEqual(r.status_code,status,r.text) if status else self.assertIn(r.status_code,(200,201),r.text)
        return r.json()
    def sets(self):
        return [{"movement_id":self.a,"resistance":None,"unit":"lb","repetitions":8,"repetitions_max":10,"superset_group":"A"},
                {"movement_id":self.b,"resistance":0,"unit":"lb","repetitions":12,"superset_group":"A"},
                {"movement_id":self.a,"resistance":20,"unit":"kg","repetitions":5}]
    def prescription(self,sets=None,source=None):
        return self.post("/prescriptions",{"name":"Fidelity","sets":self.sets() if sets is None else sets,"source_id":source})
    def test_equivalence_and_execution(self):
        p=self.prescription();pid=p["id"]
        self.assertEqual([s["superset_group"] for s in p["sets"]],["1","1",None])
        self.assertIsNone(p["sets"][0]["resistance"]);self.assertEqual(p["sets"][1]["resistance"],0)
        renamed=self.sets()
        for s in renamed[:2]:s["superset_group"]="round x"
        renamed[1]["repetitions_max"]=12
        self.assertEqual(self.prescription(renamed,pid)["id"],pid)
        variants=[]
        for field,value in (("resistance",0),("repetitions_max",11)):
            ss=self.sets();ss[0][field]=value;variants.append(ss)
        ss=self.sets()
        for s in ss[:2]:s["superset_group"]=None
        variants.append(ss);ss=self.sets();ss[0],ss[1]=ss[1],ss[0];variants.append(ss)
        for ss in variants:self.assertNotEqual(self.prescription(ss,pid)["id"],pid)
        # Program scheduling copies all fidelity fields without copying session set IDs.
        program=self.post("/programs",{"name":"Cycle","days":[{"label":"Day 1","prescription_id":pid}]})
        schedule={"scheduled_at":DATE,"program_day_id":program["days"][0]["id"]}
        w=self.post(f"/prescriptions/{pid}/schedule",schedule);w2=self.post(f"/prescriptions/{pid}/schedule",schedule)
        self.assertNotEqual(w["sets"][0]["id"],w2["sets"][0]["id"])
        for x,y in zip(p["sets"],w["sets"]):
            for k in ("movement_id","resistance","unit","repetitions","repetitions_max","superset_group","position"):
                self.assertEqual(x[k],y[k],k)
        self.post(f"/workouts/{w['id']}/state",{"action":"start"})
        for s,weight,reps in ((w["sets"][0],35,9),(w["sets"][1],0,12)):
            e=self.post("/executions",{"workout_id":w["id"],"planned_set_id":s["id"],"movement_id":s["movement_id"],
                       "resistance":weight,"unit":"lb","repetitions":reps,"performed_at":DATE})
            self.assertEqual(e["resistance"],weight);self.assertEqual(e["repetitions"],reps)
        self.post(f"/workouts/{w['id']}/sets/{w['sets'][2]['id']}/skip",{"note":"fixture"})
        self.post(f"/workouts/{w['id']}/state",{"action":"finish"})
        unknown=self.post("/executions",{"movement_id":self.a,"resistance":None,"unit":"lb","repetitions":8,"performed_at":DATE})
        self.assertIsNone(unknown["resistance"])
        with TestClient(create_app(self.db,ASSETS)) as c:
            saved=c.get("/api/prescriptions/"+pid).json()
            self.assertEqual(saved["sets"],p["sets"]);self.assertEqual(len(saved["derivations"]),4)
            w3=c.get("/api/workouts/"+w["id"]).json()
            self.assertEqual(w3["status"],"completed");self.assertEqual(w3["sets"][0]["id"],w["sets"][0]["id"])
            self.assertEqual(w3["executions"][0]["anatomy_ids"],["FMA37684"])
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
    def test_invalid_and_edit_workout(self):
        for ss in (self.sets()[:1], [self.sets()[0],self.sets()[2],self.sets()[1]],
                   [{**self.sets()[2],"repetitions_max":4}],
                   [{**self.sets()[2],"repetitions_max":5.5}]):
            self.post("/prescriptions",{"name":"invalid","sets":ss},422)
        w=self.post("/workouts",{"name":"Direct","scheduled_at":DATE,"sets":self.sets()})
        payload={"name":"Direct","scheduled_at":DATE,"revision":w["revision"],"sets":w["sets"]}
        r=self.c.put("/api/workouts/"+w["id"],json=payload);self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["prescription_id"],w["prescription_id"])
        self.assertEqual([s["id"] for s in r.json()["sets"]],[s["id"] for s in w["sets"]])
        payload["revision"]=r.json()["revision"];payload["sets"][0]["repetitions_max"]=12
        r=self.c.put("/api/workouts/"+w["id"],json=payload);self.assertEqual(r.status_code,200,r.text)
        self.assertNotEqual(r.json()["prescription_id"],w["prescription_id"])

class MigrationV3(unittest.TestCase):
    def test_real_v3_backup_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"legacy.sqlite3"
            with sqlite3.connect(db) as c:
                c.row_factory=sqlite3.Row;c.executescript(SCHEMA)
                pass2.migrate(c,1);pass3.migrate(c,2)
                c.execute("INSERT INTO anatomy VALUES ('FMA37684','Legacy','muscle','right','FJ1512','BP5558',NULL,1)")
                c.execute("INSERT INTO movements VALUES ('m','Legacy movement','',?)",(DATE,))
                c.execute("INSERT INTO movement_anatomy VALUES ('m','FMA37684')")
                c.execute("INSERT INTO notes VALUES ('n','FMA37684','legacy note',?)",(DATE,))
                c.execute("INSERT INTO workouts(id,name,scheduled_at,status,created_at) VALUES ('w','Old',?,'completed',?)",(DATE,DATE))
                c.execute("INSERT INTO planned_sets(id,workout_id,movement_id,movement_name,position,resistance,unit,repetitions) VALUES ('s','w','m','Legacy movement',0,0,'lb',8)")
                pid=pass3.assign(c,"w")
                c.execute("INSERT INTO executions(id,movement_id,movement_name,performed_at,resistance,unit,repetitions,notes,workout_id,planned_set_id) VALUES ('e','m','Legacy movement',?,0,'lb',8,'','w','s')",(DATE,))
                c.execute("INSERT INTO execution_anatomy VALUES ('e','FMA37684')")
            with TestClient(create_app(db,ASSETS)) as c:
                p=c.get("/api/prescriptions/"+pid).json()
                self.assertEqual(p["sets"][0]["resistance"],0)
                self.assertIsNone(p["sets"][0]["repetitions_max"]);self.assertIsNone(p["sets"][0]["superset_group"])
                self.assertEqual(c.post("/api/prescriptions",json={"name":"same","sets":p["sets"]}).json()["id"],pid)
                w=c.get("/api/workouts/w").json();self.assertEqual(w["sets"][0]["id"],"s")
                self.assertEqual(w["executions"][0]["id"],"e");self.assertEqual(w["executions"][0]["resistance"],0)
                self.assertEqual(w["executions"][0]["anatomy_ids"],["FMA37684"])
                self.assertEqual(c.get("/api/anatomy/FMA37684").json()["notes"][0]["id"],"n")
            backup=list(db.parent.glob("legacy.sqlite3.pre-pass4-*.bak"));self.assertEqual(len(backup),1)
            with sqlite3.connect(backup[0]) as c:
                self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],3)
                self.assertEqual(c.execute("SELECT resistance FROM executions").fetchone()[0],0)
            with sqlite3.connect(db) as c:
                self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0],4)
                self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
                self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0],"ok")
