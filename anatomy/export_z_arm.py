"""Selective comparison export; Z-Anatomy license applies, not BodyParts3D CC BY."""
import bpy, sys, pathlib
source, output=sys.argv[sys.argv.index('--')+1:]
names=['Scapula.r','Humerus.r','Radius.r','Ulna.r','Short head of biceps brachii.r','Long head of biceps brachii.r','Medial head of triceps brachii.r','Lateral head of triceps brachii.r','Long head of triceps brachii.r','Brachialis muscle.r','Brachioradialis muscle.r']
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
with bpy.data.libraries.load(source,link=False) as (src,dst):
 assert set(names)<=set(src.objects)
 dst.objects=names
for obj in dst.objects:
 bpy.context.collection.objects.link(obj)
 bpy.context.view_layer.update()
 assert obj.type=='MESH'
 world=obj.matrix_world.copy()
 new=bpy.data.objects.new(obj.name+'.export',obj.data.copy())
 new.matrix_world=world
 bpy.context.collection.objects.link(new)
 new["source_name"]=obj.name
 bpy.context.collection.objects.unlink(obj)
 bpy.context.view_layer.update()
 new.select_set(True)
bpy.ops.export_scene.gltf(filepath=output,export_format='GLB',use_selection=True,export_extras=True)
print('Z_COMPARE_DONE')
