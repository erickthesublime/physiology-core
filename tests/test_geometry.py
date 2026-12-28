"""Offline resolution and API identity-hydration regression tests."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from anatomy.geometry import resolve, stage
from backend.app import create_app

ASSETS = Path(__file__).resolve().parents[1] / "anatomy/generated"


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.record = {"id": "FMA13373", "name": "right pectoralis major",
                       "kind": "muscle", "laterality": "right"}
        self.cat = [{"concept id": "FMA34690", "en": "clavicular part of right pectoralis major",
                     "representation id": "BP5582"}]
        self.mapping = [{"concept id": "FMA34690", "name": self.cat[0]["en"],
                         "element file id": "FJ1447"}]

    def test_missing_exact_identity_does_not_substitute(self):
        result = resolve(self.record, self.cat, self.mapping)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["name_match_candidates"][0]["id"], "FMA34690")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            active = root / "generated"
            active.mkdir()
            m = active / "manifest.json"
            m.write_text("unchanged")
            with patch("anatomy.geometry.metadata", return_value=(self.cat, self.mapping)):
                self.assertEqual(stage(self.record, root)["status"], "unavailable")
            self.assertEqual(m.read_text(), "unchanged")
            self.assertFalse((root / "generated.pending").exists())

    def test_exact_and_ambiguous_resolution(self):
        record = dict(self.record, id="FMA34690", name=self.cat[0]["en"])
        result = resolve(record, self.cat, self.mapping)
        self.assertEqual(result["status"], "exact")
        self.assertEqual(result["element_id"], "FJ1447")
        self.assertEqual(resolve(record, self.cat, self.mapping*2)["status"], "ambiguous")
        with self.assertRaises(ValueError):
            resolve(dict(record, laterality="left"), self.cat, self.mapping)
        with self.assertRaises(ValueError):
            resolve(dict(record, name="wrong identity"), self.cat, self.mapping)

    def test_hydration_preserves_research_and_history(self):
        # This fixture tests DB hydration only, not mesh validation. The actual
        # model's verified mesh is omitted from the initial manifest intentionally.
        full = json.loads((ASSETS / "manifest.json").read_text())
        part = next(p for p in full["parts"] if p["id"] == "FMA37684")
        aid = part["id"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            initial = root / "initial"
            initial.mkdir()
            shutil.copy2(ASSETS / "right_upper_limb.glb", initial / "right_upper_limb.glb")
            (initial / "manifest.json").write_text(json.dumps(dict(full, parts=[
                p for p in full["parts"] if p["id"] != aid])))
            db = root / "test.sqlite3"
            with TestClient(create_app(db, initial)) as c:
                def post(path, body):
                    r = c.post("/api" + path, json=body)
                    self.assertIn(r.status_code, (200, 201), r.text)
                    return r.json()
                a = post("/anatomy", {"id": aid, "name": "Authored muscle label",
                                      "kind": part["kind"], "laterality": part["laterality"]})
                self.assertEqual(a["has_geometry"], 0)
                note = post("/anatomy/"+aid+"/notes", {"body": "Preserve this note"})
                m = post("/movements", {"name": "Test movement"})
                mid = m["id"]
                r = post("/resources", {"title": "Test fixture resource", "kind": "other", "citation": "Test fixture only"})
                proposal = post("/movements/"+mid+"/associations", {
                    "anatomy_id": aid, "role": "test", "sources": ["Fixture citation"],
                    "resource_ids": [r["id"]], "author": "Test agent"})
                post("/associations/proposals/"+proposal["revision_id"]+"/review",
                     {"decision": "accept", "reviewer": "Test reviewer"})
                post("/movements/"+mid+"/resources", {"resource_id": r["id"]})
                post("/movements/"+mid+"/technique", {"body": "Fixture technique", "author": "Tester",
                                                       "resource_id": r["id"]})
                post("/executions", {"movement_id": mid, "resistance": 20, "unit": "lb",
                                      "repetitions": 8, "performed_at": "2026-12-28T12:00:00Z"})
                history = c.get("/api/movements/"+mid+"/associations").json()[0]["history"]
                research = c.get("/api/movements/"+mid+"/research").json()
                executions = c.get("/api/executions").json()
            with TestClient(create_app(db, ASSETS)) as c:
                a = c.get("/api/anatomy/"+aid).json()
                self.assertEqual(a["anatomy"]["has_geometry"], 1)
                self.assertEqual(a["anatomy"]["name"], "Authored muscle label")
                self.assertEqual(a["anatomy"]["element_id"], part["element_id"])
                self.assertEqual(a["notes"][0]["id"], note["id"])
                self.assertEqual(c.get("/api/movements/"+mid+"/associations").json()[0]["history"], history)
                self.assertEqual(c.get("/api/movements/"+mid+"/research").json(), research)
                self.assertEqual(c.get("/api/executions").json(), executions)
                self.assertEqual(c.get("/models/"+part["asset"]).content[:4], b"glTF")
