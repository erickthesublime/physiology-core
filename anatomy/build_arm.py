"""Run with Blender 4.x: blender -b --factory-startup --disable-autoexec -P build_arm.py -- RAW_DIR OUTPUT_DIR"""
import bpy, csv, hashlib, json, math, pathlib, re, sys, tempfile, zipfile
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index("--")+1:]
RAW, OUT = map(pathlib.Path, args[:2])
OUT.mkdir(parents=True, exist_ok=True)
DEFAULT_PARTS = {
    "FMA13395": ("right scapula", "bone", None),
    "FMA23130": ("right humerus", "bone", None),
    "FMA23464": ("right radius", "bone", None),
    "FMA23467": ("right ulna", "bone", None),
    "FMA37684": ("short head of right biceps brachii", "muscle", "right-biceps-brachii"),
    "FMA37686": ("long head of right biceps brachii", "muscle", "right-biceps-brachii"),
    "FMA37695": ("medial head of right triceps brachii", "muscle", "right-triceps-brachii"),
    "FMA37697": ("lateral head of right triceps brachii", "muscle", "right-triceps-brachii"),
    "FMA37699": ("long head of right triceps brachii", "muscle", "right-triceps-brachii"),
    "FMA37668": ("right brachialis", "muscle", None),
    "FMA38486": ("right brachioradialis", "muscle", None),
}
PARTS = ([{"id": fid, "name": label, "kind": kind, "laterality": "right", "group_id": group}
          for fid, (label, kind, group) in DEFAULT_PARTS.items()]
         if len(args) < 4 else json.loads(pathlib.Path(args[3]).read_text()))
assert PARTS and len({p["id"] for p in PARTS}) == len(PARTS)
ARCHIVE = pathlib.Path(args[2]) if len(args)>2 else RAW / "isa_BP3D_4.0_obj_99.zip"
MAPPING = RAW / "isa_element_parts.txt"
CATALOG = RAW / "isa_parts_list_e.txt"
def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()
def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f: return list(csv.DictReader(f, delimiter="\t"))
mapping = rows(MAPPING)
catalog = {r["concept id"]: r for r in rows(CATALOG)}
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
def mat(name, color):
    m = bpy.data.materials.new(name); m.diffuse_color = color; m.use_nodes = True
    m.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = color
    return m
materials = {"bone": mat("Bone", (.83,.80,.68,1)), "muscle": mat("Muscle", (.55,.085,.065,1))}
# Source coordinates assumed mm, Z-up; import as-is and uniformly convert to metres.
# glTF exporter converts Blender Z-up to glTF Y-up: (x,y,z) -> (x,z,-y).
def bounds(obj):
    xyz = [obj.matrix_world @ Vector(v) for v in obj.bound_box]
    return [[min(v[i] for v in xyz) for i in range(3)], [max(v[i] for v in xyz) for i in range(3)]]
parts = []
source_members = {}
archive_count = 0
with zipfile.ZipFile(ARCHIVE) as z, tempfile.TemporaryDirectory() as td:
    members = {pathlib.PurePosixPath(n).name: n for n in z.namelist() if n.lower().endswith(".obj")}
    archive_count = len(members)
    for spec in PARTS:
        fid, label, kind, group, laterality = (spec[k] for k in ("id","name","kind","group_id","laterality"))
        assert kind in materials
        matches = [r for r in mapping if r["concept id"] == fid]
        assert len(matches)==1 and matches[0]["name"] == label, (fid,matches)
        assert catalog[fid]["en"] == label
        mesh_id = matches[0]["element file id"]
        filename = mesh_id+".obj"
        source = z.read(members[filename])
        header = dict(re.findall(rb"^# (File ID|Representation ID|Concept ID|Compatibility version) : ([^\r\n]+)", source[:4096], re.M))
        assert header.get(b"File ID") == mesh_id.encode() and header.get(b"Compatibility version") == b"4.0", (fid, mesh_id, header)
        assert header.get(b"Concept ID") == fid.encode() and header.get(b"Representation ID") == catalog[fid]["representation id"].encode(), (fid, mesh_id, header)
        assert mesh_id not in source_members, ("Source element already assigned", mesh_id)
        source_members[mesh_id] = {"concept_id": fid, "representation_id": catalog[fid]["representation id"],
                                   "sha256": hashlib.sha256(source).hexdigest(), "crc32": format(z.getinfo(members[filename]).CRC, "08x")}
        path = pathlib.Path(td)/filename; path.write_bytes(source)
        bpy.ops.object.select_all(action="DESELECT")
        before = set(bpy.data.objects)
        bpy.ops.wm.obj_import(filepath=str(path), forward_axis="Y", up_axis="Z")
        imported = list(set(bpy.data.objects)-before)
        assert len(imported)==1 and imported[0].type=="MESH", (fid, imported)
        obj=imported[0]; obj.name=fid; obj.data.name=mesh_id
        # Bake source transform into mesh then scale uniformly, never center individual parts.
        obj.data.transform(Matrix.Scale(.001,4) @ obj.matrix_world); obj.matrix_world=Matrix.Identity(4)
        obj.data.materials.clear(); obj.data.materials.append(materials[kind])
        for p in obj.data.polygons: p.use_smooth=True
        obj["anatomy_id"]=fid; obj["source_element_id"]=mesh_id; obj["label"]=label
        if group: obj["group_id"]=group
        bpy.context.view_layer.update()
        b=bounds(obj); assert all(math.isfinite(a) for point in b for a in point)
        raw_vertices = [tuple(map(float,line.split()[1:4])) for line in source.decode("utf-8").splitlines() if line.startswith("v ")]
        expected = [[min(v[i] for v in raw_vertices)*.001 for i in range(3)], [max(v[i] for v in raw_vertices)*.001 for i in range(3)]]
        assert all(math.isclose(x,y,abs_tol=1e-5) for x,y in zip(sum(b,[]),sum(expected,[]))), (fid,b,expected)
        # Structures near the sagittal midplane may cross X=0.
        # Validate bounding-box midpoint rather than every vertex.
        midpoint_x = (b[0][0] + b[1][0]) / 2
        if laterality == "right":
            assert midpoint_x < 0, ("Right-side bounds midpoint must have negative X",fid,b)
        elif laterality == "left":
            assert midpoint_x > 0, ("Left-side bounds midpoint must have positive X",fid,b)
        part={"id":fid,"name":label,"laterality":laterality,"kind":kind,"group_id":group,
              "representation_id":catalog[fid]["representation id"],"element_id":mesh_id,
              "source_sha256":hashlib.sha256(source).hexdigest(),"vertices":len(obj.data.vertices),
              "faces":len(obj.data.polygons),"bounds_blender_m":b,"asset":f"parts/{fid}.glb"}
        assert part["vertices"]>0 and part["faces"]>0
        parts.append(part)
        (OUT/"parts").mkdir(exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(OUT/part["asset"]),export_format="GLB",use_selection=True,export_extras=True,export_yup=True)
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=str(OUT/"right_upper_limb.glb"),export_format="GLB",use_selection=True,export_extras=True,export_yup=True)
manifest={"dataset":"BodyParts3D 4.0, IS-A, 99% polygon reduction",
 "source_url":"https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html",
 "license_url":"https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html",
 "attribution":"BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International",
 "changes":f"Selected {len(parts)} meshes, converted mm/Z-up to m/Y-up, added display materials and identifying metadata.",
 "inputs":{p.name:sha(p) for p in (ARCHIVE,MAPPING,CATALOG)},
 "archive_obj_count":archive_count, "archive_scope":"full" if archive_count==2234 else "sample/subset",
 "frame":{"source_assumption":"mm, Z-up","gltf_transform":"(x,y,z) -> (0.001*x,0.001*z,-0.001*y)","individual_centering":False},
 "groups":[{"id":"right-biceps-brachii","name":"Right biceps brachii"},{"id":"right-triceps-brachii","name":"Right triceps brachii"}],
 "source_members":source_members, "parts":parts}
(OUT/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
print("RESULT",json.dumps(parts))
