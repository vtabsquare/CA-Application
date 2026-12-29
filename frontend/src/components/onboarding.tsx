"use client";
import { useState } from "react";
import { ArrowLeft, ArrowRight, Check, CheckCircle2, FileCheck2, FileScan, FileText, LockKeyhole, RefreshCw, ScanLine, Sparkles, UploadCloud, X } from "lucide-react";
import { Badge, Button, Field, Input, Modal, Note, useToast } from "@/components/ui";
import { ENTITY } from "@/components/shared";
import { api, Row, useApi, useLookups, useRefresh } from "@/lib/api";
import { Candidate, Result, ReviewDecision, collectProposals, distinctCandidates, hasIdentity, planReview } from "@/lib/onboarding-review";

const KINDS = ["Auto detect", "GST registration", "GST return", "PAN card", "TAN allotment", "Certificate of incorporation", "Aadhaar card", "Client information"];
type Attachment = { file: File; kind: string; result?: Result; error?: string };
const FIELDS: Field[] = [
  { name:"name", label:"Legal name", required:true }, { name:"trade_name", label:"Trade name" },
  { name:"entity_type", label:"Entity type", type:"select", options:ENTITY, required:true },
  { name:"pan", label:"PAN" }, { name:"gstin", label:"GSTIN" }, { name:"tan", label:"TAN" },
  { name:"cin", label:"CIN / LLPIN" }, { name:"incorporated_on", label:"Incorporated on", type:"date" },
  { name:"email", label:"Email", type:"email" }, { name:"phone", label:"Phone" }, { name:"industry", label:"Industry" },
  { name:"address", label:"Registered address", type:"textarea", full:true },
];

export function SmartOnboarding({ onClose, existing, onSaved }: { onClose:()=>void; existing?:Row; onSaved:(id:string)=>void }) {
  const [docs,setDocs] = useState<Attachment[]>([]), [step,setStep] = useState(0), [running,setRunning] = useState(false), [progress,setProgress] = useState(""),
    [values,setValues] = useState<Row>({}), [choices,setChoices] = useState<Record<string,Candidate[]>>({}), [confirm,setConfirm] = useState(false), [err,setErr] = useState("");
  const [decisions,setDecisions]=useState<ReviewDecision[]>([]), [anchor,setAnchor]=useState(-1);
  const l=useLookups(), refresh=useRefresh(), toast=useToast(), health=useApi("/health");
  const add = (files:FileList|null) => {
    if(!files) return;
    setErr("");
    const next=Array.from(files).filter(f=>!docs.some(d=>d.file.name===f.name&&d.file.size===f.size));
    if(next.some(f=>f.size>20*1024*1024)||[...docs.map(d=>d.file),...next].reduce((a,f)=>a+f.size,0)>25*1024*1024){setErr("Each file must be under 20 MB and the combined size under 25 MB.");return;}
    if(docs.length+next.length>5){setErr("Choose up to five documents per review.");return;}
    setDocs(old=>[...old,...next.map(file=>({file,kind:"Auto detect"}))]);
  };
  const samplePdf=async(names=["sample-incorporation.pdf","sample-gstr1.pdf"])=>{
    setRunning(true);setErr("");setProgress("Loading fictional PDF samples…");
    try {
      const items=await Promise.all(names.map(async name=>{
        const response=await fetch("/demo/"+name);
        if(!response.ok)throw new Error("Sample unavailable. Try refreshing the page.");
        const blob=await response.blob();
        return {file:new File([blob],name,{type:name.endsWith(".pdf")?"application/pdf":"image/jpeg"}),kind:"Auto detect"};
      }));
      setDocs(old=>[...old,...items]);
    }catch(e){setErr(e instanceof Error?e.message:"Unable to load samples.");}
    finally{setRunning(false);setProgress("");}
  };
  const analyze=async()=>{
    setRunning(true);setErr("");
    const analyzed:Attachment[]=[];
    try {
      for(const [i,d] of docs.entries()){
        setProgress(`Reading document ${i+1} of ${docs.length}: ${d.file.name}`);
        const fd=new FormData();fd.append("file",d.file);fd.append("kind",d.kind);if(existing) fd.append("client_id",existing.id);
        try{
          const result=await api<Result>("/onboarding/preview","POST",fd);
          analyzed.push({...d,result,error:undefined});

        }catch(e){analyzed.push({...d,result:undefined,error:e instanceof Error?e.message:"Could not read the file."});}
      }
      setDocs(analyzed);
      const plan=planReview(analyzed.map(d=>d.result),existing);
      setAnchor(plan.anchor);applyDecisions(analyzed,plan.decisions);setStep(1);
    }finally{setRunning(false);setProgress("");}
  };
  const applyDecisions=(items:Attachment[],next:ReviewDecision[])=>{
    const mapped=collectProposals(items.map(d=>d.result),next);
    setDecisions(next);setChoices(mapped.choices);setValues(mapped.values);setConfirm(false);
  };
  const choosePrimary=(i:number)=>{
    const plan=planReview(docs.map(d=>d.result),existing,i);
    setAnchor(plan.anchor);applyDecisions(docs,plan.decisions);
  };
  const toggleSource=(i:number)=>{
    applyDecisions(docs,decisions.map((d,j)=>i===j?{...d,included:!d.included}:d));
  };
  const set=(k:string,v:unknown)=>{setValues(old=>({...old,[k]:v}));setConfirm(false);};
  const fillCount=Object.values(values).filter(Boolean).length;
  const ready=existing?fillCount>0:!!String(values.name||"").trim()&&!!values.entity_type;
  const save=async(e:React.FormEvent)=>{
    e.preventDefault();if(!confirm||!ready)return;
    setRunning(true);setErr("");
    try{
      const fd=new FormData();fd.append("confirmed","true");if(existing)fd.append("client_id",existing.id);
      const cleaned=Object.fromEntries(Object.entries(values).map(([k,v])=>[k,typeof v==="string"?v.trim():v]).filter(([,v])=>v!==""&&v!=null));
      fd.append("values",JSON.stringify(cleaned));
      for(const [i,d] of docs.entries())if(decisions[i]?.included && !d.error && d.result?.kind!=="Aadhaar card")fd.append("attachments",d.file);
      const r=await api("/onboarding/confirm","POST",fd);
      toast(existing?"Confirmed client profile updates saved.":"Client created. Complete the onboarding checklist next.");
      refresh();onSaved(r.id);onClose();
    }catch(e){setErr(e instanceof Error?e.message:"Unable to save. Try again.");}finally{setRunning(false);}
  };
  const fields=existing?FIELDS.map(f=>({...f,required:false})):FIELDS;
  const preview=(file:File)=>{const url=URL.createObjectURL(file);window.open(url,"_blank","noopener,noreferrer");setTimeout(()=>URL.revokeObjectURL(url),120000);};
  return <Modal wide title={existing?"Update client from documents":"Intelligent client onboarding"} onClose={()=>{if(!running)onClose();}}>
    <div className="ca-onboard-top">
      <div className="ca-onboard-icon"><ScanLine size={24}/></div>
      <div><h3>Turn documents into client details</h3><p>Private, local document intelligence. Nothing is saved until you confirm.</p></div>
      <span className="ca-private"><LockKeyhole size={13}/> Private AI OCR</span>
    </div>
    <div className="ca-onboard-steps" aria-label="Onboarding progress">
      {[["Upload","Source documents"],["Review","Verify and map"]].map(([a,b],i)=><div key={a} className={i===step?"current":i<step?"done":""}><span>{i<step?<Check size={15}/>:i+1}</span><div><strong>{a}</strong><small>{b}</small></div></div>)}
    </div>
    {existing&&<div className="ca-client-context mb-4"><FileCheck2 size={19}/><div><strong>{existing.name}</strong><span>{existing.code} · {existing.status} · Existing fields remain unchanged unless you enter a replacement.</span></div></div>}
    {step===0?<div className="space-y-4">
      <label className="ca-dropzone" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!running)add(e.dataTransfer.files);}}>
        <UploadCloud size={34}/><strong>Drop KYC documents here or browse</strong><span>PDF, JPG, PNG, Word, Excel, CSV, JSON, TXT · Up to 5 documents</span>
        <input type="file" multiple disabled={running} accept=".pdf,.jpg,.jpeg,.png,.docx,.xlsx,.csv,.json,.txt" className="sr-only" onChange={e=>{add(e.target.files);e.currentTarget.value="";}}/>
      </label>
      {docs.map((d,i)=><div key={d.file.name+i} className="ca-upload-row">
        <FileText size={23} className="text-teal shrink-0"/><div className="min-w-0 grow"><button className="truncate font-semibold text-left hover:underline max-w-full" onClick={()=>preview(d.file)}>{d.file.name}</button><p className="text-mute text-xs">{Math.max(1,Math.round(d.file.size/1024))} KB</p></div>
        <select aria-label={`Document type for ${d.file.name}`} className="input !w-auto max-w-[190px]" value={d.kind} disabled={running} onChange={e=>setDocs(old=>old.map((x,n)=>n===i?{...x,kind:e.target.value}:x))}>{KINDS.map(k=><option key={k}>{k}</option>)}</select>
        <button aria-label={`Remove ${d.file.name}`} disabled={running} onClick={()=>setDocs(old=>old.filter((_,n)=>n!==i))}><X size={18}/></button>
      </div>)}
      {health.data?.demo && <button type="button" disabled={running||docs.length>1||docs.some(d=>d.file.name.startsWith("sample-"))} className="ca-button ca-sample-button" onClick={()=>setDocs(old=>[...old,...[
        ["sample-incorporation.txt","CERTIFICATE OF INCORPORATION\nI hereby certify that EXAMPLE ADVISORY PRIVATE LIMITED is incorporated on this Twenty-first day of February Two thousand nineteen under the Companies Act, 2013.\nThe Corporate Identity Number of the company is U72900TN2019PTC123456\nThe Permanent Account Number (PAN) of the company is AAACX1234A"],
        ["sample-gstr1.txt","Form GSTR-1\n1. GSTIN 33AAACX1234A1Z5\n2. (a) Legal name of the registered person EXAMPLE ADVISORY PRIVATE LIMITED\n2. (b) Trade name, if any EXAMPLE ADVISORY\n4. B2B invoices\nGSTIN of recipient: 33BBBBB0001B1Z5"],
        ["sample-personal-id.txt","Government of India\nEXAMPLE PERSON\nDOB: 01/01/1980\nAadhaar"],
        ["sample-unrelated-invoice.txt","Tax invoice\nSupplier GSTIN: 33BBBBB0001B1Z5\nInvoice No: 001"]
      ].map(([name,content])=>({file:new File([content],name,{type:"text/plain"}),kind:"Auto detect"}))])}><FileScan size={15}/> Try fictional mixed documents</button>}
      {health.data?.demo && <button type="button" disabled={running||docs.length>3||docs.some(d=>d.file.name.startsWith("sample-"))} className="ca-button ca-sample-button" onClick={()=>samplePdf()}><FileScan size={15}/> Test with fictional PDF documents</button>}
      {health.data?.demo && <button type="button" disabled={running||docs.length>1||docs.some(d=>d.file.name.startsWith("sample-"))} className="ca-button ca-sample-button" onClick={()=>samplePdf(["sample-scanned-certificate.pdf","sample-gstr1.pdf","sample-aadhaar-front-rotated.jpg","sample-aadhaar-back.jpg"])}><FileScan size={15}/> Test challenging scans (fictional)</button>}
      <Note tone="info">For best recognition, use the original PDF or a sharp, complete card photograph. The engine automatically retries rotated, low-contrast and scanned pages. Mask Aadhaar numbers; personal KYC remains separate from company records.</Note>
      <div className="ca-kyc-hints">{["GST registration certificate","GST return (GSTR-1 / 3B)","PAN card","TAN allotment","Incorporation certificate","Aadhaar (personal KYC)","Client information sheet"].map(x=><span key={x}><CheckCircle2 size={14}/>{x}</span>)}</div>
      {err&&<Note tone="warn">{err}</Note>}
      {running&&<div className="ca-processing" role="status"><RefreshCw size={18} className="animate-spin"/> {progress}</div>}
      <div className="flex justify-end gap-2"><Button disabled={running} onClick={onClose}>Cancel</Button><Button kind="primary" busy={running} disabled={!docs.length} onClick={analyze}><Sparkles size={16}/> Analyze and map<ArrowRight size={15}/></Button></div>
    </div>:<form onSubmit={save} className="space-y-4">
      <div className="ca-review-summary"><div><strong>{fillCount}</strong><span>Proposed / entered fields</span></div><div><strong>{docs.filter(d=>d.result).length}/{docs.length}</strong><span>Documents processed</span></div><div><strong>{Object.entries(choices).filter(([k,ls])=>distinctCandidates(k,ls).length>1).length}</strong><span>Fields with alternatives</span></div></div>
      <div className="ca-review-docs">{docs.map((d,i)=>{const decision=decisions[i],count=Object.keys(d.result?.fields||{}).length,personalKyc=d.result?.kind==="Aadhaar card"&&!decision?.included&&count>0,needsReview=d.result?.recognition?.status==="review"||d.result?.recognition?.status==="unreadable";return <div key={i}><FileText size={18}/><div className="grow min-w-0"><button type="button" onClick={()=>preview(d.file)} className="font-semibold text-left break-all hover:underline">{d.file.name}</button><small>{d.error||`${d.result?.kind} · ${d.result?.method} · ${count} fields${d.result?.classification?` · ${d.result.classification}`:""}`}</small>{!!d.result?.recognition?.ocr_passes&&<small>Visual OCR: {d.result.recognition.ocr_passes} pass{d.result.recognition.ocr_passes===1?"":"es"} · {needsReview?"Review required":"Read completed"}</small>}<small className={decision?.included?"text-teal":"text-amber-800"}>{decision?.reason}</small>{d.result?.warnings.map(w=><small key={w} className="text-amber-800">{w}</small>)}{count>0&&<details className="ca-source"><summary>Extracted fields from this file ({count})</summary>{Object.entries(d.result!.fields).map(([k,ls])=><div key={k}><b>{FIELDS.find(f=>f.name===k)?.label||k}:</b> {ls.map(x=>x.value+(x.review_required?" (review required)":"")).join(" / ")}</div>)}</details>}<div className="flex flex-wrap gap-3 mt-2">{decision?.override&&<label className="text-xs flex items-center gap-1"><input type="checkbox" checked={decision.included} onChange={()=>toggleSource(i)}/> Use this document for mapping</label>}{!existing&&i!==anchor&&hasIdentity(d.result)&&!decision?.included&&<button type="button" className="text-xs font-semibold text-teal hover:underline" onClick={()=>choosePrimary(i)}>Use as primary identity</button>}</div></div><Badge tone={d.error?"bad":decision?.included?"good":"warn"}>{d.error?"Failed":decision?.included?"Used for mapping":personalKyc?"Personal KYC only":needsReview?"Review needed":"Excluded"}</Badge></div>})}</div>
      <Note tone="info">Only documents linked to the primary identity are mapped automatically. To use a different client, choose a primary identity source; changing sources resets proposals and manual edits. Aadhaar images are used for review only, not saved as attachments. Excluded files are not saved.</Note>
      <Note tone="warn">Check every proposed value against its source. Select competing values or type a correction. Blank fields will not overwrite an existing client; legal name and entity type are required for a new client. OCR cannot verify authenticity.</Note>
      {!ready&&<Note tone="warn">{existing?"Select or enter at least one updated value.":"Review needed: enter or select the legal name and entity type before confirmation."}</Note>}
      <div className="grid gap-3 md:grid-cols-2">
      {fields.map(f=>{const ls=choices[f.name]||[],distinct=distinctCandidates(f.name,ls),current=existing?.[f.name],weak=ls.length>0&&ls.every(x=>x.review_required);return <div key={f.name} className={`ca-map-field ${f.full?"md:col-span-full":""}`}>
        <div className="flex items-center justify-between mb-1 gap-1"><span className="text-xs font-medium text-mute">{ls.length?`${ls.length} source match${ls.length===1?"":"es"}`:"Manual entry"}</span>{(distinct.length>1||weak)?<Badge tone="warn">Review / choose value</Badge>:ls.length?<Badge tone="info">Detected</Badge>:null}</div>
        {current&&<p className="text-xs text-mute mb-1">Saved value: {String(current)}</p>}
        <Input f={f} value={values[f.name]} set={v=>set(f.name,v)}/>
        {(distinct.length>1||weak)&&<select aria-label={`Choose detected ${f.label}`} className="input mt-2" value={distinct.includes(values[f.name])?values[f.name]:""} onChange={e=>set(f.name,e.target.value)}><option value="">Select a proposal</option>{distinct.map(x=><option key={x}>{x}</option>)}</select>}
        {ls.length>0&&<details className="ca-source"><summary>Source evidence ({ls.length})</summary>{ls.map((x,i)=><div key={i}><b>{x.source}</b> · {x.method}{x.review_required?" · review required":""}<br/>{x.evidence}</div>)}</details>}
      </div>})}
      {!existing&&["partner_id","manager_id"].map((k,i)=><div className="ca-map-field" key={k}><Input f={{name:k,label:i?"Relationship manager":"Partner",type:"select",options:l.users}} value={values[k]} set={v=>set(k,v)}/></div>)}
      </div>
      {err&&<Note tone="bad">{err}</Note>}
      <label className="ca-confirm-check"><input type="checkbox" checked={confirm} disabled={!ready||running} onChange={e=>setConfirm(e.target.checked)}/><span><strong>I have checked the values against the source documents.</strong><small>Save only the reviewed values and attach only included non-Aadhaar files to the private client record. The existing approval checklist remains required.</small></span></label>
      <div className="flex flex-wrap justify-between gap-2"><Button disabled={running} onClick={()=>{setStep(0);setConfirm(false);setErr("");}}><ArrowLeft size={15}/> Back to uploads</Button><Button type="submit" kind="primary" busy={running} disabled={!confirm||!ready}><Check size={17}/> {existing?"Confirm and update profile":"Confirm and create client"}</Button></div>
    </form>}
  </Modal>;
}
