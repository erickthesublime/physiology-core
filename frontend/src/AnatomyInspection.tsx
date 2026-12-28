import type {Anatomy, Association} from './types'

// The registry gets group_id from the imported model manifest. Group membership
// is a relation between different identities, never an alias or a mesh fallback.
function relatedModelParts(record: Anatomy, registry: Anatomy[]) {
 return record.group_id
  ? registry.filter(a=>a.id!==record.id&&a.has_geometry&&a.group_id===record.group_id)
  : []
}

export function AssociationIdentity({association, registry, selected, onInspect}:{
 association: Association; registry: Anatomy[]; selected: string|null; onInspect:(id:string)=>void
}){
 const record=registry.find(a=>a.id===association.anatomy_id)
 const name=record?.name??association.anatomy_name
 return <div className="association-identity" data-anatomy-id={association.anatomy_id}>
  <button type="button" className="association-inspect" aria-label={'Inspect anatomy: '+name+' ('+association.anatomy_id+')'} aria-pressed={selected===association.anatomy_id} onClick={()=>onInspect(association.anatomy_id)}>
   <strong>{name}</strong><span>Inspect ↗</span>
  </button>
  <small className="association-meta">{association.anatomy_id}{record?' · '+record.laterality+' · '+record.kind:''}</small>
  <small className={record?.has_geometry?'geometry-exact':'geometry-unavailable'}>{record?(record.has_geometry?'Exact geometry available':'No exact geometry available'):'Anatomical registry entry unavailable'}</small>
 </div>
}

export function AnatomyInspection({selected, registry, hidden, onInspect}:{
 selected: string|null; registry: Anatomy[]; hidden:Set<string>; onInspect:(id:string)=>void
}){
 if(!selected)return <div className="anatomy-inspection" aria-label="Inspected anatomy"><small>Select an anatomical structure to inspect its identity and geometry.</small></div>
 const record=registry.find(a=>a.id===selected)
 if(!record)return <div className="anatomy-inspection" aria-label="Inspected anatomy" data-anatomy-id={selected}><strong>{selected}</strong><small>Registry entry unavailable. No geometry selected.</small></div>
 const related=relatedModelParts(record,registry)
 return <div className="anatomy-inspection" aria-label="Inspected anatomy" data-anatomy-id={record.id}>
  <div className="inspection-heading">
   <div><strong>{record.name}</strong><small>{record.id} · {record.laterality} · {record.kind}</small></div>
   <span className={record.has_geometry?'geometry-exact':'geometry-unavailable'}>{record.has_geometry?(hidden.has(record.id)?'Exact geometry · hidden':'Exact geometry available'):'No exact geometry available'}</span>
  </div>
  {!record.has_geometry&&<small>No mesh is highlighted for this identity. {related.length===0?'No related geometry has been established in the registry.':''}</small>}
  {related.length>0&&<div className="related-model-parts">
   <small>Related model parts · same imported group, different identities</small>
   <div className="related-buttons">{related.map(a=><button key={a.id} type="button" title={a.id+' · '+a.laterality} aria-label={'Inspect related anatomy: '+a.name+' ('+a.id+')'} onClick={()=>onInspect(a.id)}>{a.name}</button>)}</div>
  </div>}
 </div>
}
