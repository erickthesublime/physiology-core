#!/usr/bin/env python3
"""Read and contribute to the local physiology API, never the SQLite file."""
import argparse
import base64
import mimetypes
from pathlib import Path
import json
import sys
import subprocess
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--url",default="http://127.0.0.1:8765",help="Local running app")
sub=parser.add_subparsers(dest="command",required=True)
sub.add_parser("movements")
sub.add_parser("anatomy")
for command in ("resources","prescriptions","programs","workouts"):sub.add_parser(command)
for command in ("save-prescription","save-workout","record-execution"):
    op=sub.add_parser(command,help="Submit a JSON payload through the local API")
    op.add_argument("--file",required=True,help="JSON file or - for stdin")
    if command=="save-workout":op.add_argument("--id",help="Update this planned workout; include its revision")
sch=sub.add_parser("schedule-prescription");sch.add_argument("prescription_id");sch.add_argument("scheduled_at");sch.add_argument("--program-day-id")
state=sub.add_parser("workout-state");state.add_argument("workout_id");state.add_argument("action",choices=["start","finish"])
skip=sub.add_parser("skip-set");skip.add_argument("workout_id");skip.add_argument("set_id");skip.add_argument("--note",default="")
ctx=sub.add_parser("context");ctx.add_argument("scope",choices=["resource","movement","workout","program","anatomy"]);ctx.add_argument("id")
rs=sub.add_parser("register-resource");rs.add_argument("title");rs.add_argument("--kind",choices=["web","video","book","article","other"],default="web");rs.add_argument("--source-url");rs.add_argument("--citation",default="");rs.add_argument("--notes",default="")
lk=sub.add_parser("link-resource");lk.add_argument("movement_id");lk.add_argument("resource_id");lk.add_argument("--note",default="")
dm=sub.add_parser("demonstration");dm.add_argument("movement_id");dm.add_argument("resource_id");dm.add_argument("title");dm.add_argument("--kind",choices=["link","video","image","gif"],default="link");group=dm.add_mutually_exclusive_group(required=True);group.add_argument("--source-url");group.add_argument("--file");dm.add_argument("--start",type=float);dm.add_argument("--end",type=float)
tn=sub.add_parser("technique");tn.add_argument("movement_id");tn.add_argument("body");tn.add_argument("--resource-id");tn.add_argument("--author",required=True)
d=sub.add_parser("inspect");d.add_argument("movement_id")
m=sub.add_parser("register-movement");m.add_argument("name");m.add_argument("--description",default="")
a=sub.add_parser("register-anatomy");a.add_argument("name");a.add_argument("--fma");a.add_argument("--kind",default="muscle");a.add_argument("--laterality",default="unspecified")
p=sub.add_parser("propose");p.add_argument("movement_id");p.add_argument("anatomy_id");p.add_argument("--action",choices=["associate","remove"],default="associate");p.add_argument("--role",default="");p.add_argument("--phase",default="");p.add_argument("--explanation",default="");p.add_argument("--source",action="append",default=[]);p.add_argument("--resource-id",action="append",default=[]);p.add_argument("--author",required=True)
r=sub.add_parser("review");r.add_argument("proposal_id");r.add_argument("decision",choices=["accept","reject"]);r.add_argument("--reviewer",required=True);r.add_argument("--note",default="")
g=sub.add_parser("acquire-geometry");g.add_argument("anatomy_id");g.add_argument("--anatomy-root",type=Path,help="Override local asset root (for isolated testing)")
args=parser.parse_args()
from urllib.parse import urlsplit,quote
url=urlsplit(args.url)
if url.scheme!="http" or url.hostname not in ("localhost","127.0.0.1") or url.username or url.password or url.path not in ("","/") or url.query or url.fragment:parser.error("Use the local http://127.0.0.1 or localhost application URL")
command=args.command;body=None;method=None
if command=="acquire-geometry":
    from anatomy.geometry import stage, ROOT
    try:
        with urlopen(args.url.rstrip("/")+"/api/anatomy", timeout=15) as f:
            record=next((r for r in json.load(f) if r["id"]==args.anatomy_id), None)
        if record is None:
            raise ValueError("Register this exact anatomy through the API first")
        result=stage(record,args.anatomy_root or ROOT)
        print(json.dumps(result,indent=2,ensure_ascii=False))
        sys.exit(3 if result["status"] in ("unavailable","ambiguous") else 0)
    except (ValueError, RuntimeError, OSError, HTTPError, URLError, subprocess.CalledProcessError) as e:
        print(f"Geometry acquisition failed: {e}",file=sys.stderr);sys.exit(1)
elif command in ("movements","anatomy","resources","prescriptions","programs","workouts"): endpoint="/"+command
elif command in ("save-prescription","save-workout","record-execution"):
    try:
        body=json.load(sys.stdin) if args.file=="-" else json.loads(Path(args.file).read_text())
        if not isinstance(body,dict):raise ValueError("Expected a JSON object")
    except (OSError,ValueError) as e:parser.error(str(e))
    endpoint={"save-prescription":"/prescriptions","save-workout":"/workouts","record-execution":"/executions"}[command]
    if command=="save-workout" and args.id: endpoint+="/"+quote(args.id,safe="");method="PUT"
elif command=="schedule-prescription":
    endpoint="/prescriptions/"+quote(args.prescription_id,safe="")+"/schedule"
    body={"scheduled_at":args.scheduled_at,"program_day_id":args.program_day_id}
elif command=="workout-state":
    endpoint="/workouts/"+quote(args.workout_id,safe="")+"/state";body={"action":args.action}
elif command=="skip-set":
    endpoint="/workouts/"+quote(args.workout_id,safe="")+"/sets/"+quote(args.set_id,safe="")+"/skip";body={"note":args.note}
elif command=="context":endpoint="/delegations/"+args.scope+"/"+quote(args.id,safe="")
elif command=="register-resource":
    endpoint="/resources";body={"title":args.title,"kind":args.kind,"url":args.source_url,"citation":args.citation,"notes":args.notes}
elif command=="link-resource":
    endpoint="/movements/"+quote(args.movement_id,safe="")+"/resources";body={"resource_id":args.resource_id,"note":args.note}
elif command=="demonstration":
    endpoint="/movements/"+quote(args.movement_id,safe="")+"/demonstrations"
    body={"resource_id":args.resource_id,"title":args.title,"kind":args.kind,"url":args.source_url,"start_seconds":args.start,"end_seconds":args.end}
    if args.file:
        f=Path(args.file)
        if not f.is_file() or f.stat().st_size>50*1024*1024:parser.error("Provide an authorized local file under 50 MiB")
        body.update(media_base64=base64.b64encode(f.read_bytes()).decode(),media_name=f.name,media_type=mimetypes.guess_type(f.name)[0])
elif command=="technique":
    endpoint="/movements/"+quote(args.movement_id,safe="")+"/technique";body={"body":args.body,"author":args.author,"resource_id":args.resource_id}
elif command=="inspect":endpoint="/movements/"+quote(args.movement_id,safe="")
elif command=="register-movement":endpoint="/movements";body={"name":args.name,"description":args.description,"anatomy_ids":[]}
elif command=="register-anatomy":endpoint="/anatomy";body={"name":args.name,"id":args.fma,"kind":args.kind,"laterality":args.laterality}
elif command=="propose":
    endpoint="/movements/"+quote(args.movement_id,safe="")+"/associations"
    body={"anatomy_id":args.anatomy_id,"action":args.action,"role":args.role,"phase":args.phase,"explanation":args.explanation,"sources":args.source,"resource_ids":args.resource_id,"author":args.author,"author_kind":"agent"}
else:
    endpoint="/associations/proposals/"+quote(args.proposal_id,safe="")+"/review";body={"decision":args.decision,"reviewer":args.reviewer,"note":args.note}
try:
    req=Request(args.url.rstrip("/")+"/api"+endpoint,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json"} if body is not None else {},method=method)
    with urlopen(req,timeout=15) as f:print(json.dumps(json.load(f),indent=2,ensure_ascii=False))
except HTTPError as e:
    print(f"HTTP {e.code}: {e.read().decode()}",file=sys.stderr);sys.exit(1)
except URLError as e:print(f"Could not reach local app: {e}",file=sys.stderr);sys.exit(1)
