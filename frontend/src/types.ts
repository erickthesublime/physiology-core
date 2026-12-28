export type Anatomy = {id:string;name:string;kind:string;laterality:string;element_id:string;representation_id:string;group_id:string|null;has_geometry:number}
export type Note = {id:string;anatomy_id:string;body:string;created_at:string}
export type Movement = {id:string;name:string;description:string;anatomy_ids:string[];created_at:string}
export type Execution = {id:string;movement_id:string;movement_name:string;performed_at:string;resistance:number|null;unit:'lb'|'kg';repetitions:number;notes:string;anatomy_ids:string[];association_basis?:'recorded'|'current';workout_id:string|null;planned_set_id:string|null}
export type Detail = {anatomy:Anatomy;notes:Note[];movements:Movement[];executions:Execution[];workouts:Workout[]}
export async function api<T>(path:string, method='GET', data?:unknown, signal?:AbortSignal):Promise<T>{
 const res=await fetch('/api'+path,{method,signal,headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)})
 if(!res.ok){const p=await res.json().catch(()=>({detail:res.statusText}));throw new Error(typeof p.detail==='string'?p.detail:JSON.stringify(p.detail))}
 return res.json()
}
export const message=(e:unknown)=>e instanceof Error?e.message:String(e)
export type Magnitude={resistance:number|null;unit:'lb'|'kg';repetitions:number;repetitions_max:number|null;superset_group:string|null}
export const amount=(s:{resistance:number|null;unit:string;repetitions:number;repetitions_max?:number|null})=> (s.resistance===null?'Unspecified resistance':s.resistance+' '+s.unit)+' × '+s.repetitions+(s.repetitions_max!=null?'–'+s.repetitions_max:'')+' reps'
export const optionalNumber=(v:string)=>v.trim()===''?null:Number(v)
export type PlannedSet=Magnitude & {id:string;workout_id:string;movement_id:string;movement_name:string;position:number;skipped_at:string|null;skip_note:string|null;execution_id:string|null}
export type Workout={id:string;prescription_id:string;program_id:string|null;program_day_id:string|null;program_day_label:string|null;program_day_position:number|null;name:string;scheduled_at:string;status:'planned'|'active'|'completed';revision:number;sets:PlannedSet[];executions:Execution[];started_at:string|null;completed_at:string|null}
export type AssociationRevision={id:string;action:'associate'|'remove';status:'proposed'|'accepted'|'rejected';role:string;phase:string;explanation:string;sources:string[];resource_ids?:string[];resource_refs?:{id:string;title:string;url:string|null;citation:string}[];author:string;author_kind:string;verification:string;created_at:string;review_note:string;proposal_id:string|null;pending:boolean}
export type Association={id:string;anatomy_id:string;anatomy_name:string;active:AssociationRevision|null;history:AssociationRevision[]}
export type MovementDetail={movement:Movement;associations:Association[];executions:Execution[];workouts:Workout[]}
