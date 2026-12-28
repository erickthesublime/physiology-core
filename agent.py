#!/usr/bin/env python3
"""Read and contribute to the local physiology API, never the SQLite file."""
import argparse
import json
import sys
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--url",default="http://127.0.0.1:8765",help="Local running app")
sub=parser.add_subparsers(dest="command",required=True)
sub.add_parser("movements")
sub.add_parser("anatomy")
d=sub.add_parser("inspect");d.add_argument("movement_id")
m=sub.add_parser("register-movement");m.add_argument("name");m.add_argument("--description",default="")
a=sub.add_parser("register-anatomy");a.add_argument("name");a.add_argument("--fma");a.add_argument("--kind",default="muscle");a.add_argument("--laterality",default="unspecified")
p=sub.add_parser("propose");p.add_argument("movement_id");p.add_argument("anatomy_id");p.add_argument("--action",choices=["associate","remove"],default="associate");p.add_argument("--role",default="");p.add_argument("--phase",default="");p.add_argument("--explanation",default="");p.add_argument("--source",action="append",default=[]);p.add_argument("--author",required=True)
r=sub.add_parser("review");r.add_argument("proposal_id");r.add_argument("decision",choices=["accept","reject"]);r.add_argument("--reviewer",required=True);r.add_argument("--note",default="")
args=parser.parse_args()
from urllib.parse import urlsplit,quote
url=urlsplit(args.url)
if url.scheme!="http" or url.hostname not in ("localhost","127.0.0.1") or url.username or url.password or url.path not in ("","/") or url.query or url.fragment:parser.error("Use the local http://127.0.0.1 or localhost application URL")
command=args.command;body=None
if command in ("movements","anatomy"): endpoint="/"+command
elif command=="inspect":endpoint="/movements/"+quote(args.movement_id,safe="")
elif command=="register-movement":endpoint="/movements";body={"name":args.name,"description":args.description,"anatomy_ids":[]}
elif command=="register-anatomy":endpoint="/anatomy";body={"name":args.name,"id":args.fma,"kind":args.kind,"laterality":args.laterality}
elif command=="propose":
    endpoint="/movements/"+quote(args.movement_id,safe="")+"/associations"
    body={"anatomy_id":args.anatomy_id,"action":args.action,"role":args.role,"phase":args.phase,"explanation":args.explanation,"sources":args.source,"author":args.author,"author_kind":"agent"}
else:
    endpoint="/associations/proposals/"+quote(args.proposal_id,safe="")+"/review";body={"decision":args.decision,"reviewer":args.reviewer,"note":args.note}
try:
    req=Request(args.url.rstrip("/")+"/api"+endpoint,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json"} if body is not None else {})
    with urlopen(req,timeout=15) as f:print(json.dumps(json.load(f),indent=2,ensure_ascii=False))
except HTTPError as e:
    print(f"HTTP {e.code}: {e.read().decode()}",file=sys.stderr);sys.exit(1)
except URLError as e:print(f"Could not reach local app: {e}",file=sys.stderr);sys.exit(1)
