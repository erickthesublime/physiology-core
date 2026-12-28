import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from fastapi.testclient import TestClient
from backend.app import create_app

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/"anatomy/generated"

class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=Path(self.temp.name)/"test.sqlite3"
        self.client=TestClient(create_app(self.db,ASSETS))
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def movement(self,ids=("FMA37684","FMA37668")):
        r=self.client.post("/api/movements",json={"name":"Right curl","description":"Test", "anatomy_ids":list(ids)})
        self.assertEqual(r.status_code,201,r.text)
        return r.json()
    def execution(self,mid,**overrides):
        payload={"movement_id":mid,"resistance":25,"unit":"lb","repetitions":8,"performed_at":"2026-12-28T12:00:00-06:00","notes":"test"}
        payload.update(overrides)
        return self.client.post("/api/executions",json=payload)
    def test_real_assets_and_ids(self):
        manifest=self.client.get("/api/manifest").json()
        a=self.client.get("/api/anatomy").json()
        self.assertEqual({r["id"] for r in a},{p["id"] for p in manifest["parts"]})
        self.assertGreaterEqual(len(a),11)
        r=self.client.get("/models/right_upper_limb.glb")
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.content[:4],b"glTF")
        self.assertEqual(self.client.get("/api/anatomy/missing").status_code,404)
    def test_persistence_and_many_to_many(self):
        a,b="FMA37684","FMA37668"
        note=self.client.post(f"/api/anatomy/{a}/notes",json={"body":"Test note"}).json()
        m=self.movement();e=self.execution(m["id"])
        self.assertEqual(e.status_code,201,e.text)
        eid=e.json()["id"]
        for aid in (a,b):
            d=self.client.get(f"/api/anatomy/{aid}").json()
            self.assertEqual([x["id"] for x in d["executions"]],[eid])
            self.assertEqual([x["id"] for x in d["movements"]],[m["id"]])
        with TestClient(create_app(self.db,ASSETS)) as restarted:
            self.assertEqual(restarted.get(f"/api/anatomy/{a}").json()["notes"][0]["id"],note["id"])
            self.assertEqual(restarted.get(f"/api/anatomy/{b}").json()["executions"][0]["id"],eid)
            self.assertEqual(len(restarted.get("/api/executions").json()),1)
            self.assertEqual(len(restarted.get("/api/anatomy").json()),len(self.client.get("/api/manifest").json()["parts"]))
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
            self.assertEqual(c.execute("SELECT count(*) FROM executions").fetchone()[0],1)
    def test_movement_revision_does_not_rewrite_history(self):
        m=self.movement();e=self.execution(m["id"]).json()
        r=self.client.put("/api/movements/"+m["id"],json={"name":"Revised","anatomy_ids":["FMA37699"]})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.get("/api/anatomy/FMA37684").json()["movements"],[])
        self.assertEqual(self.client.get("/api/anatomy/FMA37684").json()["executions"][0]["id"],e["id"])
        later=self.client.get("/api/anatomy/FMA37699").json()["executions"][0]
        self.assertEqual(later["id"],e["id"])
        self.assertEqual(later["association_basis"],"current")
        self.assertNotIn("FMA37699",later["anatomy_ids"])
        future=self.execution(m["id"]).json()
        self.assertEqual(future["anatomy_ids"],["FMA37699"])
        self.assertEqual(future["movement_name"],"Revised")
    def test_validation_and_rollback(self):
        invalid=self.client.post("/api/movements",json={"name":"x","anatomy_ids":["FMA37684","unknown"]})
        self.assertEqual(invalid.status_code,404)
        self.assertEqual(self.client.get("/api/movements").json(),[])
        self.assertEqual(self.client.post("/api/movements",json={"name":"x","anatomy_ids":["FMA37684","FMA37684"]}).status_code,422)
        self.assertEqual(self.client.post("/api/anatomy/FMA37684/notes",json={"body":"  "}).status_code,422)
        m=self.movement()
        for payload in ({"resistance":-1},{"repetitions":0},{"repetitions":2.5},{"unit":"stone"},{"performed_at":"2026-12-28T12:00:00"}):
            self.assertEqual(self.execution(m["id"],**payload).status_code,422)
        self.assertEqual(self.execution("unknown").status_code,404)
        self.assertEqual(self.client.get("/api/executions").json(),[])
        self.assertEqual(self.client.put("/api/movements/"+m["id"],json={"name":"bad","anatomy_ids":["unknown"]}).status_code,404)
        self.assertEqual(self.client.get("/api/movements").json()[0]["name"],"Right curl")
    def test_cross_origin_write_refused(self):
        r=self.client.post("/api/anatomy/FMA37684/notes",json={"body":"forbidden"},headers={"Origin":"https://example.org"})
        self.assertEqual(r.status_code,403)
        self.assertEqual(self.client.get("/api/anatomy/FMA37684").json()["notes"],[])

if __name__=="__main__":unittest.main()
