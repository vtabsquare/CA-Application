"use client";
import { ClientDefaults } from "./client-defaults";
import { Download, Upload } from "lucide-react";
import { useState } from "react";
import { api, day, download, inr, Row, size, useApi, useCan, useLookups, when } from "@/lib/api";
import { Badge, Button, Col, Facts, Field, Form, FormModal, Input, Load, Modal, Note, Status, Table, useAct, useDialog, useToast } from "./ui";
import { useRefresh } from "@/lib/api";

export const ENTITY = ["Individual", "HUF", "Proprietorship", "Partnership", "LLP", "Private Limited Company", "Public Limited Company", "Trust", "Society", "Other"];
export const DOC_CATS = ["KYC", "PAN and identity records", "GST", "Income Tax", "Financial Statements", "Audit Working Papers", "Bank Statements", "Invoices", "Agreements", "Tax Notices", "ROC documents", "Legal documents", "Engagement letters", "Supporting evidence"];
const PRI = ["Low", "Medium", "High", "Critical"];

/* ---------- tasks ---------- */
export function taskFields(l: ReturnType<typeof useLookups>, client?: string): Field[] {
  return [{ name: "title", label: "Task", required: true, full: true }, ...(client ? [] : [{ name: "client_id", label: "Client", type: "select" as const, options: l.clients }]), { name: "engagement_id", label: "Engagement", type: "select", options: l.engagementOptions(client) }, { name: "assignee_id", label: "Assigned to", type: "select", options: l.users }, { name: "reviewer_id", label: "Reviewer", type: "select", options: l.users },
    { name: "priority", label: "Priority", type: "select", options: PRI, required: true }, { name: "due_on", label: "Due date", type: "date" }, { name: "description", label: "Details", type: "textarea" }];
}
export function TaskModal({ id, onClose }: { id: string; onClose: () => void }) {
  const q = useApi(`/tasks/${id}`), t = q.data, l = useLookups(), can = useCan(), { act, busy } = useAct(), dlg = useDialog(), [text, setText] = useState("");
  const move = (status: string, ok: string) => act(() => api(`/tasks/${id}/status`, "POST", { status }), ok);
  const next: [string, string][] = !t ? [] : ({ Open: [["In Progress", "Start"]], Assigned: [["In Progress", "Start"]], "In Progress": [["Pending Review", "Submit for review"], ["Pending Information", "Waiting for information"], ["Completed", "Complete"]], "Pending Information": [["In Progress", "Resume"]], "Pending Review": [["Completed", "Approve and complete"]], "Rework Required": [["In Progress", "Start rework"]], "On Hold": [["In Progress", "Resume"]] } as Record<string, [string, string][]>)[t.status] || [];
  return (
    <Modal title={t?.title || "Task"} onClose={onClose} wide>
      {dlg.node}
      <Load q={q}>{t && <>
        <Facts items={[["Status", <Status key="s" row={t} />], ["Priority", <Badge key="p">{t.priority}</Badge>], ["Due", day(t.due_on)], ["Client", l.client(t.client_id)], ["Assigned to", l.user(t.assignee_id)], ["Reviewer", l.user(t.reviewer_id)]]} />
        {t.description && <p className="mt-4 whitespace-pre-wrap">{t.description}</p>}
        {can("tasks.write") && <div className="mt-5 flex flex-wrap gap-2">
          {next.filter(([s]) => s !== "Pending Review" || t.reviewer_id).map(([s, label], i) => <Button key={s} kind={i ? "plain" : "primary"} busy={busy} onClick={() => move(s, `Task is now ${s.toLowerCase()}.`)}>{label}</Button>)}
          {t.status === "Pending Review" && <Button onClick={() => dlg.open((c) => <FormModal title="Send back for rework" onClose={c} fields={[{ name: "reason", label: "What needs to be corrected", type: "textarea", required: true }]} onSubmit={(v) => api(`/tasks/${id}/status`, "POST", { ...v, status: "Rework Required" })} />)}>Send back</Button>}
          <Button onClick={() => dlg.open((c) => <FormModal wide title="Edit task" onClose={c} initial={t} fields={taskFields(l)} onSubmit={(v) => api(`/tasks/${id}`, "PUT", v)} done="Task saved." />)}>Edit</Button>
          {!["Completed", "Cancelled"].includes(t.status) && <Button onClick={() => move("Cancelled", "Task cancelled.")}>Cancel task</Button>}
        </div>}
        <h3 className="mb-2 mt-6 font-semibold">Comments</h3>
        {t.comments.map((c: Row) => <div key={c.id} className="mb-2 rounded-md bg-page px-3 py-2"><div className="text-[13px] text-mute">{c.user}, {when(c.created_at)}</div><div className="whitespace-pre-wrap">{c.body}</div></div>)}
        <form className="flex items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (text.trim() && (await act(() => api(`/tasks/${id}/comments`, "POST", { body: text })))) setText(""); }}><div className="grow"><Input f={{ name: "c", label: "Add a comment" }} value={text} set={(x) => setText(String(x))} /></div><Button type="submit" busy={busy}>Post</Button></form>
      </>}</Load>
    </Modal>
  );
}
export function Tasks({ client, mine, openId }: { client?: string; mine?: boolean; openId?: string }) {
  const q = useApi(`/tasks?${client ? `client_id=${client}` : ""}${mine ? "&mine=true" : ""}`), l = useLookups(), can = useCan(), dlg = useDialog();
  const [sel, setSel] = useState(openId || ""), [board, setBoard] = useState(false);
  const rows: Row[] = q.data?.items || [];
  const LANES: [string, string[]][] = [["To do", ["Open", "Assigned", "Rework Required"]], ["In progress", ["In Progress"]], ["Waiting", ["Pending Information", "On Hold"]], ["In review", ["Pending Review"]], ["Done", ["Completed"]]];
  const buttons = <><Button small onClick={() => setBoard(!board)}>{board ? "List view" : "Board view"}</Button>{can("tasks.write") && <Button small kind="primary" onClick={() => dlg.open((c) => <FormModal wide title="New task" onClose={c} initial={{ priority: "Medium", client_id: client }} fields={taskFields(l, client)} onSubmit={(v) => api("/tasks", "POST", v)} done="Task created.">{(v,set)=><ClientDefaults client={client} values={v} set={set} mode="task"/>}</FormModal>)}>New task</Button>}</>;
  return (
    <Load q={q}>
      {dlg.node}{sel && <TaskModal key={sel} id={sel} onClose={() => setSel("")} />}
      {board ? <><div className="mb-3 flex justify-end gap-2">{buttons}</div><div className="flex gap-3 overflow-x-auto pb-2">{LANES.map(([name, st]) => { const t = rows.filter((r) => st.includes(r.status)); return <section key={name} className="w-[260px] shrink-0 rounded-lg bg-slate-200/50 p-2"><h2 className="px-1.5 pb-2 font-semibold">{name} <span className="font-normal text-mute">{t.length}</span></h2><div className="space-y-2">{t.slice(0, 40).map((r) => <button key={r.id} onClick={() => setSel(r.id)} className="block w-full rounded-md border border-line bg-white p-3 text-left hover:border-teal"><span className="block font-medium">{r.title}</span><span className="block text-mute">{l.client(r.client_id) || "Internal"}</span><span className="mt-1.5 flex flex-wrap items-center gap-1.5"><Badge>{r.priority}</Badge>{r.overdue && <Badge>Overdue</Badge>}<span className="text-[13px] text-mute">{day(r.due_on)}</span></span></button>)}</div></section>; })}</div></>
        : <Table rows={rows} onRow={(r) => setSel(r.id)} right={buttons} title="Tasks" filters={[{ key: "status", label: "Any status" }, { key: "priority", label: "Any priority" }]} empty="No tasks yet." cols={[{ key: "title", label: "Task", wide: true }, ...(client ? [] : [{ key: "client_id", label: "Client", value: (r: Row) => l.client(r.client_id), render: (r: Row) => l.client(r.client_id) || "Internal" }]), { key: "assignee_id", label: "Assigned to", value: (r) => l.user(r.assignee_id), render: (r) => l.user(r.assignee_id) || "Nobody" }, { key: "priority", label: "Priority", render: (r) => <Badge>{r.priority}</Badge> }, { key: "due_on", label: "Due", render: (r) => day(r.due_on) }, { key: "status", label: "Status", render: (r) => <Status row={r} /> }]} />}
    </Load>
  );
}

/* ---------- documents ---------- */
export function uploadDoc(v: Row, extra: Row = {}) {
  const f = new FormData();
  f.append("file", v.file);
  for (const [k, x] of Object.entries({ ...v, ...extra })) if (k !== "file" && x) f.append(k, String(x));
  return api("/documents", "POST", f);
}
export function Documents({ client }: { client?: string }) {
  const q = useApi(`/documents${client ? `?client_id=${client}` : ""}`), l = useLookups(), can = useCan(), dlg = useDialog(), { act } = useAct(), toast = useToast(), refresh = useRefresh();
  const add = (old?: Row) => dlg.open((c) => <Modal title={old ? `New version of ${old.name}` : "Upload document"} onClose={c}><Form submit="Upload" initial={{ client_id: client || old?.client_id }} onCancel={c}
    fields={[{ name: "file", label: "File", type: "file", required: true, help: "PDF, Word, Excel, CSV, JSON, text, PNG or JPG" }, { name: "client_id", label: "Client", type: "select", required: true, options: l.clients, show: () => !client && !old }, { name: "category", label: "Category", type: "select", options: DOC_CATS, help: "Leave as None to suggest one from the file's words", show: () => !old }, { name: "tags", label: "Tags", show: () => !old }, { name: "expires_on", label: "Expires on", type: "date" }]}
    onSubmit={async (v) => { const r = await uploadDoc(v, { client_id: client || old?.client_id || v.client_id, replaces: old?.id }); toast(r.duplicate_of ? `Uploaded, but it is an exact copy of ${r.duplicate_of}.` : `Uploaded and filed under ${r.category}.`, !!r.duplicate_of); refresh(); c(); }} /></Modal>);
  const versions = (d: Row) => dlg.open((c) => <Versions d={d} onClose={c} />);
  return (
    <Load q={q}>{dlg.node}
      <Table title="Documents" rows={q.data?.items || []} filters={[{ key: "category", label: "Any category" }]} empty="No documents yet." right={can("documents.upload") && <Button small kind="primary" onClick={() => add()}><Upload size={15} />Upload</Button>}
        cols={[{ key: "name", label: "Name", wide: true, render: (r) => <><span className="font-medium">{r.name}</span><span className="block text-[13px] text-mute">{size(r.size)}. {r.text_status}. {r.scan_status}.</span></> }, ...(client ? [] : [{ key: "client_id", label: "Client", value: (r: Row) => l.client(r.client_id), render: (r: Row) => l.client(r.client_id) }]), { key: "category", label: "Category" }, { key: "version", label: "Version", render: (r) => <button className="text-[#1757ac] hover:underline" onClick={() => versions(r)}>{r.version}</button> }, { key: "created_at", label: "Added", render: (r) => day(r.created_at) },
          { key: "shared", label: "Client can see", value: (r) => (r.shared ? "Yes" : "No"), render: (r) => can("documents.upload") ? <Button small onClick={() => act(() => api(`/documents/${r.id}`, "PATCH", { shared: !r.shared }), r.shared ? "Hidden from the client portal." : "Now visible in the client portal.")}>{r.shared ? "Yes, hide" : "No, share"}</Button> : r.shared ? "Yes" : "No" },
          { key: "x", label: "", right: true, render: (r) => <span className="inline-flex gap-1.5">{can("documents.download") && <Button small aria-label={`Download ${r.name}`} title="Download" onClick={() => act(() => download(r.id))}><Download size={15} /></Button>}{can("documents.upload") && <Button small onClick={() => add(r)}>Replace</Button>}{can("documents.delete") && <Button small onClick={() => dlg.open((c) => <FormModal title={`Archive ${r.name}?`} note="It leaves the list but the file and its history are kept." onClose={c} submit="Archive" fields={[]} onSubmit={() => api(`/documents/${r.id}`, "PATCH", { archived: true })} done="Archived." />)}>Archive</Button>}</span> }]} />
    </Load>
  );
}
function Versions({ d, onClose }: { d: Row; onClose: () => void }) {
  const q = useApi<Row[]>(`/documents/${d.id}/versions`), l = useLookups(), { act } = useAct();
  return <Modal title={`Versions of ${d.name}`} onClose={onClose} wide><Load q={q}><Table search={false} rows={q.data || []} cols={[{ key: "version", label: "Version" }, { key: "name", label: "File" }, { key: "created_at", label: "Added", render: (r) => when(r.created_at) }, { key: "created_by", label: "By", render: (r) => l.user(r.created_by) || "Client" }, { key: "x", label: "", right: true, render: (r) => <Button small onClick={() => act(() => download(r.id))}>Download</Button> }]} /></Load></Modal>;
}
export function Requests({ client }: { client: string }) {
  const q = useApi(`/document-requests?client_id=${client}`), can = useCan(), dlg = useDialog(), { act } = useAct(), w = can("documents.upload");
  return (
    <Load q={q} compact>{dlg.node}
      <Table title="Requests to the client" rows={q.data?.items || []} empty="Nothing has been requested." right={w && <Button small kind="primary" onClick={() => dlg.open((c) => <FormModal title="Request a document" onClose={c} fields={[{ name: "title", label: "What do you need?", required: true }, { name: "details", label: "Details", type: "textarea" }, { name: "due_on", label: "Needed by", type: "date" }]} onSubmit={(v) => api("/document-requests", "POST", { ...v, client_id: client })} done="Request added to the client portal." />)}>Request document</Button>}
        cols={[{ key: "title", label: "Document", wide: true }, { key: "due_on", label: "Needed by", render: (r) => day(r.due_on) }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }, { key: "x", label: "", right: true, render: (r) => r.status === "Received" && w ? <span className="inline-flex gap-1.5"><Button small onClick={() => act(() => download(r.document_id))}>Open</Button><Button small kind="primary" onClick={() => act(() => api(`/document-requests/${r.id}/status`, "POST", { status: "Accepted" }), "Accepted.")}>Accept</Button><Button small onClick={() => dlg.open((c) => <FormModal title="Ask for it again" onClose={c} fields={[{ name: "reason", label: "What is wrong with it?", required: true }]} onSubmit={(v) => api(`/document-requests/${r.id}/status`, "POST", { ...v, status: "Requested" })} done="The client has been asked again." />)}>Ask again</Button></span> : r.status === "Requested" && w ? <Button small onClick={() => act(() => api(`/document-requests/${r.id}/status`, "POST", { status: "Cancelled" }), "Request cancelled.")}>Cancel</Button> : null }]} />
    </Load>
  );
}

/* ---------- compliance ---------- */
const OB_NEXT: Record<string, string[]> = { "Not Started": ["Documents Requested", "In Progress", "Not Applicable"], "Documents Requested": ["Documents Received", "In Progress"], "Documents Received": ["In Progress"], "In Progress": ["Pending Review", "On Hold"], "On Hold": ["In Progress"], "Pending Review": ["Approved", "In Progress"], Approved: ["Filed"], Filed: ["Completed"], Completed: [], "Not Applicable": ["Not Started"] };
export function Obligations({ client, category, title = "Compliance items", right }: { client?: string; category?: string; title?: string; right?: React.ReactNode }) {
  const [range, setRange] = useState("todo"), l = useLookups(), can = useCan(), dlg = useDialog();
  const d = (n: number) => { const x = new Date(); x.setDate(x.getDate() + n); return x.toLocaleDateString("en-CA"); };
  const span: Record<string, string> = { todo: `&todo=true&to=${d(60)}`, next: `&frm=${d(-45)}&to=${d(60)}`, overdue: "&overdue=true", all: "" };
  const q = useApi(`/compliance/obligations?limit=500${client ? `&client_id=${client}` : ""}${category ? `&category=${encodeURIComponent(category)}` : ""}${span[range]}`);
  const w = can("compliance.write");
  const edit = (o: Row) => dlg.open((c) => <Obligation o={o} onClose={c} />);
  return (
    <Load q={q}>{dlg.node}
      <Table title={title} rows={q.data?.items || []} empty={range === "overdue" ? "Nothing is overdue." : range === "todo" ? "Nothing to do in the next 60 days." : "No items in this period. Generate them from the client's approved rules."} filters={[{ key: "status", label: "Any status" }, ...(category ? [] : [{ key: "category", label: "Any category" }])]} onRow={edit}
        right={<><select aria-label="Period shown" className="input !w-auto" value={range} onChange={(e) => setRange(e.target.value)}><option value="todo">To do, up to 60 days ahead</option><option value="next">Recent and next 60 days</option><option value="overdue">Overdue only</option><option value="all">Everything</option></select>{right}</>}
        cols={[{ key: "name", label: "Item" }, ...(client ? [] : [{ key: "client_id", label: "Client", value: (r: Row) => l.client(r.client_id), render: (r: Row) => l.client(r.client_id) }]), { key: "period", label: "Period" }, { key: "due_on", label: "Due", render: (r) => day(r.due_on) }, { key: "assignee_id", label: "Assigned to", value: (r) => l.user(r.assignee_id), render: (r) => l.user(r.assignee_id) || "Nobody" }, { key: "status", label: "Status", render: (r) => <Status row={r} /> }, { key: "filing_ref", label: "Acknowledgement" }]} />
      {q.data && q.data.total > q.data.items.length && <p className="mt-2 text-mute">Showing the first {q.data.items.length} of {q.data.total}. Choose a client or period to narrow this.</p>}
    </Load>
  );
}
function Obligation({ o: first, onClose }: { o: Row; onClose: () => void }) {
  const [o, setO] = useState(first), l = useLookups(), can = useCan(), { act, busy } = useAct(), dlg = useDialog();
  const go = async (status: string, extra: Row = {}) => { const r = await api(`/compliance/obligations/${o.id}/status`, "POST", { status, ...extra }); setO(r); return r; };
  const ask = (s: string) => s === "Filed" ? dlg.open((c) => <FormModal title="Record the filing" note="This records a filing you made on the government portal. The app does not file for you." onClose={c} fields={[{ name: "filing_ref", label: "Acknowledgement number", required: true }, { name: "filed_on", label: "Filing date", type: "date", required: true }]} onSubmit={(v) => go("Filed", v)} done="Filing recorded." />)
    : ["On Hold", "Not Applicable"].includes(s) ? dlg.open((c) => <FormModal title={`Mark as ${s.toLowerCase()}`} onClose={c} fields={[{ name: "note", label: "Reason", required: true }]} onSubmit={(v) => go(s, v)} done="Saved." />) : act(() => go(s), `Now ${s.toLowerCase()}.`);
  const label: Record<string, string> = { "Pending Review": "Submit for review", Approved: "Approve", Filed: "Record filing", Completed: "Complete", "In Progress": o.status === "Pending Review" ? "Send back" : "Start work", "Documents Requested": "Documents requested", "Documents Received": "Documents received" };
  return (
    <Modal title={`${o.name}, ${o.period}`} onClose={onClose} wide>{dlg.node}
      <Facts items={[["Client", l.client(o.client_id)], ["Registration", o.registration], ["Status", <Status key="s" row={o} />], ["Due date", day(o.due_on)], ["Internal target", day(o.internal_due_on)], ["Tax amount", Number(o.amount) ? inr(o.amount) : ""], ["Assigned to", l.user(o.assignee_id)], ["Reviewer", l.user(o.reviewer_id)], ["Acknowledgement", o.filing_ref && `${o.filing_ref}, ${day(o.filed_on)}`]]} />
      {o.notes && <p className="mt-4 whitespace-pre-wrap rounded-md bg-page p-3">{o.notes}</p>}
      {can("compliance.write") && <div className="mt-5 flex flex-wrap gap-2">{(OB_NEXT[o.status] || []).filter((s) => s !== "Approved" || can("compliance.approve")).map((s, i) => <Button key={s} kind={i ? "plain" : "primary"} busy={busy} onClick={() => ask(s)}>{label[s] || s}</Button>)}
        {!["Filed", "Completed", "Not Applicable"].includes(o.status) && <Button busy={busy} onClick={() => act(async () => { const r = await api(`/demo-integrations/obligations/${o.id}/mock-file`, "POST"); setO({ ...o, status: r.status, filing_ref: r.acknowledgement, filed_on: r.filed_on }); return r; }, (r) => `[DEMO MOCK] Filed on Govt Portal (${r.acknowledgement})`) }>File on Govt Portal [DEMO MOCK]</Button>}
        <Button onClick={() => dlg.open((c) => <FormModal wide title="Assign and edit" onClose={c} initial={o} fields={[{ name: "assignee_id", label: "Assigned to", type: "select", options: l.users }, { name: "reviewer_id", label: "Reviewer", type: "select", options: l.users }, { name: "internal_due_on", label: "Internal target", type: "date" }, { name: "amount", label: "Tax amount (₹)", type: "number" }]} onSubmit={async (v) => setO(await api(`/compliance/obligations/${o.id}`, "PATCH", { assignee_id: v.assignee_id, reviewer_id: v.reviewer_id, internal_due_on: v.internal_due_on, amount: v.amount }))} done="Saved." />)}>Assign and edit</Button></div>}
    </Modal>
  );
}

/* ---------- file import with column mapping ---------- */
const LABEL: Record<string, string> = { account: "Account", group: "Group", debit: "Debit", credit: "Credit", date: "Date", voucher_no: "Voucher number", voucher_type: "Voucher type", party: "Party", narration: "Narration", supplier_gstin: "Supplier GSTIN", supplier: "Supplier name", invoice_no: "Invoice number", invoice_date: "Invoice date", taxable: "Taxable value", igst: "IGST", cgst: "CGST", sgst: "SGST" };
export const IMPORT_NAME: Record<string, string> = { tb: "Trial balance", gl: "General ledger", purchase: "Purchase register", gstr2b: "GSTR-2B" };
export function ImportModal({ kind, client, period, audit, onClose }: { kind: string; client: string; period: string; audit?: string; onClose: () => void }) {
  const [file, setFile] = useState<File>(), [p, setP] = useState<Row>(), [map, setMap] = useState<Record<string, string>>({}), [ok, setOk] = useState(false), { act, busy } = useAct();
  const docs = useApi(`/documents?client_id=${client}`);
  const clientDocs = (docs.data?.items || []).filter((d: Row) => /\.(csv|xlsx|json)$/i.test(d.name || ""));
  const form = (f: File, m?: Record<string, string>, extra: Row = {}) => { const d = new FormData(); d.append("file", f); d.append("kind", kind); if (m) d.append("mapping", JSON.stringify(m)); for (const [k, v] of Object.entries(extra)) if (v) d.append(k, String(v)); return d; };
  const look = (f: File, m?: Record<string, string>) => act(async () => { const r = await api("/imports/preview", "POST", form(f, m)); setP(r); setMap(r.mapping); });
  const run = async () => { const r = await act(() => api("/imports", "POST", form(file!, map, { client_id: client, period, audit_id: audit, accept_errors: ok })), (x) => `Imported ${x.rows_ok} rows.`); if (r) onClose(); };
  const runFromDoc = async (did: string) => { const d = new FormData(); d.append("kind", kind); d.append("client_id", client); d.append("period", period); if (audit) d.append("audit_id", audit); d.append("accept_errors", "true"); const r = await act(() => api(`/imports/from-document/${did}`, "POST", d), (x) => `Imported ${x.rows_ok} rows from client document.`); if (r) onClose(); };
  return (
    <Modal title={`Import ${IMPORT_NAME[kind]}, ${period}`} onClose={onClose} wide>
      {clientDocs.length > 0 && <div className="mb-4 rounded-lg border border-teal-200 bg-teal-50/70 p-3">
        <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-teal-800">Use document uploaded by client</div>
        <div className="space-y-1.5">{clientDocs.map((d: Row) => <div key={d.id} className="flex items-center justify-between gap-2 rounded bg-white px-3 py-1.5 text-sm border border-teal-100"><span className="truncate font-medium">{d.name}</span><Button small kind="primary" busy={busy} onClick={() => runFromDoc(d.id)}>Import this file</Button></div>)}</div>
      </div>}
      <Input f={{ name: "f", label: "File", type: "file", accept: ".csv,.xlsx,.json", help: "CSV, Excel (.xlsx) or JSON. From Tally, export to Excel first. A newer file replaces the one in use for the same period; the old one is kept in the history." }} value="" set={(x) => { const f = x as File; setP(undefined); setOk(false); setFile(f); if (f) look(f); }} />
      {busy && !p && <p className="mt-4 text-mute">Reading the file…</p>}
      {p && <>
        <h3 className="mb-2 mt-5 font-semibold">Match the columns</h3>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{Object.entries(p.fields).map(([k, req]) => <Input key={k} f={{ name: k, label: LABEL[k] || k, type: "select", required: !!req, options: p.headers }} value={map[k] || ""} set={(v) => { const m = { ...map, [k]: String(v) }; if (!v) delete m[k]; setMap(m); look(file!, m); }} />)}</div>
        {p.missing.length ? <div className="mt-4"><Note tone="warn">Choose a column for: {p.missing.map((x: string) => LABEL[x]).join(", ")}.</Note></div> : <>
          <div className="mt-5"><Facts items={[["Valid rows", p.rows_ok], ["Rows with errors", p.rows_bad], ["Exact duplicate rows", p.duplicates], ...Object.entries(p.totals).map(([k, v]) => [`Total ${(LABEL[k] || k).toLowerCase()}`, inr(v, 2)] as [string, string])]} /></div>
          {Number(p.totals.difference) !== 0 && p.totals.difference && <div className="mt-4"><Note tone="warn">Debits and credits differ by {inr(p.totals.difference, 2)}. You can still import, and the audit tests will report it.</Note></div>}
          {!!p.errors.length && <div className="mt-4 max-h-40 overflow-y-auto rounded-md border border-amber-200 bg-amber-50 p-3"><strong>Rows that will not be imported</strong>{p.errors.map((e: Row) => <div key={e.row}>Row {e.row}: {e.error}</div>)}</div>}
          <div className="mt-4"><Table search={false} title="First rows" rows={p.sample} cols={Object.keys(p.fields).filter((k) => map[k]).map((k) => ({ key: k, label: LABEL[k], right: ["debit", "credit", "taxable", "igst", "cgst", "sgst"].includes(k) }))} /></div>
          {p.rows_bad > 0 && <div className="mt-3"><Input f={{ name: "ok", label: p.rows_bad === 1 ? "Import without the row that has an error" : `Import without the ${p.rows_bad} rows that have errors`, type: "checkbox" }} value={ok} set={(v) => setOk(!!v)} /></div>}
          <div className="mt-5 flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="primary" busy={busy} disabled={!p.rows_ok || (p.rows_bad > 0 && !ok)} onClick={run}>Import {p.rows_ok} rows</Button></div>
        </>}
      </>}
    </Modal>
  );
}
export const importCols: Col[] = [{ key: "filename", label: "File", wide: true }, { key: "kind", label: "Type", value: (r) => IMPORT_NAME[r.kind], render: (r) => IMPORT_NAME[r.kind] }, { key: "period", label: "Period" }, { key: "rows_ok", label: "Rows", right: true }, { key: "rows_bad", label: "Rejected", right: true }, { key: "created_at", label: "Imported", render: (r) => when(r.created_at) }, { key: "active", label: "In use", render: (r) => <Badge tone={r.active ? "good" : "none"}>{r.active ? "Yes" : "Replaced"}</Badge> }];

/* ---------- invoices, notices, engagements ---------- */
export function engFields(l: ReturnType<typeof useLookups>, years: string[], client?: string): Field[] {
  return [{ name: "title", label: "Title", required: true }, { name: "client_id", label: "Client", type: "select", required: true, options: l.clients, show: () => !client }, { name: "category", label: "Service", type: "select", required: true, options: ["Audit", "GST", "Income Tax", "TDS/TCS", "ROC/MCA", "Accounting", "Advisory", "Other"] }, { name: "financial_year", label: "Financial year", type: "select", required: true, options: years }, { name: "partner_id", label: "Partner", type: "select", options: l.users }, { name: "manager_id", label: "Manager", type: "select", options: l.users }, { name: "fee", label: "Fee (₹)", type: "number" }, { name: "start_on", label: "Start date", type: "date" }, { name: "target_on", label: "Target date", type: "date" }, { name: "scope", label: "Scope", type: "textarea" }];
}
export function Engagements({ client, years }: { client?: string; years: string[] }) {
  const q = useApi(`/engagements${client ? `?client_id=${client}` : ""}`), l = useLookups(), can = useCan(), dlg = useDialog(), { act } = useAct(), w = can("engagements.write");
  const body = (v: Row) => ({ ...v, client_id: client || v.client_id });
  const move = (e: Row, s: string) => ["Cancelled", "Suspended"].includes(s) ? dlg.open((c) => <FormModal title={`Mark ${e.ref} as ${s.toLowerCase()}`} onClose={c} fields={[{ name: "reason", label: "Reason", required: true }]} onSubmit={(v) => api(`/engagements/${e.id}/status`, "POST", { ...v, status: s })} done="Saved." />) : act(() => api(`/engagements/${e.id}/status`, "POST", { status: s }), `${e.ref} is now ${s.toLowerCase()}.`);
  return (
    <Load q={q}>{dlg.node}
      <Table title="Engagements" rows={q.data?.items || []} empty="No engagements yet." filters={[{ key: "status", label: "Any status" }, { key: "category", label: "Any service" }]} right={w && <Button small kind="primary" onClick={() => dlg.open((c) => <FormModal wide title="New engagement" onClose={c} initial={{ financial_year: years[1] }} fields={engFields(l, years, client)} onSubmit={(v) => api("/engagements", "POST", body(v))} done="Engagement created.">{(v,set)=><ClientDefaults client={client} values={v} set={set} mode="engagement"/>}</FormModal>)}>New engagement</Button>}
        cols={[{ key: "ref", label: "Reference" }, { key: "title", label: "Title", wide: true }, ...(client ? [] : [{ key: "client_id", label: "Client", value: (r: Row) => l.client(r.client_id), render: (r: Row) => l.client(r.client_id) }]), { key: "financial_year", label: "Year" }, { key: "manager_id", label: "Manager", value: (r) => l.user(r.manager_id), render: (r) => l.user(r.manager_id) }, { key: "fee", label: "Fee", right: true, render: (r) => inr(r.fee) }, { key: "target_on", label: "Target", render: (r) => day(r.target_on) }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }, { key: "client_confirmed", label: "Client", render: (r) => r.client_confirmed ? <Badge tone="good">Confirmed</Badge> : r.letter_doc_id ? <Badge tone="warn">Pending</Badge> : <Badge>No letter</Badge> },
          ...(w ? [{ key: "x", label: "", render: (r: Row) => <span className="flex gap-1.5">{r.next.length > 0 && <select aria-label={`Change status of ${r.ref}`} className="input !w-auto !py-1" value="" onChange={(e) => move(r, e.target.value)}><option value="">Move to</option>{r.next.map((s: string) => <option key={s}>{s}</option>)}</select>}<Button small onClick={() => dlg.open((c) => <FormModal title={`Upload letter for ${r.ref}`} onClose={c} submit="Upload" fields={[{ name: "file", label: "Engagement letter", type: "file", required: true, help: "PDF, Word, PNG or JPG" }]} onSubmit={(v) => { const f = new FormData(); f.append("file", v.file); return api(`/engagements/${r.id}/letter`, "POST", f); }} done="Engagement letter uploaded." />)}>Upload letter</Button>{!["Completed", "Archived", "Cancelled"].includes(r.status) && <Button small onClick={() => dlg.open((c) => <FormModal wide title={`Edit ${r.ref}`} onClose={c} initial={r} fields={engFields(l, years, r.client_id)} onSubmit={(v) => api(`/engagements/${r.id}`, "PUT", { ...v, client_id: r.client_id })} done="Saved." />)}>Edit</Button>}</span> }] : [])]} />
    </Load>
  );
}
