import assert from "node:assert/strict";
import test from "node:test";
import { collectProposals, planReview } from "../src/lib/onboarding-review.ts";
import type { Result } from "../src/lib/onboarding-review.ts";

function doc(kind:string, values:Record<string,string>, subject="business"):Result {
  return { filename:kind+".txt", kind,method:"Text read",subject,warnings:[],fields:Object.fromEntries(Object.entries(values).map(([k,value])=>[k,[{value,evidence:value,method:"Label"}]])) };
}
const company=doc("Certificate of incorporation",{name:"EXAMPLE ADVISORY PRIVATE LIMITED",cin:"U72900TN2019PTC123456",pan:"AAACX1234A",entity_type:"Private Limited Company"});
const gst=doc("GST return",{name:"Example Advisory Pvt Ltd",gstin:"33AAACX1234A1Z5",pan:"AAACX1234A"});
const aadhaar=doc("Aadhaar card",{name:"EXAMPLE PERSON",entity_type:"Individual"},"personal");
const back=doc("Aadhaar card",{address:"17 Personal Road"},"personal");
const unrelated=doc("Irrelevant document",{});
const different=doc("GST return",{name:"OTHER COMPANY LIMITED",gstin:"33BBBBB0001B1Z5",pan:"BBBBB0001B"});
test("mixed uploads use only matching legal documents",()=>{
  const docs=[aadhaar,back,different,gst,company,unrelated];
  const plan=planReview(docs);
  assert.equal(plan.anchor,4);
  assert.deepEqual(plan.decisions.map(x=>x.included),[false,false,false,true,true,false]);
  assert.equal(plan.decisions[0].override,false);
  const mapped=collectProposals(docs,plan.decisions).values;
  assert.equal(mapped.pan,"AAACX1234A");
  assert.equal(mapped.gstin,"33AAACX1234A1Z5");
  assert.equal(mapped.name,"EXAMPLE ADVISORY PRIVATE LIMITED");
  assert.equal(mapped.address,undefined);
});
test("individual front/back can be joined after the reviewer checks the address",()=>{
  const docs=[aadhaar,back,unrelated];
  const plan=planReview(docs);
  assert.deepEqual(plan.decisions.map(x=>x.included),[true,false,false]);
  assert.equal(plan.decisions[1].override,true);
  plan.decisions[1].included=true;
  assert.equal(collectProposals(docs,plan.decisions).values.address,"17 Personal Road");
});
test("existing client is the primary identity and mismatched uploads are excluded",()=>{
  const plan=planReview([aadhaar,company,gst,different],{name:"Example Advisory Pvt Ltd",pan:"AAACX1234A",entity_type:"Private Limited Company"});
  assert.deepEqual(plan.decisions.map(x=>x.included),[false,true,true,false]);
  assert.equal(plan.anchor,-1);
});
test("switching primary identity does not reuse mismatched company details",()=>{
  const docs=[aadhaar,company,gst,different];
  const plan=planReview(docs,undefined,3);
  assert.deepEqual(plan.decisions.map(x=>x.included),[false,false,false,true]);
  assert.equal(collectProposals(docs,plan.decisions).values.gstin,"33BBBBB0001B1Z5");
});
test("a weak certificate cannot displace a complete GST return",()=>{
  const weak=doc("Certificate of incorporation",{address:"17 Example Road"});
  const docs=[weak,gst,unrelated];
  const plan=planReview(docs);
  assert.equal(plan.anchor,1);
  assert.deepEqual(plan.decisions.map(x=>x.included),[false,true,false]);
  assert.equal(collectProposals(docs,plan.decisions).values.name,"Example Advisory Pvt Ltd");
  assert.equal(planReview(docs,undefined,0).anchor,1);
});
test("an address-only upload is not a primary identity",()=>{
  const weak=doc("Certificate of incorporation",{address:"17 Example Road"});
  const plan=planReview([weak]);
  assert.equal(plan.anchor,-1);
  assert.equal(plan.decisions[0].included,false);
});
test("unreadable company certificate never silently converts personal KYC into client identity",()=>{
  const unreadable=doc("Certificate of incorporation",{});
  const p=planReview([unreadable,aadhaar]);
  assert.equal(p.anchor,-1);
  assert.deepEqual(p.decisions.map(x=>x.included),[false,false]);
  const explicit=planReview([unreadable,aadhaar],undefined,1);
  assert.equal(explicit.anchor,1);
  assert.equal(collectProposals([unreadable,aadhaar],explicit.decisions).values.name,"EXAMPLE PERSON");
});
test("weak OCR fields remain selectable but not auto-filled",()=>{
  const weak=doc("Certificate of incorporation",{name:"EXAMPLE ADVISORY PRIVATE LIMITED",cin:"U72900TN2019PTC123456",address:"Unreliable address text"});
  weak.fields.address[0].review_required=true;
  const p=planReview([weak]);
  const mapped=collectProposals([weak],p.decisions);
  assert.equal(mapped.values.address,undefined);
  assert.equal(mapped.choices.address[0].review_required,true);
});
