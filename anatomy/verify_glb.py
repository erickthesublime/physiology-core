"""Verify GLB node identities and metre-scale alignment against Blender bounds."""
import json, math, pathlib, struct, sys
root=pathlib.Path(sys.argv[1]); m=json.loads((root/'manifest.json').read_text())
def read_glb(path):
    b=path.read_bytes(); magic,ver,total,n,kind=struct.unpack_from('<4sIIII',b)
    assert magic==b'glTF' and ver==2 and total==len(b) and kind==0x4e4f534a,path
    return json.loads(b[20:20+n])
def check(path,parts):
    doc=read_glb(path)
    mesh_nodes=[x for x in doc['nodes'] if 'mesh' in x]
    nodes={x.get('extras',{}).get('anatomy_id'):x for x in mesh_nodes}
    assert len(nodes)==len(mesh_nodes), ('Duplicate anatomy mesh',path)
    assert set(nodes)=={p['id'] for p in parts},(path,nodes.keys())
    for p in parts:
        node=nodes[p['id']]
        assert node['name']==p['id'] and node['extras']['source_element_id']==p['element_id']
        # Export may put axis conversion into a node transform or bake it into vertex attributes.
        # Our test requires positions baked into mesh and identity mesh-node transform.
        assert node.get('translation',[0,0,0])==[0,0,0],node
        assert node.get('scale',[1,1,1])==[1,1,1],node
        assert node.get('rotation',[0,0,0,1])==[0,0,0,1],node
        primitives=doc['meshes'][node['mesh']]['primitives']
        a=[doc['accessors'][x['attributes']['POSITION']] for x in primitives]
        lo=[min(x['min'][i] for x in a) for i in range(3)]
        hi=[max(x['max'][i] for x in a) for i in range(3)]
        b,c=p['bounds_blender_m']; expected=[[b[0],b[2],-c[1]],[c[0],c[2],-b[1]]]
        assert all(math.isclose(x,y,abs_tol=1e-5) for x,y in zip(lo+hi,sum(expected,[]))),(p['id'],lo,hi,expected)
    print('PASS',path,len(parts),'independent nodes')
check(root/'right_upper_limb.glb',m['parts'])
for p in m['parts']: check(root/p['asset'],[p])
