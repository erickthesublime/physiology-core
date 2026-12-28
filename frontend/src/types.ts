export type Anatomy = {id:string;name:string;kind:string;laterality:string;element_id:string;representation_id:string;group_id:string|null}
export type Note = {id:string;anatomy_id:string;body:string;created_at:string}
export type Movement = {id:string;name:string;description:string;anatomy_ids:string[];created_at:string}
export type Execution = {id:string;movement_id:string;movement_name:string;performed_at:string;resistance:number;unit:'lb'|'kg';repetitions:number;notes:string;anatomy_ids:string[]}
export type Detail = {anatomy:Anatomy;notes:Note[];movements:Movement[];executions:Execution[]}
export async function api<T>(path:string, method='GET', data?:unknown, signal?:AbortSignal):Promise<T>{
 const res=await fetch('/api'+path,{method,signal,headers:data===undefined?{}:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)})
 if(!res.ok){const p=await res.json().catch(()=>({detail:res.statusText}));throw new Error(typeof p.detail==='string'?p.detail:JSON.stringify(p.detail))}
 return res.json()
}
export const message=(e:unknown)=>e instanceof Error?e.message:String(e)
