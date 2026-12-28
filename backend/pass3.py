"""Pass 3: immutable prescriptions, repeatable sessions and research resources."""
import base64
import binascii
import json
import os
from pathlib import Path
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit, urlunsplit
from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from .pass4 import canonical_sets
from .pass2 import now, uid, rows, one, need, PlannedSetIn, WorkoutIn, replace_sets, workout_rows, association_list

SCHEMA = """
CREATE TABLE prescriptions (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, content_key TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL
);
CREATE TABLE prescription_sets (
 prescription_id TEXT NOT NULL REFERENCES prescriptions(id), position INTEGER NOT NULL,
 movement_id TEXT NOT NULL REFERENCES movements(id), resistance REAL NOT NULL CHECK(resistance>=0),
 unit TEXT NOT NULL CHECK(unit IN ('lb','kg')), repetitions INTEGER NOT NULL CHECK(repetitions>0),
 PRIMARY KEY(prescription_id,position)
);
CREATE TABLE prescription_derivations (
 id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES prescriptions(id),
 target_id TEXT NOT NULL REFERENCES prescriptions(id), created_at TEXT NOT NULL,
 reused INTEGER NOT NULL CHECK(reused IN (0,1)), CHECK(source_id<>target_id)
);
ALTER TABLE workouts ADD COLUMN prescription_id TEXT REFERENCES prescriptions(id);
CREATE INDEX ix_workout_prescription ON workouts(prescription_id);
CREATE TABLE programs (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE program_days (
 id TEXT PRIMARY KEY, program_id TEXT NOT NULL REFERENCES programs(id), position INTEGER NOT NULL,
 label TEXT NOT NULL, prescription_id TEXT REFERENCES prescriptions(id),
 UNIQUE(program_id,position)
);
ALTER TABLE workouts ADD COLUMN program_id TEXT REFERENCES programs(id);
ALTER TABLE workouts ADD COLUMN program_day_id TEXT REFERENCES program_days(id);
ALTER TABLE workouts ADD COLUMN program_day_label TEXT;
ALTER TABLE workouts ADD COLUMN program_day_position INTEGER;
CREATE TABLE resources (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL, url TEXT, citation TEXT NOT NULL,
 notes TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX ix_resource_url ON resources(url) WHERE url IS NOT NULL;
CREATE TABLE movement_resources (
 movement_id TEXT NOT NULL REFERENCES movements(id), resource_id TEXT NOT NULL REFERENCES resources(id),
 note TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(movement_id,resource_id)
);
CREATE TABLE demonstrations (
 id TEXT PRIMARY KEY, movement_id TEXT NOT NULL REFERENCES movements(id), resource_id TEXT NOT NULL REFERENCES resources(id),
 title TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('link','video','image','gif')),
 url TEXT, media_type TEXT, media_name TEXT, start_seconds REAL, end_seconds REAL,
 created_at TEXT NOT NULL, CHECK((url IS NULL)<>(media_type IS NULL))
);
CREATE TABLE preferred_demonstrations (
 movement_id TEXT PRIMARY KEY REFERENCES movements(id), demonstration_id TEXT NOT NULL REFERENCES demonstrations(id)
);
CREATE TABLE technique_notes (
 id TEXT PRIMARY KEY, movement_id TEXT NOT NULL REFERENCES movements(id), resource_id TEXT REFERENCES resources(id),
 body TEXT NOT NULL, author TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE revision_resources (
 revision_id TEXT NOT NULL REFERENCES association_revisions(id),
 resource_id TEXT NOT NULL REFERENCES resources(id), PRIMARY KEY(revision_id,resource_id)
);
"""

def clean_sets(sets):
    # Preserve units as authored; numeric representation, row identities and labels do not distinguish prescriptions.
    return [[s['movement_id'], float(s['resistance']) or 0.0, s['unit'], int(s['repetitions'])] for s in sets]

def resolve(c,name,sets,source=None):
    legacy=c.execute("PRAGMA user_version").fetchone()[0]<4
    content=clean_sets(sets) if legacy else canonical_sets(sets)
    key=json.dumps(content,ensure_ascii=False,separators=(',',':'))
    if source: need(c,"prescriptions",source)
    existing=one(c,"SELECT id FROM prescriptions WHERE content_key=?",(key,))
    pid=existing["id"] if existing else uid()
    if not existing:
        c.execute("INSERT INTO prescriptions VALUES (?,?,?,?)",(pid,name,key,now()))
        c.executemany("INSERT INTO prescription_sets VALUES (?,?,?,?,?,?)" if legacy else "INSERT INTO prescription_sets(prescription_id,position,movement_id,resistance,unit,repetitions,repetitions_max,superset_group) VALUES (?,?,?,?,?,?,?,?)",[(pid,i,*s) for i,s in enumerate(content)])
    if source and source!=pid:
        c.execute("INSERT INTO prescription_derivations VALUES (?,?,?,?,?)",(uid(),source,pid,now(),int(bool(existing))))
    return pid

def assign(c,wid,source=None):
    w=need(c,"workouts",wid)
    sets=rows(c,"SELECT * FROM planned_sets WHERE workout_id=? ORDER BY position",(wid,))
    pid=resolve(c,w["name"],sets,source or w["prescription_id"])
    c.execute("UPDATE workouts SET prescription_id=? WHERE id=?",(pid,wid))
    return pid

def migrate(c,version):
    if version==3:return
    if version!=2:raise RuntimeError("Pass 3 requires schema 2")
    for stmt in SCHEMA.split(";"):
        if stmt.strip():c.execute(stmt)
    for w in rows(c,"SELECT id FROM workouts ORDER BY created_at,id"):
        assign(c,w["id"])
    c.execute("PRAGMA user_version=3")

def prescriptions(c,pid=None):
    rr=rows(c,"SELECT id,name,created_at FROM prescriptions"+(" WHERE id=?" if pid else "")+" ORDER BY created_at,id",(pid,) if pid else ())
    for p in rr:
        p["sets"]=rows(c,"SELECT p.*,m.name AS movement_name FROM prescription_sets p JOIN movements m ON m.id=p.movement_id WHERE p.prescription_id=? ORDER BY position",(p["id"],))
        p["derivations"]=rows(c,"SELECT * FROM prescription_derivations WHERE source_id=? OR target_id=? ORDER BY created_at",(p["id"],p["id"]))
        p["sessions"]=rows(c,"SELECT id,name,scheduled_at,status FROM workouts WHERE prescription_id=? ORDER BY scheduled_at,id",(p["id"],))
    return rr

class PrescriptionIn(BaseModel):
    name: Annotated[str,Field(min_length=1,max_length=160)]
    sets: Annotated[list[PlannedSetIn],Field(max_length=500)]
    source_id: str|None=None
    @field_validator("name")
    @classmethod
    def strip(cls,v):
        if not v.strip():raise ValueError("Name required")
        return v.strip()

class ScheduleIn(BaseModel):
    scheduled_at: datetime
    program_day_id: str|None=None
    @field_validator("scheduled_at")
    @classmethod
    def aware(cls,v):return WorkoutIn.aware(v)

class DayIn(BaseModel):
    id: str|None=None
    label: Annotated[str,Field(min_length=1,max_length=160)]
    prescription_id: str|None=None

class ProgramIn(BaseModel):
    name: Annotated[str,Field(min_length=1,max_length=160)]
    description: Annotated[str,Field(max_length=4000)]=""
    days: Annotated[list[DayIn],Field(min_length=1,max_length=366)]
    revision: int|None=None

def programs(c,pid=None):
    rr=rows(c,"SELECT * FROM programs"+(" WHERE id=?" if pid else "")+" ORDER BY name,id",(pid,) if pid else ())
    for p in rr:p["days"]=rows(c,"SELECT * FROM program_days WHERE program_id=? AND position>=0 ORDER BY position",(p["id"],))
    return rr

def save_days(c,pid,days):
    old={d["id"] for d in rows(c,"SELECT id FROM program_days WHERE program_id=? AND position>=0",(pid,))}
    ids=[d.id for d in days if d.id]
    if len(set(ids))!=len(ids) or not set(ids)<=old:raise HTTPException(422,"Invalid program day identity")
    # Retire removed slots instead of deleting their session references.
    offset=one(c,"SELECT COALESCE(MIN(position),0) AS n FROM program_days WHERE program_id=?",(pid,))["n"]
    for i,did in enumerate(sorted(old)):
        c.execute("UPDATE program_days SET position=? WHERE id=?",(min(0,offset)-i-1,did))
    for i,d in enumerate(days):
        if not d.label.strip():raise HTTPException(422,"Day label required")
        if d.prescription_id:need(c,"prescriptions",d.prescription_id)
        if d.id:c.execute("UPDATE program_days SET position=?,label=?,prescription_id=? WHERE id=?",(i,d.label.strip(),d.prescription_id,d.id))
        else:c.execute("INSERT INTO program_days VALUES (?,?,?,?,?)",(uid(),pid,i,d.label.strip(),d.prescription_id))

def safe_url(v):
    if v is None:return None
    v=v.strip()
    try:
        p=urlsplit(v)
        if p.scheme not in ("http","https") or not p.hostname or p.username or p.password or any(ch.isspace() or ord(ch)<32 for ch in v):raise ValueError()
        _=p.port
    except ValueError:raise ValueError("Use a valid HTTP(S) URL without credentials")
    return urlunsplit(p)

class ResourceIn(BaseModel):
    title: Annotated[str,Field(min_length=1,max_length=300)]
    kind: Literal["web","video","book","article","other"]
    url: Annotated[str,Field(max_length=4000)]|None=None
    citation: Annotated[str,Field(max_length=4000)]=""
    notes: Annotated[str,Field(max_length=8000)]=""
    @field_validator("url")
    @classmethod
    def valid(cls,v):return safe_url(v)

class LinkIn(BaseModel):
    resource_id: str
    note: Annotated[str,Field(max_length=4000)]=""

class DemoIn(BaseModel):
    resource_id: str
    title: Annotated[str,Field(min_length=1,max_length=300)]
    kind: Literal["link","video","image","gif"]
    url: Annotated[str,Field(max_length=4000)]|None=None
    start_seconds: Annotated[float,Field(ge=0,le=1000000,allow_inf_nan=False)]|None=None
    end_seconds: Annotated[float,Field(gt=0,le=1000000,allow_inf_nan=False)]|None=None
    media_base64: Annotated[str,Field(max_length=69905068)]|None=None
    media_type: Literal["video/mp4","video/webm","image/gif","image/png","image/jpeg","image/webp"]|None=None
    media_name: Annotated[str,Field(max_length=300)]|None=None
    @field_validator("url")
    @classmethod
    def valid(cls,v):return safe_url(v)

class PreferredIn(BaseModel):
    demonstration_id: str|None=None

class TechniqueIn(BaseModel):
    body: Annotated[str,Field(min_length=1,max_length=20000)]
    author: Annotated[str,Field(min_length=1,max_length=200)]="Local user"
    resource_id: str|None=None

def link(c,mid,rid,note=""):
    need(c,"movements",mid);need(c,"resources",rid)
    c.execute("INSERT INTO movement_resources VALUES (?,?,?,?) ON CONFLICT(movement_id,resource_id) DO NOTHING",(mid,rid,note,now()))

def research(c,mid):
    need(c,"movements",mid)
    return {"resources":rows(c,"SELECT r.*,l.note AS link_note FROM resources r JOIN movement_resources l ON l.resource_id=r.id WHERE l.movement_id=? ORDER BY r.title",(mid,)),
            "demonstrations":rows(c,"SELECT d.*,r.title AS resource_title,COALESCE(p.demonstration_id=d.id,0) AS preferred FROM demonstrations d JOIN resources r ON r.id=d.resource_id LEFT JOIN preferred_demonstrations p ON p.movement_id=d.movement_id WHERE d.movement_id=? ORDER BY preferred DESC,d.created_at",(mid,)),
            "technique":rows(c,"SELECT t.*,r.title AS resource_title FROM technique_notes t LEFT JOIN resources r ON r.id=t.resource_id WHERE t.movement_id=? ORDER BY t.created_at DESC",(mid,))}

def resource_detail(c,rid):
    r=need(c,"resources",rid)
    r["movements"]=rows(c,"SELECT m.id,m.name,l.note FROM movements m JOIN movement_resources l ON l.movement_id=m.id WHERE l.resource_id=? ORDER BY m.name",(rid,))
    return r

def context(c,scope,ident):
    target=None; ids=[]
    if scope=="resource":
        target=resource_detail(c,ident);ids=[m["id"] for m in target["movements"]]
    elif scope=="movement":target=need(c,"movements",ident);ids=[ident]
    elif scope=="workout":
        need(c,"prescriptions",ident);target=prescriptions(c,ident)[0];target.pop("sessions");ids=[s["movement_id"] for s in target["sets"]]
    elif scope=="program":
        need(c,"programs",ident);target=programs(c,ident)[0]
        for d in target["days"]:
            if d["prescription_id"]:ids.extend(s["movement_id"] for s in rows(c,"SELECT movement_id FROM prescription_sets WHERE prescription_id=?",(d["prescription_id"],)))
    elif scope=="anatomy":
        target=need(c,"anatomy",ident);ids=[r["movement_id"] for r in rows(c,"SELECT movement_id FROM associations WHERE anatomy_id=?",(ident,))]
    else:raise HTTPException(404,"Unknown investigation scope")
    movement_data=[]
    for mid in dict.fromkeys(ids):
        m=need(c,"movements",mid);m.update(research(c,mid));m["associations"]=association_list(c,mid);movement_data.append(m)
    return {"scope":scope,"target":target,"movements":movement_data,
            "anatomy_registry":rows(c,"SELECT id,name,kind,laterality,has_geometry FROM anatomy ORDER BY name"),
            "instructions":"Investigate the selected scope using registered research resources, distinguish technique inspiration from anatomical evidence, resolve existing identities, and avoid duplicate research. Register missing movements/anatomy only when justified. Submit sourced proposals via POST /api/movements/{id}/associations; leave them pending for human review. Register new resources and demonstrations through the documented API; do not download protected media or invent citations. Use agent.py --help. Context excludes execution history."}

def verify_media(data,mime):
    return {"video/mp4":lambda:len(data)>=12 and data[4:8]==b"ftyp",
            "video/webm":lambda:data.startswith(b"\x1a\x45\xdf\xa3"),
            "image/gif":lambda:data.startswith((b"GIF87a",b"GIF89a")),
            "image/png":lambda:data.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/jpeg":lambda:data.startswith(b"\xff\xd8\xff"),
            "image/webp":lambda:data.startswith(b"RIFF") and data[8:12]==b"WEBP"}[mime]()

def register(app,path,database):
    media_dir=path.parent/(path.name+".media")
    @app.get("/api/prescriptions")
    def list_prescriptions():
        with database(path) as c:return prescriptions(c)
    @app.get("/api/prescriptions/{pid}")
    def get_prescription(pid:str):
        with database(path) as c:need(c,"prescriptions",pid);return prescriptions(c,pid)[0]
    @app.post("/api/prescriptions")
    def save_prescription(p:PrescriptionIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            for s in p.sets:need(c,"movements",s.movement_id)
            pid=resolve(c,p.name,[s.model_dump() for s in p.sets],p.source_id)
            return prescriptions(c,pid)[0]
    @app.post("/api/prescriptions/{pid}/schedule",status_code=201)
    def schedule(pid:str,p:ScheduleIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            pres=need(c,"prescriptions",pid);day=None
            if p.program_day_id:
                day=need(c,"program_days",p.program_day_id)
                if day["position"]<0 or day["prescription_id"]!=pid:raise HTTPException(409,"Program day no longer selects this prescription")
            wid=uid()
            c.execute("INSERT INTO workouts(id,name,scheduled_at,status,created_at,prescription_id,program_id,program_day_id,program_day_label,program_day_position) VALUES (?,?,?,'planned',?,?,?,?,?,?)",(wid,pres["name"],p.scheduled_at.isoformat(),now(),pid,day["program_id"] if day else None,day["id"] if day else None,day["label"] if day else None,day["position"] if day else None))
            replace_sets(c,wid,[PlannedSetIn(**s) for s in rows(c,"SELECT * FROM prescription_sets WHERE prescription_id=? ORDER BY position",(pid,))])
            return workout_rows(c,wid)[0]
    @app.get("/api/programs")
    def list_programs():
        with database(path) as c:return programs(c)
    @app.get("/api/programs/{pid}")
    def get_program(pid:str):
        with database(path) as c:need(c,"programs",pid);return programs(c,pid)[0]
    @app.post("/api/programs",status_code=201)
    def new_program(p:ProgramIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            if not p.name.strip():raise HTTPException(422,"Name required")
            pid=uid();c.execute("INSERT INTO programs(id,name,description,created_at) VALUES (?,?,?,?)",(pid,p.name.strip(),p.description,now()));save_days(c,pid,p.days)
            return programs(c,pid)[0]
    @app.put("/api/programs/{pid}")
    def edit_program(pid:str,p:ProgramIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");old=need(c,"programs",pid)
            if old["revision"]!=p.revision:raise HTTPException(409,"Program changed; reload")
            if not p.name.strip():raise HTTPException(422,"Name required")
            c.execute("UPDATE programs SET name=?,description=?,revision=revision+1 WHERE id=?",(p.name.strip(),p.description,pid));save_days(c,pid,p.days)
            return programs(c,pid)[0]
    @app.get("/api/resources")
    def list_resources():
        with database(path) as c:return [resource_detail(c,r["id"]) for r in rows(c,"SELECT id FROM resources ORDER BY title")]
    @app.get("/api/resources/{rid}")
    def get_resource(rid:str):
        with database(path) as c:return resource_detail(c,rid)
    @app.post("/api/resources")
    def create_resource(p:ResourceIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE")
            if not p.title.strip() or not (p.url or p.citation.strip()):raise HTTPException(422,"Title and URL or citation required")
            prior=one(c,"SELECT id FROM resources WHERE url=?",(p.url,)) if p.url else one(c,"SELECT id FROM resources WHERE url IS NULL AND citation=? AND title=?",(p.citation.strip(),p.title.strip()))
            if prior:return resource_detail(c,prior["id"])
            rid=uid();c.execute("INSERT INTO resources VALUES (?,?,?,?,?,?,?)",(rid,p.title.strip(),p.kind,p.url,p.citation.strip(),p.notes,now()));return resource_detail(c,rid)
    @app.get("/api/movements/{mid}/research")
    def get_research(mid:str):
        with database(path) as c:return research(c,mid)
    @app.post("/api/movements/{mid}/resources")
    def attach(mid:str,p:LinkIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");link(c,mid,p.resource_id,p.note);return research(c,mid)
    @app.post("/api/movements/{mid}/technique",status_code=201)
    def technique(mid:str,p:TechniqueIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");need(c,"movements",mid)
            if not p.body.strip() or not p.author.strip():raise HTTPException(422,"Body and author required")
            if p.resource_id:link(c,mid,p.resource_id)
            c.execute("INSERT INTO technique_notes VALUES (?,?,?,?,?,?)",(uid(),mid,p.resource_id,p.body.strip(),p.author.strip(),now()));return research(c,mid)
    @app.post("/api/movements/{mid}/demonstrations",status_code=201)
    def demonstration(mid:str,p:DemoIn):
        if not p.title.strip() or bool(p.url)==bool(p.media_base64):raise HTTPException(422,"Provide a title and exactly one URL or local file")
        if p.end_seconds is not None and p.end_seconds<=(p.start_seconds or 0):raise HTTPException(422,"End must follow start")
        if p.kind in ("image","gif") and (p.start_seconds is not None or p.end_seconds is not None):raise HTTPException(422,"Image timestamps not supported")
        data=None;dest=None
        if p.media_base64:
            if not p.media_type or p.kind=="link" or (p.kind=="video")!=p.media_type.startswith("video/") or (p.kind=="gif")!=(p.media_type=="image/gif"):raise HTTPException(422,"File type and demonstration kind must match")
            try:data=base64.b64decode(p.media_base64,validate=True)
            except (ValueError,binascii.Error):raise HTTPException(422,"Invalid base64")
            if len(data)>50*1024*1024 or not verify_media(data,p.media_type):raise HTTPException(422,"Unsupported file or over 50 MiB")
        elif p.media_type:raise HTTPException(422,"External references must not specify local MIME")
        did=uid()
        try:
            with database(path) as c:
                c.execute("BEGIN IMMEDIATE");link(c,mid,p.resource_id)
                if data is not None:
                    media_dir.mkdir(mode=0o700,exist_ok=True)
                    dest=media_dir/did
                    with os.fdopen(os.open(dest,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),"wb") as f:f.write(data)
                c.execute("INSERT INTO demonstrations VALUES (?,?,?,?,?,?,?,?,?,?,?)",(did,mid,p.resource_id,p.title.strip(),p.kind,p.url,p.media_type,Path(p.media_name or "media").name if data is not None else None,p.start_seconds,p.end_seconds,now()))
                result=research(c,mid)
            return result
        except BaseException:
            if dest is not None:dest.unlink(missing_ok=True)
            raise
    @app.put("/api/movements/{mid}/preferred-demonstration")
    def preferred(mid:str,p:PreferredIn):
        with database(path) as c:
            c.execute("BEGIN IMMEDIATE");need(c,"movements",mid)
            if p.demonstration_id:
                d=need(c,"demonstrations",p.demonstration_id)
                if d["movement_id"]!=mid:raise HTTPException(422,"Demonstration belongs to another movement")
                c.execute("INSERT INTO preferred_demonstrations VALUES (?,?) ON CONFLICT(movement_id) DO UPDATE SET demonstration_id=excluded.demonstration_id",(mid,d["id"]))
            else:c.execute("DELETE FROM preferred_demonstrations WHERE movement_id=?",(mid,))
            return research(c,mid)
    @app.get("/api/media/{did}")
    def media(did:str):
        with database(path) as c:
            d=need(c,"demonstrations",did)
            if not d["media_type"] or not (media_dir/d["id"]).is_file():raise HTTPException(404,"Local media unavailable")
            return FileResponse(media_dir/d["id"],media_type=d["media_type"],headers={"X-Content-Type-Options":"nosniff","Cache-Control":"no-store"})
    @app.get("/api/delegations/{scope}/{ident}")
    def delegation(scope:Literal["resource","movement","workout","program","anatomy"],ident:str):
        with database(path) as c:return context(c,scope,ident)
