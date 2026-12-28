"""Additive, exact-identity BodyParts3D geometry acquisition.

The agent reads the registered identity via the local API. This module never opens
the database. Builds are staged, verified, and activated only on a new launch.
"""
import csv
from contextlib import contextmanager
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST"
METADATA = ("isa_parts_list_e.txt", "isa_element_parts.txt", "isa_inclusion_relation_list.txt")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def metadata(raw):
    raw.mkdir(exist_ok=True)
    for name in METADATA:
        path = raw / name
        if not path.is_file():
            temp = path.with_suffix(".part")
            subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "90",
                            "-o", str(temp), f"{BASE}/{name}"], check=True)
            temp.replace(path)
    return rows(raw / METADATA[0]), rows(raw / METADATA[1])


def resolve(record, catalog, mapping):
    """Only a unique exact ID-to-element catalog match may be rendered."""
    fid = record["id"]
    if not re.fullmatch(r"FMA[0-9]+", fid):
        raise ValueError("Geometry acquisition requires an exact FMA ID")
    cats = [r for r in catalog if r["concept id"] == fid]
    mapped = [r for r in mapping if r["concept id"] == fid]
    if len(cats) != 1 or len(mapped) != 1:
        # Name matches are discovery hints, not ontology relationships or geometry.
        name = record["name"].casefold()
        hints = [{"id": r["concept id"], "name": r["en"]}
                 for r in catalog if name in r["en"].casefold()
                 and r["concept id"] != fid]
        return {"status": "unavailable" if not cats or not mapped else "ambiguous",
                "id": fid, "catalog_matches": len(cats), "element_matches": len(mapped),
                "name_match_candidates": hints,
                "message": "No unique exact geometry; no anatomy or model was changed."}
    cat, row = cats[0], mapped[0]
    name = cat["en"]
    if name.casefold() != record["name"].casefold() or row["name"] != name:
        raise ValueError(f"Registered name disagrees with source catalog: {name!r}; inspect identity before acquisition")
    if record["kind"] not in ("muscle", "bone"):
        raise ValueError("Current renderer supports muscle and bone acquisition")
    laterality = record["laterality"]
    if laterality not in ("right", "left", "midline", "bilateral", "unspecified"):
        raise ValueError("Unsupported laterality")
    for side in ("right", "left"):
        if re.search(r"\b"+side+r"\b", name, re.I) and laterality != side:
            raise ValueError("Registered laterality disagrees with source catalog")
    element = row["element file id"]
    if not re.fullmatch(r"FJ[0-9]+M?", element):
        raise ValueError("Invalid official source element ID")
    return {"status": "exact", "id": fid, "name": name, "kind": record["kind"],
            "laterality": laterality, "group_id": None, "element_id": element,
            "representation_id": cat["representation id"]}


@contextmanager
def locked(root):
    with (root / ".geometry.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def verify(directory):
    subprocess.run([sys.executable, str(ROOT / "verify_glb.py"), str(directory)],
                   check=True, stdout=sys.stderr)


def manifest(directory):
    return json.loads((directory / "manifest.json").read_text())


def build_archive(raw, wanted, target, temp):
    # Prefer validated cached original members; fetch only missing ones.
    sources = [raw / "isa_BP3D_4.0_obj_99.zip", raw / "geometry-cache.zip", raw / "sample.zip"]
    found = {}
    for path in sources:
        if not path.is_file():
            continue
        with zipfile.ZipFile(path) as z:
            for member in z.namelist():
                p = Path(member)
                if p.suffix == ".obj" and p.stem in wanted:
                    if p.stem in found:
                        original, original_member = found[p.stem]
                        with zipfile.ZipFile(original) as source:
                            if source.read(original_member) != z.read(member):
                                raise RuntimeError(f"Source cache mismatch for {p.stem}")
                    else:
                        found[p.stem] = (path, member)
    missing = wanted - found.keys()
    if missing:
        downloaded = temp / "download.zip"
        subprocess.run([sys.executable, str(ROOT / "fetch_sample.py"), str(downloaded),
                        *sorted(missing)], check=True, stdout=sys.stderr)
        with zipfile.ZipFile(downloaded) as z:
            for member in z.namelist():
                if Path(member).stem in missing:
                    found[Path(member).stem] = (downloaded, member)
    if set(found) != wanted:
        raise RuntimeError("Missing exact source OBJ members")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for element, (path, member) in sorted(found.items()):
            with zipfile.ZipFile(path) as z:
                out.writestr(element + ".obj", z.read(member))
    with zipfile.ZipFile(target) as z:
        if z.testzip() is not None:
            raise RuntimeError("Source cache failed ZIP CRC verification")


def stage(record, root=ROOT):
    raw, active, pending = (root / n for n in ("raw", "generated", "generated.pending"))
    with locked(root):
        if not (active / "manifest.json").is_file():
            raise RuntimeError("Generate the initial assets with anatomy/fetch.sh first")
        catalog, mapping = metadata(raw)
        match = resolve(record, catalog, mapping)
        if match["status"] != "exact":
            return match
        base_hash = digest(active / "manifest.json")
        current = pending if pending.exists() else active
        if current == pending and (pending / ".base_sha256").read_text().strip() != base_hash:
            raise RuntimeError("Staged geometry is stale; inspect before rebuilding")
        old = manifest(current)
        existing = next((p for p in old["parts"] if p["id"] == match["id"]), None)
        if existing:
            if any(existing[k] != match[k] for k in ("element_id", "representation_id", "laterality", "kind")):
                raise RuntimeError("Existing geometry differs from the exact registered identity")
            verify(current)
            return {"status": "already_staged" if current == pending else "already_available",
                    "id": match["id"], "element_id": match["element_id"]}
        verify(current)
        for name in METADATA[:2]:
            if old["inputs"].get(name) != digest(raw / name):
                raise RuntimeError(f"Cached source metadata changed: {name}")
        selection = old["parts"] + [match]
        if len({p["element_id"] for p in selection}) != len(selection):
            raise RuntimeError("A source element cannot represent multiple anatomical identities")
        # Re-resolve every selected identity against the same catalog. Never drop
        # an existing part, switch its source element, or relabel related anatomy.
        for part in selection:
            check = resolve(part, catalog, mapping)
            if check["status"] != "exact" or check["element_id"] != part["element_id"] or check["representation_id"] != part["representation_id"]:
                raise RuntimeError(f"Source catalog drift for {part['id']}; refusing to replace geometry")
        with tempfile.TemporaryDirectory(prefix=".geometry-", dir=root) as td:
            temp = Path(td)
            archive = temp / "geometry-cache.zip"
            build_archive(raw, {p["element_id"] for p in selection}, archive, temp)
            config = temp / "selection.json"
            config.write_text(json.dumps(selection))
            output = temp / "model"
            subprocess.run(["blender", "-b", "--factory-startup", "--disable-autoexec",
                            "--python-exit-code", "1", "-P", str(ROOT / "build_arm.py"),
                            "--", str(raw), str(output), str(archive), str(config)],
                           check=True, stdout=sys.stderr)
            verify(output)
            new = manifest(output)
            by_id = {p["id"]: p for p in new["parts"]}
            if set(by_id) != {p["id"] for p in selection}:
                raise RuntimeError("Generated identity set changed")
            for part in old["parts"]:
                if by_id[part["id"]] != part:
                    raise RuntimeError(f"Existing geometry/provenance changed for {part['id']}")
            # All old individual GLBs stay byte-for-byte intact.
            for part in old["parts"]:
                shutil.copy2(current / part["asset"], output / part["asset"])
            verify(output)
            (output / ".base_sha256").write_text(base_hash + "\n")
            archive.replace(raw / "geometry-cache.zip")
            # Keep prior staged model on any publication error.
            previous = temp / "prior"
            if pending.exists():
                pending.rename(previous)
            try:
                output.rename(pending)
            except BaseException:
                if previous.exists():
                    previous.rename(pending)
                raise
            return {"status": "staged", "id": match["id"], "element_id": match["element_id"],
                    "parts": len(new["parts"]), "message": "Restart ./launch.sh to activate verified geometry."}


def activate(root=ROOT):
    active, pending, previous = (root / n for n in ("generated", "generated.pending", "generated.previous"))
    with locked(root):
        # Refuse activation while an old process may be serving the active files.
        with socket.socket() as sock:
            sock.settimeout(.2)
            if sock.connect_ex(("127.0.0.1", 8765)) == 0:
                raise RuntimeError("Stop the running physiology app before launching again")
        if not active.exists() and previous.exists():
            previous.rename(active)
        if not pending.exists():
            return
        if not active.exists():
            raise RuntimeError("No active model to expand; restore the previous model first")
        if (pending / ".base_sha256").read_text().strip() != digest(active / "manifest.json"):
            raise RuntimeError("Staged geometry does not match the active model; refusing activation")
        verify(pending)
        if previous.exists():
            shutil.rmtree(previous)
        active.rename(previous)
        try:
            pending.rename(active)
        except BaseException:
            previous.rename(active)
            raise
        print("Activated verified additive anatomy model; previous model retained.", file=sys.stderr)


if __name__ == "__main__":
    if sys.argv[1:] != ["activate"]:
        raise SystemExit("Use agent.py acquire-geometry FMA_ID; launch.sh activates staged assets.")
    activate()
