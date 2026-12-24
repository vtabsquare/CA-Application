"use client";
import { useRouter } from "next/navigation";
import { ENTITY } from "@/components/shared";
import { Badge, Button, Field, FormModal, Load, Page, Table, useAct, useDialog } from "@/components/ui";
import { api, day, inr, Row, useApi, useCan, useLookups } from "@/lib/api";

const STAGES = ["New", "Contacted", "Meeting scheduled", "Qualified", "Proposal sent", "Negotiation", "Lost"];
export default function Crm() {
  const q = useApi("/crm/leads"), l = useLookups(), can = useCan(), dlg = useDialog(), { act } = useAct(), router = useRouter(), w = can("crm.write");
  const fields: Field[] = [{ name: "name", label: "Business or person", required: true }, { name: "contact", label: "Contact person" }, { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone" }, { name: "entity_type", label: "Entity type", type: "select", options: ENTITY, required: true }, { name: "service", label: "Service of interest" }, { name: "source", label: "Source" }, { name: "fee_quote", label: "Fee quoted (₹)", type: "number" }, { name: "stage", label: "Stage", type: "select", options: STAGES, required: true }, { name: "lost_reason", label: "Why was it lost?", required: true, show: (v) => v.stage === "Lost" }, { name: "owner_id", label: "Owner", type: "select", options: l.users }, { name: "follow_up_on", label: "Follow up on", type: "date" }, { name: "notes", label: "Notes", type: "textarea" }];
  const form = (r?: Row) => dlg.open((c) => <FormModal wide title={r ? r.name : "Add lead"} onClose={c} initial={r || { stage: "New", entity_type: "Private Limited Company" }} fields={fields} onSubmit={(v) => api(r ? `/crm/leads/${r.id}` : "/crm/leads", r ? "PUT" : "POST", v)} done="Lead saved." />);
  return (
    <Page title="Leads and onboarding" note="Converting a lead creates a prospect client and its onboarding tasks." actions={w && <Button kind="primary" onClick={() => form()}>Add lead</Button>}>{dlg.node}
      <Load q={q}><Table rows={q.data?.items || []} filters={[{ key: "stage", label: "Any stage" }]} empty="No leads yet." cols={[{ key: "name", label: "Lead", wide: true, render: (r) => <><span className="font-medium">{r.name}</span>{r.contact && <span className="block text-mute">{r.contact}</span>}</> }, { key: "service", label: "Service" }, { key: "fee_quote", label: "Quoted", right: true, render: (r) => inr(r.fee_quote) }, { key: "owner_id", label: "Owner", value: (r) => l.user(r.owner_id), render: (r) => l.user(r.owner_id) }, { key: "follow_up_on", label: "Follow up", render: (r) => day(r.follow_up_on) }, { key: "stage", label: "Stage", render: (r) => <Badge>{r.stage}</Badge> },
        { key: "x", label: "", right: true, render: (r) => r.client_id ? <Button small onClick={() => router.push(`/clients/view/?id=${r.client_id}`)}>Open client</Button> : w && <span className="inline-flex gap-1.5"><Button small onClick={() => form(r)}>Edit</Button>{can("clients.create") && r.stage !== "Lost" && <Button small kind="primary" onClick={async () => { const c = await act(() => api(`/crm/leads/${r.id}/convert`, "POST"), "Lead converted to a client."); if (c) router.push(`/clients/view/?id=${c.id}`); }}>Convert to client</Button>}</span> }]} /></Load>
    </Page>
  );
}
