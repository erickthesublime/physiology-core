"""Local-only physiology API. Source geometry is read-only; user data is separate."""
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
import json
import os
import sqlite3
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ASSETS = ROOT / "anatomy/generated"
DEFAULT_DB = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "physiology-core/physiology.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS anatomy (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, laterality TEXT NOT NULL,
 element_id TEXT NOT NULL, representation_id TEXT NOT NULL, group_id TEXT
);
CREATE TABLE IF NOT EXISTS notes (
 id TEXT PRIMARY KEY, anatomy_id TEXT NOT NULL REFERENCES anatomy(id),
 body TEXT NOT NULL CHECK(length(trim(body))>0), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS movements (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS movement_anatomy (
 movement_id TEXT NOT NULL REFERENCES movements(id),
 anatomy_id TEXT NOT NULL REFERENCES anatomy(id),
 PRIMARY KEY(movement_id, anatomy_id)
);
CREATE TABLE IF NOT EXISTS executions (
 id TEXT PRIMARY KEY, movement_id TEXT NOT NULL REFERENCES movements(id),
 movement_name TEXT NOT NULL, performed_at TEXT NOT NULL,
 resistance REAL NOT NULL CHECK(resistance>=0), unit TEXT NOT NULL CHECK(unit IN ('lb','kg')),
 repetitions INTEGER NOT NULL CHECK(repetitions>0), notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execution_anatomy (
 execution_id TEXT NOT NULL REFERENCES executions(id),
 anatomy_id TEXT NOT NULL REFERENCES anatomy(id),
 PRIMARY KEY(execution_id, anatomy_id)
);
CREATE INDEX IF NOT EXISTS ix_notes_anatomy ON notes(anatomy_id);
CREATE INDEX IF NOT EXISTS ix_movement_anatomy ON movement_anatomy(anatomy_id);
CREATE INDEX IF NOT EXISTS ix_execution_anatomy ON execution_anatomy(anatomy_id);
"""

def now():
    return datetime.now(timezone.utc).isoformat()

def new_id():
    return str(uuid.uuid4())

def read_rows(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]

@contextmanager
def database(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init_db(path, asset_dir):
    manifest = json.loads((asset_dir / "manifest.json").read_text())
    if not (asset_dir / "right_upper_limb.glb").is_file():
        raise RuntimeError("Missing GLB; run bash anatomy/fetch.sh")
    parts = manifest["parts"]
    ids = [p["id"] for p in parts]
    if not parts or len(ids) != len(set(ids)):
        raise RuntimeError("Invalid or duplicate anatomical identities")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with database(path) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise RuntimeError(f"Unsupported database version {version}")
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")
        for p in parts:
            conn.execute("""INSERT INTO anatomy VALUES (?,?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name, kind=excluded.kind,
                laterality=excluded.laterality, element_id=excluded.element_id,
                representation_id=excluded.representation_id, group_id=excluded.group_id""",
                (p["id"],p["name"],p["kind"],p["laterality"],p["element_id"],p["representation_id"],p.get("group_id")))
        conn.execute("PRAGMA user_version=1")
    path.chmod(0o600)
    return manifest

class NoteIn(BaseModel):
    body: Annotated[str, Field(min_length=1,max_length=20000)]
    @field_validator("body")
    @classmethod
    def strip_body(cls, v):
        if not v.strip(): raise ValueError("Note cannot be empty")
        return v.strip()

class MovementIn(BaseModel):
    name: Annotated[str, Field(min_length=1,max_length=160)]
    description: Annotated[str, Field(max_length=4000)] = ""
    anatomy_ids: Annotated[list[str], Field(min_length=1,max_length=1000)]
    @field_validator("name")
    @classmethod
    def strip_name(cls, v):
        if not v.strip(): raise ValueError("Name cannot be empty")
        return v.strip()
    @field_validator("anatomy_ids")
    @classmethod
    def distinct(cls,v):
        if len(set(v)) != len(v): raise ValueError("Duplicate anatomical association")
        return v

class ExecutionIn(BaseModel):
    movement_id: str
    resistance: Annotated[float, Field(ge=0,le=100000,allow_inf_nan=False)]
    unit: Literal["lb","kg"]
    repetitions: Annotated[int, Field(gt=0,le=100000,strict=True)]
    performed_at: datetime
    notes: Annotated[str, Field(max_length=4000)] = ""
    @field_validator("performed_at")
    @classmethod
    def timezone_required(cls,v):
        if v.tzinfo is None or v.utcoffset() is None: raise ValueError("Timezone required")
        return v.astimezone(timezone.utc)

def require_anatomy(conn, ids):
    for aid in ids:
        if not conn.execute("SELECT 1 FROM anatomy WHERE id=?", (aid,)).fetchone():
            raise HTTPException(404, f"Unknown anatomy: {aid}")

def movement_rows(conn, aid=None):
    if aid is None:
        rows=read_rows(conn,"SELECT * FROM movements ORDER BY name,id")
    else:
        rows=read_rows(conn,"SELECT m.* FROM movements m JOIN movement_anatomy a ON m.id=a.movement_id WHERE a.anatomy_id=? ORDER BY m.name,m.id",(aid,))
    for row in rows:
        row["anatomy_ids"]=[r["anatomy_id"] for r in read_rows(conn,"SELECT anatomy_id FROM movement_anatomy WHERE movement_id=? ORDER BY anatomy_id",(row["id"],))]
    return rows

def execution_rows(conn, aid=None):
    if aid is None:
        rows=read_rows(conn,"SELECT * FROM executions ORDER BY performed_at DESC,id DESC")
    else:
        rows=read_rows(conn,"SELECT e.* FROM executions e JOIN execution_anatomy a ON e.id=a.execution_id WHERE a.anatomy_id=? ORDER BY e.performed_at DESC,e.id DESC",(aid,))
    for row in rows:
        row["anatomy_ids"]=[r["anatomy_id"] for r in read_rows(conn,"SELECT anatomy_id FROM execution_anatomy WHERE execution_id=? ORDER BY anatomy_id",(row["id"],))]
    return rows

def create_app(db_path=None, asset_dir=None, frontend_dir=None):
    path = Path(db_path or os.environ.get("PHYSIOLOGY_DB", DEFAULT_DB)).expanduser().resolve()
    assets = Path(asset_dir or DEFAULT_ASSETS).resolve()
    frontend = Path(frontend_dir or ROOT / "frontend/dist")
    @asynccontextmanager
    async def lifespan(app):
        app.state.manifest = init_db(path, assets)
        yield
    app=FastAPI(title="Physiology",lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"] + (["testserver"] if db_path is not None else []))
    @app.middleware("http")
    async def local_mutations(request:Request, call_next):
        # A random website must not be able to submit personal records to localhost.
        if request.method in {"POST","PUT","PATCH","DELETE"}:
            origin=request.headers.get("origin")
            if origin and origin not in {"http://"+request.headers.get("host",""),"http://localhost:5173","http://127.0.0.1:5173"}:
                return JSONResponse({"detail":"Cross-origin write refused"},status_code=403)
            if not request.headers.get("content-type","").lower().startswith("application/json"):
                return JSONResponse({"detail":"JSON required"},status_code=415)
        response=await call_next(request)
        if request.url.path.startswith("/api/"): response.headers["Cache-Control"]="no-store"
        return response

    @app.get("/api/anatomy")
    def anatomy():
        with database(path) as conn:
            return read_rows(conn,"SELECT * FROM anatomy ORDER BY kind,name")
    @app.get("/api/manifest")
    def manifest():
        return app.state.manifest
    @app.get("/api/anatomy/{aid}")
    def detail(aid:str):
        with database(path) as conn:
            require_anatomy(conn,[aid])
            return {"anatomy":read_rows(conn,"SELECT * FROM anatomy WHERE id=?",(aid,))[0],
              "notes":read_rows(conn,"SELECT * FROM notes WHERE anatomy_id=? ORDER BY created_at DESC,id",(aid,)),
              "movements":movement_rows(conn,aid),"executions":execution_rows(conn,aid)}
    @app.post("/api/anatomy/{aid}/notes",status_code=201)
    def add_note(aid:str,payload:NoteIn):
        record={"id":new_id(),"anatomy_id":aid,"body":payload.body,"created_at":now()}
        with database(path) as conn:
            require_anatomy(conn,[aid])
            conn.execute("INSERT INTO notes VALUES (:id,:anatomy_id,:body,:created_at)",record)
        return record
    @app.get("/api/movements")
    def movements():
        with database(path) as conn: return movement_rows(conn)
    @app.post("/api/movements",status_code=201)
    def add_movement(payload:MovementIn):
        mid=new_id()
        with database(path) as conn:
            require_anatomy(conn,payload.anatomy_ids)
            conn.execute("INSERT INTO movements VALUES (?,?,?,?)",(mid,payload.name,payload.description,now()))
            conn.executemany("INSERT INTO movement_anatomy VALUES (?,?)",[(mid,a) for a in payload.anatomy_ids])
            return next(m for m in movement_rows(conn) if m["id"]==mid)
    @app.put("/api/movements/{mid}")
    def update_movement(mid:str,payload:MovementIn):
        with database(path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM movements WHERE id=?",(mid,)).fetchone():
                raise HTTPException(404,"Unknown movement")
            require_anatomy(conn,payload.anatomy_ids)
            conn.execute("UPDATE movements SET name=?,description=? WHERE id=?",(payload.name,payload.description,mid))
            conn.execute("DELETE FROM movement_anatomy WHERE movement_id=?",(mid,))
            conn.executemany("INSERT INTO movement_anatomy VALUES (?,?)",[(mid,a) for a in payload.anatomy_ids])
            return next(m for m in movement_rows(conn) if m["id"]==mid)
    @app.get("/api/executions")
    def executions():
        with database(path) as conn: return execution_rows(conn)
    @app.post("/api/executions",status_code=201)
    def add_execution(payload:ExecutionIn):
        eid=new_id()
        with database(path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            m=conn.execute("SELECT * FROM movements WHERE id=?",(payload.movement_id,)).fetchone()
            if not m: raise HTTPException(404,"Unknown movement")
            associations=read_rows(conn,"SELECT anatomy_id FROM movement_anatomy WHERE movement_id=?",(m["id"],))
            if not associations: raise HTTPException(409,"Movement has no associations")
            conn.execute("INSERT INTO executions VALUES (?,?,?,?,?,?,?,?)",
              (eid,m["id"],m["name"],payload.performed_at.isoformat(),payload.resistance,payload.unit,payload.repetitions,payload.notes))
            conn.executemany("INSERT INTO execution_anatomy VALUES (?,?)",[(eid,a["anatomy_id"]) for a in associations])
            return next(e for e in execution_rows(conn) if e["id"]==eid)
    app.mount("/models",StaticFiles(directory=assets,check_dir=False),name="models")
    if (frontend / "assets").is_dir():
        app.mount("/assets",StaticFiles(directory=frontend/"assets"),name="frontend-assets")
    @app.get("/",include_in_schema=False)
    def index():
        if not (frontend/"index.html").is_file(): raise HTTPException(503,"Build frontend first")
        return FileResponse(frontend/"index.html")
    return app

app=create_app()
