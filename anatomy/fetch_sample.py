"""Obtain the official ZIP members needed for this experiment via HTTP byte ranges.
Uses curl and stdlib only; validates HTTP Content-Range and original ZIP member CRC.
"""
import concurrent.futures, pathlib, re, subprocess, sys, tempfile, zipfile
URL = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/isa_BP3D_4.0_obj_99.zip"
IDS = set("FJ3384 FJ3368 FJ3349 FJ3391 FJ1512 FJ1478 FJ1480 FJ1477 FJ1479 FJ1486 FJ1487".split())
if len(sys.argv) > 2:
    IDS = set(sys.argv[2:])
    if not all(re.fullmatch(r"FJ[0-9]+M?", x) for x in IDS):
        raise SystemExit("Invalid BodyParts3D element ID")
destination = pathlib.Path(sys.argv[1])
destination.parent.mkdir(parents=True, exist_ok=True)
def get_range(spec, path):
    headers=path.with_suffix(".headers")
    subprocess.run(["curl","-fsSL","--retry","2","--max-time","90","--range",spec,"-D",str(headers),"-o",str(path),URL],check=True)
    h=headers.read_text()
    match=re.findall(r"(?im)^content-range:\s*bytes (\d+)-(\d+)/(\d+)",h)
    if not match: raise RuntimeError("Server did not honor HTTP range; use fetch.sh --full")
    a,b,total=map(int,match[-1]); assert path.stat().st_size==b-a+1
    etags=re.findall(r"(?im)^etag:\s*(.+)$",h)
    return a,b,total,etags[-1].strip() if etags else None
with tempfile.TemporaryDirectory(dir=destination.parent) as td:
    td=pathlib.Path(td)
    tail=td/"tail.bin"; a,b,total,etag=get_range("-250000",tail)
    assert b==total-1
    sparse=td/"sparse.zip"
    with sparse.open("wb") as f:
        f.truncate(total);f.seek(a);f.write(tail.read_bytes())
    with zipfile.ZipFile(sparse) as z:
        entries=sorted(z.infolist(),key=lambda i:i.header_offset)
        selected=[(x,entries[i+1].header_offset if i+1<len(entries) else z.start_dir) for i,x in enumerate(entries) if pathlib.PurePosixPath(x.filename).stem in IDS and x.filename.endswith(".obj")]
    assert len(selected)==len(IDS),[x.filename for x,_ in selected]
    def obtain(pair):
        x,end=pair; path=td/(pathlib.PurePosixPath(x.filename).stem+".bin")
        ra,rb,rt,re=get_range(f"{x.header_offset}-{end-1}",path)
        assert (ra,rb,rt)==(x.header_offset,end-1,total)
        assert not etag or re==etag,"Archive changed during download"
        return ra,path.read_bytes()
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool, sparse.open("r+b") as f:
        for offset,data in pool.map(obtain,selected): f.seek(offset);f.write(data)
    subset=td/"subset.zip"
    with zipfile.ZipFile(sparse) as source,zipfile.ZipFile(subset,"w",zipfile.ZIP_DEFLATED) as target:
        for x,_ in selected: target.writestr(x.filename,source.read(x)) # checks original CRC
    with zipfile.ZipFile(subset) as z: assert z.testzip() is None
    subset.replace(destination)
print(f"Downloaded {len(IDS)} original OBJ members to {destination}")
