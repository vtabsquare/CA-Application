/** Review policy: keep separate legal identities apart. No filename-derived values. */
export type Candidate = { value: string; evidence: string; method: string; source: string; review_required?: boolean };
export type Result = { filename: string; method: string; kind: string; classification?: string; subject?: string; fields: Record<string, Omit<Candidate,"source">[]>; warnings: string[]; recognition?: {status: "read"|"review"|"unreadable"|"excluded"; ocr_passes:number; review_required:boolean} };
export type Identity = { name?: string; pan?: string; cin?: string; entity_type?: string };
export type ReviewDecision = { included: boolean; reason: string; override: boolean };
const normName = (s:string)=>s.toUpperCase().replace(/\bPVT\.?\s*LTD\.?\b/g,"PRIVATE LIMITED").replace(/\bLTD\.?\b/g,"LIMITED").replace(/[^A-Z0-9]/g,"");
const norm = (s:string)=>s.toUpperCase().replace(/[^A-Z0-9]/g,"");
const vals=(r:Result|undefined,k:string)=>[...new Set((r?.fields[k]||[]).filter(x=>!x.review_required).map(x=>x.value))];
const eligible=(r:Result|undefined)=>!!r && Object.keys(r.fields).length>0 && !["Irrelevant document","Unrecognised document"].includes(r.kind);
export const hasIdentity=(r:Result|undefined)=>eligible(r) && ["name","pan","cin","gstin"].some(k=>vals(r,k).length===1) && ["name","pan","cin","gstin"].every(k=>vals(r,k).length<=1);
const strength=(r:Result|undefined)=>20*(vals(r,"name").length===1?1:0)+22*(vals(r,"cin").length===1?1:0)+18*(vals(r,"pan").length===1?1:0)+12*(vals(r,"gstin").length===1?1:0)+3*(vals(r,"entity_type").length===1?1:0);
const company=(r:Result|undefined)=>r?.kind==="Certificate of incorporation" || vals(r,"entity_type").some(x=>!["Individual","Proprietorship"].includes(x)) || vals(r,"pan").some(x=>x[3]==="C");
const personal=(r:Result|undefined)=>r?.subject==="personal" || r?.kind==="Aadhaar card" || vals(r,"pan").some(x=>x[3]==="P") && r?.kind==="PAN card";
const priority=(r:Result|undefined)=>["Certificate of incorporation","GST registration","GST return","PAN card","TAN allotment","Client information","Aadhaar card"].indexOf(r?.kind||"");
const match=(a:string[], b:string[], formatter:(s:string)=>string)=>a.some(x=>b.some(y=>formatter(x)===formatter(y)));
const identity=(r:Result|undefined)=>({name:vals(r,"name"),pan:vals(r,"pan"),cin:vals(r,"cin"),entity_type:vals(r,"entity_type")});
export function planReview(rs:(Result|undefined)[], existing?:Identity, chosen?:number):{decisions:ReviewDecision[];anchor:number} {
  const viable=rs.map((r,i)=>({r,i})).filter(x=>hasIdentity(x.r));
  viable.sort((a,b)=>(strength(b.r)-strength(a.r))||(priority(a.r)-priority(b.r)));
  // Existing client identity takes precedence over a newly uploaded source.
  // If a company certificate is unreadable, don't silently switch the
  // onboarding target to a director's Aadhaar card. Allow an explicit choice.
  const companyIntent=rs.some(r=>company(r) && r?.kind!=="Irrelevant document");
  const defaultAnchor=companyIntent?viable.find(x=>!personal(x.r))?.i??-1:viable[0]?.i??-1;
  const anchor=existing?.name ? -1 : (chosen!==undefined && hasIdentity(rs[chosen]) ? chosen : defaultAnchor);
  const ref=anchor>=0 ? identity(rs[anchor]) : {name:existing?.name?[existing.name]:[],pan:existing?.pan&&/^[A-Z]{5}\d{4}[A-Z]$/i.test(existing.pan)?[existing.pan]:[],cin:existing?.cin?[existing.cin]:[],entity_type:existing?.entity_type?[existing.entity_type]:[]};
  const refCompany=anchor>=0?company(rs[anchor]):!existing&&companyIntent||!!existing?.entity_type&&!["Individual","Proprietorship"].includes(existing.entity_type);
  const refPersonal=anchor>=0?personal(rs[anchor]):existing?.entity_type==="Individual";
  const decisions=rs.map((r,i):ReviewDecision=>{
    if(!eligible(r)) return {included:false,reason:r?.kind==="Irrelevant document"?"Unrelated document — excluded":r?.kind==="Unrecognised document"?"Unsupported identity source — excluded":"No usable details read — review the source or replace the scan",override:false};
    const a=identity(r);
    if(i===anchor) return {included:true,reason:"Primary identity source",override:false};
    if((refCompany&&personal(r))||(refPersonal&&company(r))) return {included:false,reason:"Personal KYC is separate from the company identity. These details will not overwrite the company master.",override:false};
    if(!hasIdentity(r)) return {included:false,reason:"No reliable legal identity in this file. Include supplementary fields only after checking that they belong to this client.",override:!["name","pan","cin","gstin"].some(k=>vals(r,k).length>1)};
    for(const key of ["pan","cin"] as const) {
      if(ref[key].length && a[key].length && !match(ref[key],a[key],norm)) return {included:false,reason:"Different legal identifier — excluded. Choose it as primary only if onboarding that entity.",override:false};
    }
    if(ref.pan.length>1||a.pan.length>1||ref.cin.length>1||a.cin.length>1) return {included:false,reason:"Multiple legal identifiers in a source — verify independently before using.",override:false};
    const sameId=match(ref.pan,a.pan,norm)||match(ref.cin,a.cin,norm);
    const sameName=match(ref.name,a.name,normName);
    if(sameId || sameName) return {included:true,reason:sameId?"Matching legal identifier":"Matching legal name",override:true};
    if(ref.name.length&&a.name.length) return {included:false,reason:"Name does not match the primary client — excluded.",override:false};
    // The reverse side of a personal ID might contain only an address; don't assume ownership.
    return {included:false,reason:"Identity not linked to the primary source. Include only after checking it belongs to this client.",override:true};
  });
  return {decisions,anchor};
}
export function distinctCandidates(k:string, ls:Candidate[]):string[] {
  const format=k==="name"||k==="trade_name"?normName:(x:string)=>x.trim().toLowerCase();
  return [...new Map(ls.map(x=>[format(x.value),x.value])).values()];
}
export function collectProposals(rs:(Result|undefined)[],ds:ReviewDecision[]) {
  const choices:Record<string,Candidate[]>={};
  rs.forEach((r,i)=>{if(!r||!ds[i]?.included)return;Object.entries(r.fields).forEach(([k,ls])=>{
    for(const x of ls)(choices[k]??=[]).push({...x,source:r.filename});
  });});
  const values:Record<string,string>={};
  Object.entries(choices).forEach(([k,ls])=>{
    const unique=distinctCandidates(k,ls);
    if(unique.length===1 && ls.some(x=>!x.review_required)) values[k]=unique[0];
  });
  return {choices,values};
}
