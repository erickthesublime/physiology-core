"""Pass 2 domain operations. Association proposals never change the effective mapping."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
import json
import re
import sqlite3
import uuid
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from .pass4 import canonical_sets

def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return str(uuid.uuid4())
def rows(c,s,p=()): return [dict(r) for r in c.execute(s,p)]
def one(c,s,p=()):
    r=c.execute(s,p).fetchone()
    return dict(r) if r else None
def need(c,table,id):
    r=one(c,f"SELECT * FROM {table} WHERE id=?",(id,))
    if not r: raise HTTPException(404,f"Unknown {table}: {id}")
    return r

V2_SCHEMA = """
ALTER TABLE anatomy ADD COLUMN has_geometry INTEGER NOT NULL DEFAULT 0 CHECK(has_geometry IN (0,1));
CREATE TABLE associations (
 id TEXT PRIMARY KEY, movement_id TEXT NOT NULL REFERENCES movements(id),
 anatomy_id TEXT NOT NULL REFERENCES anatomy(id), active_revision_id TEXT REFERENCES association_revisions(id),
 UNIQUE(movement_id, anatomy_id)
);
CREATE TABLE association_revisions (
 id TEXT PRIMARY KEY, association_id TEXT NOT NULL REFERENCES associations(id),
 base_revision_id TEXT REFERENCES association_revisions(id), proposal_id TEXT REFERENCES association_revisions(id),
 action TEXT NOT NULL CHECK(action IN ('associate','remove')), status TEXT NOT NULL CHECK(status IN ('proposed','accepted','rejected')),
 role TEXT NOT NULL, phase TEXT NOT NULL, explanation TEXT NOT NULL, sources TEXT NOT NULL,
 author TEXT NOT NULL, author_kind TEXT NOT NULL CHECK(author_kind IN ('human','agent','migration')),
 verification TEXT NOT NULL CHECK(verification IN ('unverified','reviewed')), created_at TEXT NOT NULL,
 review_note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_association_revisions ON association_revisions(association_id);
CREATE TABLE workouts (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, scheduled_at TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('planned','active','completed')),
 created_at TEXT NOT NULL, started_at TEXT, completed_at TEXT, revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE planned_sets (
 id TEXT PRIMARY KEY, workout_id TEXT NOT NULL REFERENCES workouts(id),
 movement_id TEXT NOT NULL REFERENCES movements(id), movement_name TEXT NOT NULL,
 position INTEGER NOT NULL, resistance REAL NOT NULL CHECK(resistance>=0),
 unit TEXT NOT NULL CHECK(unit IN ('lb','kg')), repetitions INTEGER NOT NULL CHECK(repetitions>0),
 skipped_at TEXT, skip_note TEXT, UNIQUE(workout_id, position)
);
ALTER TABLE executions ADD COLUMN workout_id TEXT REFERENCES workouts(id);
ALTER TABLE executions ADD COLUMN planned_set_id TEXT REFERENCES planned_sets(id);
CREATE UNIQUE INDEX ix_execution_planned_set ON executions(planned_set_id) WHERE planned_set_id IS NOT NULL;
CREATE INDEX ix_execution_workout ON executions(workout_id);
CREATE INDEX ix_execution_movement ON executions(movement_id);
"""

def migrate(c,version):
    if version==2:return
    for stmt in V2_SCHEMA.split(";"):
        if stmt.strip(): c.execute(stmt)
    for link in rows(c,"SELECT * FROM movement_anatomy"):
        manual_change(c,link["movement_id"],link["anatomy_id"],True,"migration","Pass 1 migration")
    c.execute("PRAGMA user_version=2")

def association(c,mid,aid):
    need(c,"movements",mid);need(c,"anatomy",aid)
    a=one(c,"SELECT * FROM associations WHERE movement_id=? AND anatomy_id=?",(mid,aid))
    if a:return a
    ident=uid()
    c.execute("INSERT INTO associations(id,movement_id,anatomy_id) VALUES (?,?,?)",(ident,mid,aid))
    return need(c,"associations",ident)

def revision(c,a,*,action,status,role="",phase="",explanation="",sources=(),author,author_kind,verification="unverified",proposal_id=None,review_note=""):
    rid=uid()
    c.execute("""INSERT INTO association_revisions(id,association_id,base_revision_id,proposal_id,action,status,role,phase,explanation,sources,author,author_kind,verification,created_at,review_note)
      VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (rid,a["id"],a["active_revision_id"],proposal_id,action,status,role,phase,explanation,json.dumps(list(sources)),author,author_kind,verification,now(),review_note))
    if status=="accepted":
        c.execute("UPDATE associations SET active_revision_id=? WHERE id=?",(rid,a["id"]))
        if action=="associate": c.execute("INSERT OR IGNORE INTO movement_anatomy VALUES (?,?)",(a["movement_id"],a["anatomy_id"]))
        else: c.execute("DELETE FROM movement_anatomy WHERE movement_id=? AND anatomy_id=?",(a["movement_id"],a["anatomy_id"]))
    return rid

def manual_change(c,mid,aid,add,kind="human",author="Local user"):
    a=association(c,mid,aid)
    previous=one(c,"SELECT * FROM association_revisions WHERE id=?",(a["active_revision_id"],)) if a["active_revision_id"] else None
    # Retain the previous evidence when only retiring an association.
    revision(c,a,action="associate" if add else "remove",status="accepted",author=author,author_kind=kind,
             role=previous["role"] if previous and not add else "",phase=previous["phase"] if previous and not add else "",
             explanation=previous["explanation"] if previous and not add else "",sources=json.loads(previous["sources"]) if previous and not add else [],
             review_note="Manual association; not evidence-verified" if add else "Removed from effective mapping")

def association_list(c,mid):
    need(c,"movements",mid)
    result=rows(c,"SELECT a.*,n.name AS anatomy_name,n.has_geometry FROM associations a JOIN anatomy n ON n.id=a.anatomy_id WHERE a.movement_id=? ORDER BY n.name",(mid,))
    for a in result:
        hist=rows(c,"SELECT * FROM association_revisions WHERE association_id=? ORDER BY rowid",(a["id"],))
        decided={r["proposal_id"] for r in hist if r["proposal_id"]}
        for r in hist:r["sources"]=json.loads(r["sources"]);r["pending"]=r["status"]=="proposed" and r["id"] not in decided
        for r in hist:
            r["resource_refs"]=rows(c,"SELECT r.id,r.title,r.url,r.citation FROM resources r JOIN revision_resources l ON l.resource_id=r.id WHERE l.revision_id=? ORDER BY r.title",(r["id"],))
            r["resource_ids"]=[x["id"] for x in r["resource_refs"]]
        a["history"]=hist
        a["active"]=next((r for r in hist if r["id"]==a["active_revision_id"]),None)
    return result

class AnatomyIn(BaseModel):
    id: Annotated[str,Field(max_length=80)] | None=None
    name: Annotated[str,Field(min_length=1,max_length=200)]
    kind: Literal["muscle","bone","joint","tendon","ligament","other"]
    laterality: Literal["right","left","midline","bilateral","unspecified"]
    @field_validator("name")
    @classmethod
    def clean(cls,v):
        if not v.strip():raise ValueError("Name required")
        return v.strip()
    @field_validator("id")
    @classmethod
    def fma(cls,v):
        if v is not None and not re.fullmatch(r"FMA[0-9]+",v):raise ValueError("Provide an FMA identity or omit for a local UUID")
        return v

class ProposalIn(BaseModel):
    anatomy_id: str
    action: Literal["associate","remove"]="associate"
    role: Annotated[str,Field(max_length=200)]=""
    phase: Annotated[str,Field(max_length=200)]=""
    explanation: Annotated[str,Field(max_length=8000)]=""
    sources: Annotated[list[Annotated[str,Field(min_length=1,max_length=2000)]],Field(max_length=30)]=[]
    resource_ids: Annotated[list[str],Field(max_length=30)]=[]
    author: Annotated[str,Field(min_length=1,max_length=200)]
    author_kind: Literal["human","agent"]="agent"
    @field_validator("author")
    @classmethod
    def author_required(cls,v):
        if not v.strip():raise ValueError("Author required")
        return v.strip()
    @field_validator("sources")
    @classmethod
    def source_required(cls,v):
        if any(not s.strip() for s in v):raise ValueError("Sources cannot be blank")
        return [s.strip() for s in v]

class ReviewIn(BaseModel):
    decision: Literal["accept","reject"]
    reviewer: Annotated[str,Field(min_length=1,max_length=200)]="Local user"
    note: Annotated[str,Field(max_length=4000)]=""

class Magnitude(BaseModel):
    resistance: Annotated[float,Field(ge=0,le=100000,allow_inf_nan=False)] | None
    unit: Literal["lb","kg"]
    repetitions: Annotated[int,Field(gt=0,le=100000,strict=True)]
class PlannedSetIn(Magnitude):
    id: str|None=None
    movement_id: str
    repetitions_max: Annotated[int,Field(gt=0,le=100000,strict=True)] | None = None
    superset_group: Annotated[str,Field(min_length=1,max_length=100)] | None = None
    @model_validator(mode="after")
    def validate_range(self):
        if self.repetitions_max is not None:
            if self.repetitions_max<self.repetitions:raise ValueError("Repetition range maximum must be at least the minimum")
            if self.repetitions_max==self.repetitions:self.repetitions_max=None
        if self.superset_group is not None:
            self.superset_group=self.superset_group.strip()
            if not self.superset_group:raise ValueError("Superset group cannot be blank")
        return self
class WorkoutIn(BaseModel):
    name: Annotated[str,Field(min_length=1,max_length=160)]
    scheduled_at: datetime
    sets: Annotated[list[PlannedSetIn],Field(max_length=500)]=[]
    revision: int|None=None
    source_prescription_id: str|None=None
    @field_validator("name")
    @classmethod
    def clean(cls,v):
        if not v.strip():raise ValueError("Name required")
        return v.strip()
    @field_validator("scheduled_at")
    @classmethod
    def aware(cls,v):
        if v.utcoffset() is None:raise ValueError("Timezone required")
        return v.astimezone(timezone.utc)
class WorkoutAction(BaseModel):
    action: Literal["start","finish"]
class SkipIn(BaseModel):
    note: Annotated[str,Field(max_length=4000)]=""

def workout_rows(c, wid=None, aid=None):
    where=[];params=[]
    if wid:where.append("w.id=?");params.append(wid)
    if aid:where.append("EXISTS(SELECT 1 FROM planned_sets p JOIN movement_anatomy a ON p.movement_id=a.movement_id WHERE p.workout_id=w.id AND a.anatomy_id=?)");params.append(aid)
    q="SELECT w.* FROM workouts w"+(" WHERE "+" AND ".join(where) if where else "")+" ORDER BY scheduled_at,id"
    data=rows(c,q,params)
    for w in data:
        w["sets"]=rows(c,"""SELECT p.*,e.id AS execution_id FROM planned_sets p LEFT JOIN executions e ON p.id=e.planned_set_id WHERE p.workout_id=? ORDER BY p.position""",(w["id"],))
        w["executions"]=rows(c,"SELECT * FROM executions WHERE workout_id=? ORDER BY performed_at,rowid",(w["id"],))
        for e in w["executions"]:
            e["anatomy_ids"]=[r["anatomy_id"] for r in rows(c,"SELECT anatomy_id FROM execution_anatomy WHERE execution_id=? ORDER BY anatomy_id",(e["id"],))]
    return data

def replace_sets(c,wid,sets):
    existing={p["id"]:p for p in rows(c,"SELECT * FROM planned_sets WHERE workout_id=?",(wid,))}
    ids=[p.id for p in sets if p.id]
    if len(set(ids))!=len(ids) or not set(ids)<=set(existing):raise HTTPException(422,"Invalid or duplicate planned set identity")
    canonical=canonical_sets([p.model_dump() for p in sets])
    # No executions exist on planned workouts; keeping existing IDs preserves planned identity across reordering.
    c.execute("DELETE FROM planned_sets WHERE workout_id=?",(wid,))
    for pos,p in enumerate(sets):
        m=need(c,"movements",p.movement_id)
        c.execute("INSERT INTO planned_sets(id,workout_id,movement_id,movement_name,position,resistance,unit,repetitions,repetitions_max,superset_group) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (p.id or uid(),wid,m["id"],m["name"],pos,p.resistance,p.unit,p.repetitions,p.repetitions_max,canonical[pos][-1]))

def register(app,path,database):
    from . import pass3
    @app.post("/api/anatomy",status_code=201)
    def register_anatomy(p:AnatomyIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            aid=p.id or "local:"+uid()
            if one(c,"SELECT id FROM anatomy WHERE id=?",(aid,)):raise HTTPException(409,"Anatomy already registered")
            c.execute("INSERT INTO anatomy(id,name,kind,laterality,element_id,representation_id,group_id,has_geometry) VALUES (?,?,?,?,?,?,?,0)",(aid,p.name,p.kind,p.laterality,"","",None))
            return need(c,"anatomy",aid)
    @app.get("/api/movements/{mid}/associations")
    def associations(mid:str):
        with database(path) as c:return association_list(c,mid)
    @app.post("/api/movements/{mid}/associations",status_code=201)
    def propose(mid:str,p:ProposalIn):
        if p.action=="associate" and (not p.role.strip() or not (p.sources or p.resource_ids)):raise HTTPException(422,"An evidenced association needs a role and at least one source")
        if p.action=="remove" and not p.explanation.strip():raise HTTPException(422,"Explain proposed removal")
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            a=association(c,mid,p.anatomy_id)
            rid=revision(c,a,action=p.action,status="proposed",role=p.role,phase=p.phase,explanation=p.explanation,sources=p.sources,author=p.author,author_kind=p.author_kind)
            for resource_id in dict.fromkeys(p.resource_ids):
                pass3.link(c,mid,resource_id)
                c.execute("INSERT INTO revision_resources VALUES (?,?)",(rid,resource_id))
            return {"association_id":a["id"],"revision_id":rid}
    @app.post("/api/associations/proposals/{rid}/review")
    def review(rid:str,p:ReviewIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            r=need(c,"association_revisions",rid);a=need(c,"associations",r["association_id"])
            if r["status"]!="proposed" or one(c,"SELECT id FROM association_revisions WHERE proposal_id=?",(rid,)):raise HTTPException(409,"Proposal already resolved or not a proposal")
            if p.decision=="accept" and a["active_revision_id"]!=r["base_revision_id"]:raise HTTPException(409,"Association changed; submit a new proposal against current revision")
            rev=revision(c,a,action=r["action"],status="accepted" if p.decision=="accept" else "rejected",role=r["role"],phase=r["phase"],explanation=r["explanation"],sources=json.loads(r["sources"]),author=p.reviewer.strip() or "Local user",author_kind="human",verification="reviewed" if p.decision=="accept" else "unverified",proposal_id=rid,review_note=p.note)
            c.execute("INSERT INTO revision_resources SELECT ?,resource_id FROM revision_resources WHERE revision_id=?",(rev,rid))
            return {"revision_id":rev,"decision":p.decision}
    @app.get("/api/workouts")
    def workouts():
        with database(path) as c:return workout_rows(c)
    @app.get("/api/workouts/{wid}")
    def workout_detail(wid:str):
        with database(path) as c:need(c,"workouts",wid);return workout_rows(c,wid)[0]
    @app.post("/api/workouts",status_code=201)
    def create_workout(p:WorkoutIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            wid=uid();c.execute("INSERT INTO workouts(id,name,scheduled_at,status,created_at) VALUES (?,?,?,'planned',?)",(wid,p.name,p.scheduled_at.isoformat(),now()))
            replace_sets(c,wid,p.sets);pass3.assign(c,wid,p.source_prescription_id);return workout_rows(c,wid)[0]
    @app.put("/api/workouts/{wid}")
    def update_workout(wid:str,p:WorkoutIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");w=need(c,"workouts",wid)
            if w["status"]!="planned" or p.revision!=w["revision"]:raise HTTPException(409,"Plan already started or changed; reload")
            c.execute("UPDATE workouts SET name=?,scheduled_at=?,revision=revision+1 WHERE id=?",(p.name,p.scheduled_at.isoformat(),wid));replace_sets(c,wid,p.sets);pass3.assign(c,wid);return workout_rows(c,wid)[0]
    @app.post("/api/workouts/{wid}/state")
    def workout_state(wid:str,p:WorkoutAction):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");w=need(c,"workouts",wid)
            if p.action=="start" and w["status"]=="planned":
                c.execute("UPDATE workouts SET status='active',started_at=? WHERE id=?",(now(),wid))
            elif p.action=="finish" and w["status"]=="active":
                if one(c,"SELECT p.id FROM planned_sets p LEFT JOIN executions e ON e.planned_set_id=p.id WHERE p.workout_id=? AND p.skipped_at IS NULL AND e.id IS NULL",(wid,)):raise HTTPException(409,"Record or skip remaining planned sets before finishing")
                c.execute("UPDATE workouts SET status='completed',completed_at=? WHERE id=?",(now(),wid))
            else:raise HTTPException(409,"Invalid workout state transition")
            return workout_rows(c,wid)[0]
    @app.post("/api/workouts/{wid}/sets/{sid}/skip")
    def skip(wid:str,sid:str,p:SkipIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");w=need(c,"workouts",wid);s=need(c,"planned_sets",sid)
            if w["status"]!="active" or s["workout_id"]!=wid or s["skipped_at"] or one(c,"SELECT id FROM executions WHERE planned_set_id=?",(sid,)):raise HTTPException(409,"Cannot skip this set")
            c.execute("UPDATE planned_sets SET skipped_at=?,skip_note=? WHERE id=?",(now(),p.note,sid));return workout_rows(c,wid)[0]
