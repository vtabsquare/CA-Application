"use client";
import { useState } from "react";
import { CheckCircle2, Sparkles } from "lucide-react";
import { Button } from "./ui";
import { Row, inr2, useApi, useCan, useLookups } from "@/lib/api";

/** Canonical client info is fetched by ID on demand, never copied to local storage. */
export function ClientDefaults({ client, values, set, mode, applyInvoice }: {
  client?:string; values:Row; set:(k:string,v:unknown)=>void; mode:"engagement"|"task"|"invoice"; applyInvoice?:(e:Row)=>void;
}) {
  const id=client||values.client_id, can=useCan(), q=useApi(id?`/clients/${id}`:null),
    eng=useApi(id&&can("engagements.read")&&mode!=="engagement"?`/engagements?client_id=${id}`:null),
    l=useLookups(), [pick,setPick]=useState("");
  const c=q.data;
  if(!id||!c)return null;
  const available=(eng.data?.items||[]).filter((e:Row)=>(mode==="invoice"?["Accepted","Active","Under Review","Completed"].includes(e.status):!["Archived","Cancelled","Suspended","Completed"].includes(e.status)));
  const chosen=available.find((e:Row)=>e.id===pick);
  const suggestions:Record<string,unknown>={};
  if(mode==="engagement"){
    if(c.partner_id&&!values.partner_id)suggestions.partner_id=c.partner_id;
    if(c.manager_id&&!values.manager_id)suggestions.manager_id=c.manager_id;
  }else if(mode==="task"){
    if(c.manager_id&&!values.reviewer_id&&values.assignee_id!==c.manager_id)suggestions.reviewer_id=c.manager_id;
    if(available.length===1&&!values.engagement_id)suggestions.engagement_id=available[0].id;
  }
  return <div className="ca-client-autofill mt-4">
    <div className="flex items-start gap-3"><span className="ca-onboard-icon !w-9 !h-9 shrink-0"><CheckCircle2 size={19}/></span><div className="min-w-0 grow"><div className="font-semibold">{c.name} <span className="text-mute text-xs">· {c.code}</span></div><p className="text-mute text-xs mt-0.5">{c.entity_type} · {c.status} {c.status==="Active"?"· Saved client profile":""}</p>{(c.partner_id||c.manager_id)&&<p className="text-xs mt-1">Partner: {l.user(c.partner_id)||"—"} · Manager: {l.user(c.manager_id)||"—"}</p>}</div>
    {!!Object.keys(suggestions).length&&<Button small onClick={()=>Object.entries(suggestions).forEach(([k,v])=>set(k,v))}><Sparkles size={14}/> Use client defaults</Button>}
    </div>
    {mode==="invoice"&&available.length>0&&<div className="flex flex-wrap items-end gap-2 mt-3"><div className="grow min-w-0"><label className="block text-xs font-medium mb-1" htmlFor="invoice-engagement">Use an agreed engagement</label><select id="invoice-engagement" className="input" value={chosen?pick:""} onChange={e=>setPick(e.target.value)}><option value="">Select engagement</option>{available.map((e:Row)=><option value={e.id} key={e.id}>{e.title} · {inr2(e.fee)}</option>)}</select></div><Button disabled={!chosen} small onClick={()=>{if(chosen){set("service",chosen.category||chosen.title);applyInvoice?.(chosen);}}}><Sparkles size={14}/> Apply service & fee</Button><p className="text-xs text-mute basis-full">Only apply if billing the agreed fee. This replaces the invoice lines; review the draft before saving.</p></div>}
    {mode==="task"&&available.length>1&&<p className="text-xs text-mute mt-2">Choose the correct engagement from the list above.</p>}
  </div>;
}
