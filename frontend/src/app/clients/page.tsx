"use client";
import { useRouter } from "next/navigation";
import { ENTITY } from "@/components/shared";
import { Badge, Button, Field, FormModal, Load, Page, Table, useDialog } from "@/components/ui";
import { api, useApi, useCan, useLookups } from "@/lib/api";

export default function Clients() {
  const q = useApi("/clients?limit=500"), l = useLookups(), can = useCan(), dlg = useDialog(), router = useRouter();
  const fields: Field[] = [{ name: "name", label: "Legal name", required: true }, { name: "trade_name", label: "Trade name" }, { name: "entity_type", label: "Entity type", type: "select", options: ENTITY, required: true }, { name: "industry", label: "Industry" }, { name: "pan", label: "PAN" }, { name: "tan", label: "TAN" }, { name: "cin", label: "CIN or LLPIN" }, { name: "incorporated_on", label: "Incorporated on", type: "date" }, { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone" }, { name: "partner_id", label: "Partner", type: "select", options: l.users }, { name: "manager_id", label: "Relationship manager", type: "select", options: l.users }, { name: "address", label: "Address", type: "textarea" }];
  return (
    <Page title="Clients" actions={can("clients.create") && <Button kind="primary" onClick={() => dlg.open((c) => <FormModal wide title="Add client" note="New clients start as prospects. They become active once onboarding is approved." onClose={c} fields={fields} onSubmit={async (v) => { const r = await api("/clients", "POST", v); router.push(`/clients/view/?id=${r.id}`); }} done="Client added." />)}>Add client</Button>}>
      {dlg.node}
      <Load q={q}><Table rows={q.data?.items || []} filters={[{ key: "status", label: "Any status" }, { key: "entity_type", label: "Any entity type" }]} onRow={(r) => router.push(`/clients/view/?id=${r.id}`)} empty="No clients yet. Add your first client, or convert a lead."
        cols={[{ key: "name", label: "Client", wide: true }, { key: "code", label: "Code" }, { key: "entity_type", label: "Entity type" }, { key: "pan", label: "PAN" }, { key: "partner_id", label: "Partner", value: (r) => l.user(r.partner_id), render: (r) => l.user(r.partner_id) }, { key: "risk_level", label: "Risk", render: (r) => <Badge>{r.risk_level}</Badge> }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} /></Load>
    </Page>
  );
}
