"""Prescription fidelity. All existing IDs, historical magnitudes and row order survive."""
import json
from fastapi import HTTPException

def canonical_sets(sets):
    """Ordered rows; group labels are authoring aids, not semantic identities."""
    groups={}
    result=[]
    for i,s in enumerate(sets):
        group=s.get("superset_group")
        if group is not None:
            groups.setdefault(group,[]).append(i)
        weight=s["resistance"]
        low=s["repetitions"]
        high=s.get("repetitions_max")
        result.append([s["movement_id"],None if weight is None else float(weight) or 0.0,
                       s["unit"],low,high if high is not None and high!=low else None,group])
    labels={}
    for label,positions in groups.items():
        if len(positions)<2 or positions!=list(range(positions[0],positions[-1]+1)):
            raise HTTPException(422,"Each superset must contain at least two consecutive sets. Use a separate group for each round.")
        labels[label]=str(len(labels)+1)
    for s in result:
        if s[-1] is not None:s[-1]=labels[s[-1]]
    return result

def content_key(sets):
    return json.dumps(canonical_sets(sets),ensure_ascii=False,separators=(',',':'))

# Rebuild only these three tables: SQLite cannot remove NOT NULL in-place.
# Foreign keys are temporarily disabled by init_db before its transaction, then
# checked before commit. Explicit rowid copying preserves historical tie ordering.
SCHEMA = """
CREATE TABLE planned_sets_v4 (
 id TEXT PRIMARY KEY, workout_id TEXT NOT NULL REFERENCES workouts(id),
 movement_id TEXT NOT NULL REFERENCES movements(id), movement_name TEXT NOT NULL,
 position INTEGER NOT NULL, resistance REAL CHECK(resistance>=0),
 unit TEXT NOT NULL CHECK(unit IN ('lb','kg')), repetitions INTEGER NOT NULL CHECK(repetitions>0),
 skipped_at TEXT, skip_note TEXT, repetitions_max INTEGER CHECK(repetitions_max>repetitions),
 superset_group TEXT, UNIQUE(workout_id,position)
);
INSERT INTO planned_sets_v4(rowid,id,workout_id,movement_id,movement_name,position,resistance,unit,repetitions,skipped_at,skip_note)
 SELECT rowid,id,workout_id,movement_id,movement_name,position,resistance,unit,repetitions,skipped_at,skip_note FROM planned_sets;
DROP TABLE planned_sets;
ALTER TABLE planned_sets_v4 RENAME TO planned_sets;
CREATE TABLE prescription_sets_v4 (
 prescription_id TEXT NOT NULL REFERENCES prescriptions(id), position INTEGER NOT NULL,
 movement_id TEXT NOT NULL REFERENCES movements(id), resistance REAL CHECK(resistance>=0),
 unit TEXT NOT NULL CHECK(unit IN ('lb','kg')), repetitions INTEGER NOT NULL CHECK(repetitions>0),
 repetitions_max INTEGER CHECK(repetitions_max>repetitions), superset_group TEXT,
 PRIMARY KEY(prescription_id,position)
);
INSERT INTO prescription_sets_v4(rowid,prescription_id,position,movement_id,resistance,unit,repetitions)
 SELECT rowid,prescription_id,position,movement_id,resistance,unit,repetitions FROM prescription_sets;
DROP TABLE prescription_sets;
ALTER TABLE prescription_sets_v4 RENAME TO prescription_sets;
CREATE TABLE executions_v4 (
 id TEXT PRIMARY KEY, movement_id TEXT NOT NULL REFERENCES movements(id),
 movement_name TEXT NOT NULL, performed_at TEXT NOT NULL,
 resistance REAL CHECK(resistance>=0), unit TEXT NOT NULL CHECK(unit IN ('lb','kg')),
 repetitions INTEGER NOT NULL CHECK(repetitions>0), notes TEXT NOT NULL,
 workout_id TEXT REFERENCES workouts(id), planned_set_id TEXT REFERENCES planned_sets(id)
);
INSERT INTO executions_v4(rowid,id,movement_id,movement_name,performed_at,resistance,unit,repetitions,notes,workout_id,planned_set_id)
 SELECT rowid,id,movement_id,movement_name,performed_at,resistance,unit,repetitions,notes,workout_id,planned_set_id FROM executions;
DROP TABLE executions;
ALTER TABLE executions_v4 RENAME TO executions;
CREATE UNIQUE INDEX ix_execution_planned_set ON executions(planned_set_id) WHERE planned_set_id IS NOT NULL;
CREATE INDEX ix_execution_workout ON executions(workout_id);
CREATE INDEX ix_execution_movement ON executions(movement_id);
"""

def migrate(c):
    if c.execute("PRAGMA user_version").fetchone()[0]==4:return
    if c.execute("PRAGMA foreign_keys").fetchone()[0]:raise RuntimeError("Migration requires foreign keys temporarily disabled")
    for stmt in SCHEMA.split(";"):
        if stmt.strip():c.execute(stmt)
    ids=[r[0] for r in c.execute("SELECT id FROM prescriptions")]
    for pid in ids:
        sets=[dict(r) for r in c.execute("SELECT * FROM prescription_sets WHERE prescription_id=? ORDER BY position",(pid,))]
        c.execute("UPDATE prescriptions SET content_key=? WHERE id=?",(content_key(sets),pid))
    c.execute("PRAGMA user_version=4")
