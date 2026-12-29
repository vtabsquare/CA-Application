"use client";
import { SmartOnboarding } from "@/components/onboarding";
import { ArrowUpRight, FileCheck2, Sparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Documents, Engagements, ENTITY, Obligations, Requests, Tasks } from "@/components/shared";
import { Thread } from "@/components/thread";
import { Badge, Button, Card, Facts, FormModal, Input, Load, Page, Table, Tabs, useAct, useDialog } from "@/components/ui";
import { api, day, fyList, inr2, Row, thisFy, useApi, useCan, useLookups, useParam, when } from "@/lib/api";

export default function ClientView() {
  const id = useParam("id"), start = useParam("tab"), q = useApi(`/clients/${id || "none"}`), c = q.data, can = useCan();
  const tabs = ["Overview", can("engagements.read") && "Engagements", can("compliance.read") && "Compliance", can("documents.read") && "Documents", can("tasks.read") && "Tasks", can("billing.read") && "Billing", can("messages.read") && "Messages", "History"].filter(Boolean) as string[];
  const [tab, setTab] = useState(tabs.includes(start) ? start : "Overview");
  return (
    <Page title={c ? <span className="flex flex-wrap items-center gap-2">{c.name}<Badge>{c.status}</Badge></span> : "Client"} note={c && `${c.code}, ${c.entity_type}${c.industry ? `, ${c.industry}` : ""}`} back={{ href: "/clients/", label: "Clients" }} actions={c && <Actions c={c} />}>
      <Load q={q}>{c && <>
        <Tabs tabs={tabs} value={tab} onChange={setTab} />
        {tab === "Overview" && <><div className="ca-profile-strip mb-4"><div className="ca-profile-strip-icon"><FileCheck2 size={23}/></div><div className="grow"><strong>{c.status === "Active" ? "Client master ready" : "Client onboarding in progress"}</strong><p>{c.status === "Active" ? "Reuse saved client details in new work." : "Confirm details, complete the checklist, and activate this client."}</p></div><div className="flex flex-wrap gap-2">{can("engagements.read") && <Button small onClick={() => setTab("Engagements")}>Engagements <ArrowUpRight size={13}/></Button>}{can("tasks.read") && <Button small onClick={() => setTab("Tasks")}>Tasks <ArrowUpRight size={13}/></Button>}{can("compliance.read") && <Button small onClick={() => setTab("Compliance")}>Compliance <ArrowUpRight size={13}/></Button>}{can("gst.read") && <Link className="ca-button ca-quick-link" href={`/gst/?client=${id}`}>GST <ArrowUpRight size={13}/></Link>}{can("billing.read") && <Link className="ca-button ca-quick-link" href={`/billing/?client=${id}`}>Billing <ArrowUpRight size={13}/></Link>}</div></div><Overview c={c} /></>}
        {tab === "Engagements" && <Engagements client={id} years={fyList()} />}
        {tab === "Compliance" && <Obligations client={id} right={can("compliance.write") && <Generate id={id} />} />}
        {tab === "Documents" && <div className="space-y-4"><Requests client={id} /><Documents client={id} /></div>}
        {tab === "Tasks" && <Tasks client={id} />}
        {tab === "Billing" && <Bills id={id} />}
        {tab === "Messages" && <Messages id={id} />}
        {tab === "History" && <History id={id} />}
      </>}</Load>
    </Page>
  );
}

function Generate({ id }: { id: string }) {
  const dlg = useDialog(), { act } = useAct();
  return <>{dlg.node}<Button small kind="primary" onClick={() => dlg.open((c) => <FormModal title="Generate compliance items" note="Uses only rules your firm has approved. Running it again does not create duplicates." onClose={c} submit="Generate" initial={{ y: thisFy() }} fields={[{ name: "y", label: "Financial year", type: "select", options: fyList(), required: true }]} onSubmit={async (v) => { const r = await api("/compliance/generate", "POST", { client_id: id, financial_year: v.y }); if (!r.rules_used.length) throw new Error("No approved rules apply to this client. Check the rule library, and the client's GSTIN, TAN and CIN."); act(async () => {}, `${r.created} items created, ${r.updated} due dates changed.`); }} />)}>Generate items</Button></>;
}

function Actions({ c }: { c: Row }) {
  const can = useCan(), dlg = useDialog(), l = useLookups(), { act } = useAct();
  const save = (v: Row) => { const d = { ...v }; for (const k of ["pan", "tan"]) if (!d[k]) delete d[k]; return api(`/clients/${c.id}`, "PATCH", d); };
  const status = (s: string) => dlg.open((x) => <FormModal title={`Mark as ${s.toLowerCase()}`} onClose={x} fields={[{ name: "reason", label: "Reason", required: true }]} onSubmit={(v) => api(`/clients/${c.id}/status`, "POST", { ...v, status: s })} done="Saved." />);
  return <>{dlg.node}
    {can("clients.approve") && c.status !== "Active" && <Button kind="primary" onClick={() => act(() => api(`/clients/${c.id}/status`, "POST", { status: "Active" }), "Client is now active.")}>Approve and activate</Button>}
    {can("clients.update") && can("clients.sensitive") && can("documents.upload") && c.status !== "Archived" && <Button onClick={() => dlg.open(x => <SmartOnboarding existing={c} onClose={x} onSaved={() => {}}/>)}><Sparkles size={16}/> Extract documents</Button>}
    {can("clients.update") && <Button onClick={() => dlg.open((x) => <FormModal wide title="Edit client" onClose={x} done="Client saved." onSubmit={save} initial={Object.fromEntries(["name", "trade_name", "entity_type", "industry", "cin", "email", "phone", "address", "partner_id", "manager_id", "notes", "incorporated_on"].map((k) => [k, c[k]]))}
      fields={[{ name: "name", label: "Legal name", required: true }, { name: "trade_name", label: "Trade name" }, { name: "entity_type", label: "Entity type", type: "select", options: ENTITY, required: true }, { name: "industry", label: "Industry" }, { name: "pan", label: "New PAN", help: "Leave blank to keep the saved one" }, { name: "tan", label: "New TAN", help: "Leave blank to keep the saved one" }, { name: "cin", label: "CIN or LLPIN" }, { name: "incorporated_on", label: "Incorporated on", type: "date" }, { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone" }, { name: "partner_id", label: "Partner", type: "select", options: l.users }, { name: "manager_id", label: "Relationship manager", type: "select", options: l.users }, { name: "address", label: "Address", type: "textarea" }, { name: "notes", label: "Notes", type: "textarea" }]} />)}>Edit</Button>}
    {can("clients.approve") && c.status === "Active" && <Button onClick={() => status("Inactive")}>Make inactive</Button>}
    {can("clients.approve") && c.status !== "Archived" && c.status !== "Active" && <Button onClick={() => status("Archived")}>Archive</Button>}
  </>;
}

function Overview({ c }: { c: Row }) {
  const can = useCan(), w = can("clients.update"), l = useLookups(), dlg = useDialog(), { act, busy } = useAct(), [ids, setIds] = useState<Row>(), [scan, setScan] = useState<Row>();
  const del = (kind: string, r: Row) => w && <Button small aria-label="Remove" onClick={() => act(() => api(`/clients/${c.id}/${kind}/${r.id}`, "DELETE"), "Removed.")}>Remove</Button>;
  const done = Object.keys(c.checklist_labels).filter((k) => c.checklist?.[k]).length, all = Object.keys(c.checklist_labels).length;
  return (
    <div className="space-y-4">{dlg.node}
      {(c.status === "Prospect" || done < all) && <Card title={`Onboarding, ${done} of ${all} done`}><div className="grid gap-x-6 sm:grid-cols-2">{Object.entries(c.checklist_labels as Record<string, string>).map(([k, label]) => <label key={k} className="flex items-center gap-2 py-1"><input type="checkbox" disabled={!w || k === "risk"} checked={!!c.checklist?.[k]} onChange={(e) => act(() => api(`/clients/${c.id}`, "PATCH", { checklist: { ...c.checklist, [k]: e.target.checked } }))} />{label}{k === "risk" && " (set below)"}</label>)}</div></Card>}
      <Card title="Profile" right={<span className="flex flex-wrap gap-2"><Button small busy={busy} onClick={() => act(async () => { const r = await api(`/demo-integrations/clients/${c.id}/mock-id-scan`, "POST"); setScan(r); return r; }, (x) => `[DEMO MOCK] Govt ID / KYC Verified (${x.scan_id})`)}>Scan Govt ID [DEMO MOCK]</Button>{can("clients.sensitive") && (ids ? <Button small onClick={() => setIds(undefined)}>Hide PAN and TAN</Button> : <Button small busy={busy} onClick={() => act(async () => setIds(await api(`/clients/${c.id}/identifiers`)))}>Show PAN and TAN</Button>)}</span>}>
        <Facts items={[["PAN", ids?.pan || c.pan], ["TAN", ids?.tan || c.tan], ["CIN or LLPIN", c.cin], ["Trade name", c.trade_name], ["Incorporated on", day(c.incorporated_on)], ["Client since", day(c.onboarded_on)], ["Email", c.email], ["Phone", c.phone], ["Address", c.address], ["Partner", l.user(c.partner_id)], ["Relationship manager", l.user(c.manager_id)], ["Services", (c.services || []).join(", ")]]} />
        {scan && <div className="mt-4 flex flex-wrap items-center gap-2 rounded-md border border-teal/40 bg-teal-soft px-3 py-2 text-[13px]"><Badge tone="good">KYC Verified [DEMO MOCK]</Badge><span>Scan ID: <strong>{scan.scan_id}</strong> — PAN: {scan.extracted?.pan_status}, Match: {scan.extracted?.name_match}</span></div>}
        {c.notes && <p className="mt-4 whitespace-pre-wrap">{c.notes}</p>}
      </Card>
      <Card title="Risk assessment" right={w && <Button small onClick={() => dlg.open((x) => <FormModal title="Assess risk" onClose={x} initial={{ risk_level: c.risk_level === "Not assessed" ? "" : c.risk_level, risk_reason: c.risk_reason }} fields={[{ name: "risk_level", label: "Risk level", type: "select", options: ["Low", "Medium", "High"], required: true }, { name: "risk_reason", label: "Reason", type: "textarea", required: true, help: "Consider industry, compliance history, related parties and missing documents." }]} onSubmit={(v) => api(`/clients/${c.id}`, "PATCH", v)} done="Risk assessment saved." />)}>Assess</Button>}><Badge>{c.risk_level}</Badge>{c.risk_reason && <span className="ml-2">{c.risk_reason}</span>}{c.risk_by && <span className="text-mute"> {l.user(c.risk_by)}</span>}</Card>
      <div className="grid gap-4 xl:grid-cols-2">
        <Table title="People and related parties" search={false} rows={c.contacts} empty="No contacts yet." right={w && <Button small onClick={() => dlg.open((x) => <FormModal title="Add person" onClose={x} initial={{ kind: "Contact" }} fields={[{ name: "kind", label: "Type", type: "select", options: ["Contact", "Director", "Partner", "Signatory", "Related party"], required: true, help: "Audit tests flag ledger entries with anyone who is not a plain contact." }, { name: "name", label: "Name", required: true }, { name: "designation", label: "Designation" }, { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone" }]} onSubmit={(v) => api(`/clients/${c.id}/contacts`, "POST", v)} done="Added." />)}>Add</Button>} cols={[{ key: "name", label: "Name" }, { key: "kind", label: "Type" }, { key: "designation", label: "Designation" }, { key: "email", label: "Email" }, { key: "x", label: "", right: true, render: (r) => del("contacts", r) }]} />
        <Table title="Registrations" search={false} rows={c.registrations} empty="No registrations yet." right={w && <Button small onClick={() => dlg.open((x) => <FormModal title="Add registration" onClose={x} initial={{ kind: "GSTIN" }} fields={[{ name: "kind", label: "Type", type: "select", options: ["GSTIN", "PF", "ESI", "Professional Tax", "MSME", "IEC", "Other"], required: true }, { name: "value", label: "Number", required: true }, { name: "state", label: "State" }]} onSubmit={(v) => api(`/clients/${c.id}/registrations`, "POST", v)} done="Added." />)}>Add</Button>} cols={[{ key: "kind", label: "Type" }, { key: "value", label: "Number" }, { key: "state", label: "State" }, { key: "x", label: "", right: true, render: (r) => del("registrations", r) }]} />
        <Table title="Staff with access" search={false} rows={c.team} empty="Only the owner, partner and manager have access." right={w && <Button small onClick={() => dlg.open((x) => <FormModal title="Give access" onClose={x} fields={[{ name: "user_id", label: "Staff member", type: "select", options: l.users, required: true }]} onSubmit={(v) => api(`/clients/${c.id}/team`, "POST", v)} done="Access given." />)}>Add</Button>} cols={[{ key: "name", label: "Name" }, { key: "x", label: "", right: true, render: (r) => del("team", r) }]} />
      </div>
    </div>
  );
}
function Bills({ id }: { id: string }) {
  const q = useApi(`/billing/invoices?client_id=${id}`);
  return <Load q={q}><Table title="Invoices" rows={q.data?.items || []} empty="No invoices yet." cols={[{ key: "number", label: "Number", render: (r) => r.number || "Draft" }, { key: "service", label: "Service" }, { key: "issue_date", label: "Issued", render: (r) => day(r.issue_date) }, { key: "due_on", label: "Due", render: (r) => day(r.due_on) }, { key: "total", label: "Total", right: true, render: (r) => inr2(r.total) }, { key: "balance", label: "Balance", right: true, render: (r) => inr2(r.balance) }, { key: "status", label: "Status", render: (r) => <><Badge>{r.status}</Badge> {r.overdue && <Badge>Overdue</Badge>}</> }]} /></Load>;
}
function Messages({ id }: { id: string }) {
  const q = useApi<Row[]>(`/messages?client_id=${id}`), can = useCan(), { act, busy } = useAct(), [t, setT] = useState("");
  const sendMsg = async () => { if (!t.trim()) return; const r = await act(async () => { const res = await api(`/messages?client_id=${id}`, "POST", { body: t }); await q.refetch(); return res; }, "Message sent to the portal."); if (r) setT(""); };
  const sendMock = () => act(async () => { const res = await api(`/demo-integrations/clients/${id}/mock-alert`, "POST", { channel: "WhatsApp", message: t.trim() || "Reminder: Please upload your pending documents in the VTAB CA360 AI portal." }); await q.refetch(); return res; }, (x) => `[DEMO MOCK] WhatsApp alert sent (${x.message_id})`);
  return <Load q={q}><Card title="Messages in the client portal"><Thread list={q.data || []} staff />{can("messages.write") && <form className="mt-4" onSubmit={(e) => { e.preventDefault(); sendMsg(); }}><Input f={{ name: "m", label: "Write to the client", type: "textarea" }} value={t} set={(v) => setT(String(v))} /><div className="mt-2 flex justify-end gap-2"><Button busy={busy} onClick={sendMock}>Send WhatsApp Alert [DEMO MOCK]</Button><Button type="submit" kind="primary" busy={busy}>Send</Button></div></form>}</Card></Load>;
}
function History({ id }: { id: string }) {
  const q = useApi<Row[]>(`/activity?client_id=${id}&limit=300`);
  return <Load q={q}><Table title="Activity" rows={q.data || []} cols={[{ key: "created_at", label: "When", render: (r) => when(r.created_at) }, { key: "user", label: "Who" }, { key: "action", label: "Action" }, { key: "detail", label: "Detail", wide: true }]} /></Load>;
}
