"use client";
import { InviteLink } from "@/components/invite-link";
import { Badge, Button, Form, FormModal, Load, Modal, Page, Table, useAct, useDialog } from "@/components/ui";
import { api, day, Row, useApi } from "@/lib/api";

export default function Admin() {
  const q = useApi("/admin/tenants"), d = q.data, dlg = useDialog(), { act } = useAct(), plans = (d?.plans || []).map((p: Row) => ({ value: p.id, label: p.name }));
  const add = () => dlg.open((c) => <Modal title="Add firm" onClose={c}><Form onCancel={c} submit="Create firm" fields={[{ name: "name", label: "Firm name", required: true }, { name: "owner_name", label: "Owner's name", required: true }, { name: "owner_email", label: "Owner's email", type: "email", required: true }, { name: "plan_id", label: "Plan", type: "select", options: plans, required: true }]} onSubmit={async (v) => { const r = await api("/admin/tenants", "POST", v); act(async () => {}, "Firm created."); dlg.open((x) => <InviteLink path={r.path} email={v.owner_email} onClose={x} />); }} /></Modal>);
  return (
    <Page title="Platform console" note="Firms, plans and usage. Client records are not visible here." actions={<Button kind="primary" onClick={add}>Add firm</Button>}>{dlg.node}
      <Load q={q}>{d && <div className="space-y-4"><Table title="Firms" rows={d.tenants} cols={[{ key: "name", label: "Firm", render: (r) => <><span className="font-medium">{r.name}</span><span className="block text-mute">{r.email}</span></> }, { key: "plan", label: "Plan" }, { key: "clients", label: "Clients", right: true }, { key: "users", label: "People", right: true }, { key: "ai_runs", label: "AI runs", right: true }, { key: "created_at", label: "Joined", render: (r) => day(r.created_at) }, { key: "status", label: "Status", render: (r) => <Badge>{r.status === "active" ? "Active" : "Suspended"}</Badge> },
        { key: "x", label: "", right: true, render: (r) => <span className="inline-flex gap-1.5"><Button small onClick={() => dlg.open((c) => <FormModal title={`Plan for ${r.name}`} onClose={c} initial={r} fields={[{ name: "plan_id", label: "Plan", type: "select", options: plans, required: true }]} onSubmit={(v) => api(`/admin/tenants/${r.id}`, "PATCH", { plan_id: v.plan_id })} done="Plan changed." />)}>Change plan</Button><Button small onClick={() => r.status === "active" ? dlg.open((c) => <FormModal title={`Suspend ${r.name}?`} note="Nobody in this firm will be able to use the app until you restore it. No data is deleted." submit="Suspend" onClose={c} fields={[]} onSubmit={() => api(`/admin/tenants/${r.id}`, "PATCH", { status: "suspended" })} done="Firm suspended." />) : act(() => api(`/admin/tenants/${r.id}`, "PATCH", { status: "active" }), "Firm restored.")}>{r.status === "active" ? "Suspend" : "Restore"}</Button></span> }]} />
        <Table title="Plans" search={false} rows={d.plans} cols={[{ key: "name", label: "Plan" }, { key: "max_clients", label: "Clients", right: true }, { key: "max_users", label: "Staff", right: true }, { key: "storage_mb", label: "Storage (MB)", right: true }, { key: "ai_runs_month", label: "AI runs a month", right: true }]} /></div>}</Load>
    </Page>
  );
}
