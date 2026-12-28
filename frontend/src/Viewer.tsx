import {useEffect,useRef,useState} from 'react'
import * as THREE from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'

type Props={selected:string|null;hidden:Set<string>;isolated:string|null;onSelect:(id:string)=>void;reset:number}
type MeshRecord={mesh:THREE.Mesh;id:string;materials:THREE.Material[]}
export default function Viewer({selected,hidden,isolated,onSelect,reset}:Props){
 const mount=useRef<HTMLDivElement>(null), graph=useRef<MeshRecord[]>([]), latest=useRef({selected,hidden,isolated,onSelect})
 const frame=useRef<()=>void>(()=>{});const [status,setStatus]=useState('Loading anatomical geometry…')
 latest.current={selected,hidden,isolated,onSelect}
 const appearance=()=>{
  for(const {mesh,id,materials} of graph.current){
   const s=latest.current
   mesh.visible=!s.hidden.has(id)&&(!s.isolated||s.isolated===id)
   for(const m of materials) if(m instanceof THREE.MeshStandardMaterial){
    m.emissive.set(id===s.selected?'#e6a445':'#000000')
    m.emissiveIntensity=id===s.selected?0.65:0
   }
  }
 }
 useEffect(()=>{appearance()},[selected,hidden,isolated])
 useEffect(()=>{frame.current()},[reset])
 useEffect(()=>{
  const area=mount.current!; let disposed=false, raf=0; let model:THREE.Object3D|undefined
  let renderer:THREE.WebGLRenderer
  try{renderer=new THREE.WebGLRenderer({antialias:true})}catch(e){setStatus('WebGL is unavailable. Anatomical records can still be opened from the list.');return}
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));renderer.setClearColor(0x101b24);renderer.outputColorSpace=THREE.SRGBColorSpace
  area.appendChild(renderer.domElement)
  const scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera(40,1,0.001,100)
  camera.position.set(1,1.2,2)
  scene.add(new THREE.HemisphereLight(0xe8f3ff,0x53606b,2.2))
  const light=new THREE.DirectionalLight(0xfff3e3,2.7);light.position.set(1,2,3);scene.add(light)
  const fill=new THREE.DirectionalLight(0x9ccaff,1.5);fill.position.set(-2,1,-2);scene.add(fill)
  const controls=new OrbitControls(camera,renderer.domElement);controls.enableDamping=true
  let bounds:THREE.Box3|undefined
  frame.current=()=>{
   if(!bounds)return
   const center=bounds.getCenter(new THREE.Vector3()),size=bounds.getSize(new THREE.Vector3())
   const radius=Math.max(size.length()/2,.01), v=THREE.MathUtils.degToRad(camera.fov/2)
   const limit=Math.atan(Math.tan(v)*Math.min(camera.aspect,1))
   const distance=radius/Math.sin(limit)*1.1
   controls.target.copy(center);camera.position.copy(center).add(new THREE.Vector3(.45,.1,1).normalize().multiplyScalar(distance))
   camera.near=Math.max(.0001,radius/100);camera.far=Math.max(10,distance*20);camera.updateProjectionMatrix();controls.update()
  }
  const resize=()=>{const w=area.clientWidth,h=area.clientHeight;if(!w||!h)return;renderer.setSize(w,h);camera.aspect=w/h;camera.updateProjectionMatrix()}
  const observer=new ResizeObserver(resize);observer.observe(area);resize()
  const raycaster=new THREE.Raycaster(),pointer=new THREE.Vector2();let down:{x:number;y:number;button:number;id:number}|null=null
  const start=(e:PointerEvent)=>{down={x:e.clientX,y:e.clientY,button:e.button,id:e.pointerId}}
  const end=(e:PointerEvent)=>{
   if(!down||down.button!==0||down.id!==e.pointerId||Math.hypot(e.clientX-down.x,e.clientY-down.y)>5){down=null;return}down=null
   const rect=renderer.domElement.getBoundingClientRect();pointer.set((e.clientX-rect.left)/rect.width*2-1,-(e.clientY-rect.top)/rect.height*2+1)
   raycaster.setFromCamera(pointer,camera)
   const mesh=raycaster.intersectObjects(graph.current.filter(r=>r.mesh.visible).map(r=>r.mesh),false)[0]?.object
   const hit=graph.current.find(r=>r.mesh===mesh);if(hit)latest.current.onSelect(hit.id)
  }
  const cancel=()=>{down=null}
  renderer.domElement.addEventListener('pointerdown',start);renderer.domElement.addEventListener('pointerup',end);renderer.domElement.addEventListener('pointercancel',cancel)
  const release=(object:THREE.Object3D)=>object.traverse(o=>{if(o instanceof THREE.Mesh){o.geometry.dispose();for(const mat of Array.isArray(o.material)?o.material:[o.material])mat.dispose()}})
  new GLTFLoader().load('/models/right_upper_limb.glb',gltf=>{
   if(disposed){release(gltf.scene);return}
   model=gltf.scene
   const originalMaterials=new Set<THREE.Material>()
   model.traverse(o=>{
    if(!(o instanceof THREE.Mesh))return
    let node:THREE.Object3D|null=o,id:string|undefined
    while(node){if(typeof node.userData.anatomy_id==='string'){id=node.userData.anatomy_id;break}node=node.parent}
    if(!id)return
    const originals=Array.isArray(o.material)?o.material:[o.material];originals.forEach(m=>originalMaterials.add(m))
    const materials=originals.map(m=>m.clone());o.material=Array.isArray(o.material)?materials:materials[0]
    graph.current.push({mesh:o,id,materials})
   })
   originalMaterials.forEach(m=>m.dispose())
   scene.add(model);bounds=new THREE.Box3().setFromObject(model);resize();frame.current();appearance()
   setStatus(graph.current.length?'':'No identified anatomical meshes found.')
  },undefined,e=>{if(!disposed)setStatus('Unable to load the GLB. Run anatomy/fetch.sh and restart. '+String(e))})
  const animate=()=>{raf=requestAnimationFrame(animate);if(area.clientWidth&&area.clientHeight){controls.update();renderer.render(scene,camera)}};animate()
  return()=>{disposed=true;cancelAnimationFrame(raf);observer.disconnect();controls.dispose();renderer.domElement.removeEventListener('pointerdown',start);renderer.domElement.removeEventListener('pointerup',end);renderer.domElement.removeEventListener('pointercancel',cancel);if(model)release(model);graph.current=[];renderer.dispose();renderer.domElement.remove();frame.current=()=>{}}
 },[])
 return <div className="viewport" aria-label="Interactive anatomical geometry"><div className="canvas-host" ref={mount}/>{status&&<div className="viewer-status" role="status">{status}</div>}</div>
}
