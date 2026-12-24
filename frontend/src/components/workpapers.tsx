"use client";
import { useState } from "react";
import { api, day, download, Row, useApi, useCan, useLookups, when } from "@/lib/api";
import { uploadDoc } from "./shared";
import { Badge, Button, Card, Facts, Field, Form, FormModal, Load, Modal, Note, Table, useAct, useDialog } from "./ui";

export function Workpapers({ a, prep, openId }: { a: Row; prep: boolean; openId?: string }) {
  const q = useApi<Row[]>(`/audits/${a.id}/workpapers`), l = useLookups(), dlg = useDialog(), [sel, setSel] = useState(openId || ""), fields = useFields(a);
  return (
    <Load q={q}>{dlg.node}{sel && <Paper key={sel} id={sel} a={a} onClose={() => setSel("")} />}
      <Table title="Working papers" rows={q.data || []} onRow={(r) => setSel(r.id)} filters={[{ key: "status", label: "Any status" }, { key: "area", label: "Any area" }]} empty="No working papers yet." right={prep && <Button small kind="primary" onClick={() => dlg.open((c) => <FormModal wide title="New working paper" onClose={c} fields={fields} onSubmit={async (v) => { const r = await api(`/audits/${a.id}/workpapers`, "POST", v); setSel(r.id); }} done="Working paper created." />)}>New working paper</Button>}
        cols={[{ key: "ref", label: "Reference" }, { key: "title", label: "Title", wide: true }, { key: "area", label: "Area" }, { key: "preparer_id", label: "Prepared by", value: (r) => l.user(r.preparer_id), render: (r) => l.user(r.preparer_id) }, { key: "version", label: "Version", right: true }, { key: "open_notes", label: "Open notes", right: true }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} />
    </Load>
  );
}
function useFields(a: Row): Field[] {
  const o = useApi("/audits/options"), p = useApi<Row[]>(`/audits/${a.id}/items/procedures`), s = useApi<Row[]>(`/audits/${a.id}/samples`);
  return [{ name: "title", label: "Title", required: true, full: true }, { name: "area", label: "Area", type: "select", options: o.data?.areas, required: true }, { name: "assertion", label: "Assertion" }, { name: "procedure_id", label: "Procedure", type: "select", options: (p.data || []).map((x) => ({ value: x.id, label: x.title })) }, { name: "sample_id", label: "Sample", type: "select", options: (s.data || []).map((x) => ({ value: x.id, label: x.name })) },
    { name: "objective", label: "Objective", type: "textarea", rows: 2 }, { name: "source_refs", label: "Sources and references", type: "textarea", rows: 2 }, { name: "work_done", label: "Work done", type: "textarea", rows: 6, help: "Required before submitting" }, { name: "exceptions", label: "Exceptions found", type: "textarea" }, { name: "conclusion", label: "Conclusion", type: "textarea", help: "Required before submitting" }];
}
const FLOW: Record<string, [string, string, string, string][]> = { // status: action, button, permission, message
  Draft: [["submit", "Submit for review", "audit_workpapers.prepare", "Submitted for review."]], Returned: [["submit", "Submit again", "audit_workpapers.prepare", "Submitted for review."]],
  Submitted: [["review", "Mark as reviewed", "audit_workpapers.review", "Marked as reviewed."], ["return", "Return", "audit_workpapers.review", ""]],
  Reviewed: [["approve", "Approve", "audit_workpapers.approve", "Approved and locked."], ["return", "Return", "audit_workpapers.review", ""]], Approved: [["reopen", "Reopen", "audit_workpapers.approve", ""]],
};
function Paper({ id, a, onClose }: { id: string; a: Row; onClose: () => void }) {
  const q = useApi(`/audit-workpapers/${id}`), w = q.data, l = useLookups(), can = useCan(), { act, busy } = useAct(), dlg = useDialog(), fields = useFields(a), [edit, setEdit] = useState(false);
  const live = a.status !== "Closed", canEdit = live && can("audit_workpapers.prepare") && ["Draft", "Returned"].includes(w?.status);
  const go = (k: string, label: string, ok: string) => ["return", "reopen"].includes(k) ? dlg.open((c) => <FormModal title={`${label} ${w!.ref}`} onClose={c} submit={label} fields={[{ name: "comment", label: "Reason", type: "textarea", required: true }]} onSubmit={(v) => api(`/audit-workpapers/${id}/action`, "POST", { ...v, action: k })} done="Saved." />) : act(() => api(`/audit-workpapers/${id}/action`, "POST", { action: k }), ok);
  const text = (k: string, label: string) => w?.[k] ? <div><h3 className="font-semibold">{label}</h3><p className="whitespace-pre-wrap">{w[k]}</p></div> : null;
  return (
    <Modal wide title={w ? `${w.ref} ${w.title}` : "Working paper"} onClose={onClose}>{dlg.node}
      <Load q={q}>{w && (edit ? <Form wide fields={fields} initial={w} onCancel={() => setEdit(false)} onSubmit={async (v) => { await api(`/audit-workpapers/${id}`, "PUT", Object.fromEntries(fields.map((f) => [f.name, v[f.name]]))); setEdit(false); act(async () => {}, "Working paper saved."); }} /> : <div className="space-y-5">
        <Facts items={[["Status", <Badge key="s">{w.status}</Badge>], ["Area", w.area], ["Version", w.version], ["Prepared by", w.preparer_id && `${l.user(w.preparer_id)}${w.prepared_at ? `, ${when(w.prepared_at)}` : ""}`], ["Reviewed by", w.reviewer_id && `${l.user(w.reviewer_id)}, ${when(w.reviewed_at)}`], ["Approved by", w.approver_id && `${l.user(w.approver_id)}, ${when(w.approved_at)}`]]} />
        {live && <div className="flex flex-wrap gap-2">{(FLOW[w.status] || []).filter((x) => can(x[2])).map(([k, label, , ok], i) => <Button key={k} kind={i || k === "reopen" ? "plain" : "primary"} busy={busy} onClick={() => go(k, label, ok)}>{label}</Button>)}{canEdit && <Button onClick={() => setEdit(true)}>Edit</Button>}</div>}
        {text("objective", "Objective")}{text("source_refs", "Sources and references")}{text("work_done", "Work done")}{text("exceptions", "Exceptions found")}{text("conclusion", "Conclusion")}
        <Card title="Review notes" right={live && w.status !== "Approved" && can("audit_workpapers.review") && <Button small onClick={() => dlg.open((c) => <FormModal title="Add review note" onClose={c} fields={[{ name: "text", label: "Note", type: "textarea", required: true }]} onSubmit={(v) => api(`/audit-workpapers/${id}/notes`, "POST", v)} done="Note added." />)}>Add note</Button>}>
          {w.notes.length ? w.notes.map((n: Row) => <div key={n.id} className="mb-3 border-b border-line pb-3 last:mb-0 last:border-0 last:pb-0"><div className="flex flex-wrap items-center justify-between gap-2"><span className="text-[13px] text-mute">{l.user(n.created_by)}, {when(n.created_at)}</span><Badge>{n.status}</Badge></div><p className="whitespace-pre-wrap">{n.text}</p>{n.response && <p className="mt-1 whitespace-pre-wrap rounded bg-page p-2">{n.response}</p>}
            {live && <div className="mt-2 flex gap-2">{n.status !== "Resolved" && can("audit_workpapers.prepare") && <Button small onClick={() => dlg.open((c) => <FormModal title="Answer review note" onClose={c} initial={{ response: n.response }} fields={[{ name: "response", label: "Answer", type: "textarea", required: true }]} onSubmit={(v) => api(`/audit-review-notes/${n.id}`, "POST", v)} done="Answer saved." />)}>Answer</Button>}{n.status === "Answered" && can("audit_workpapers.review") && <Button small busy={busy} onClick={() => act(() => api(`/audit-review-notes/${n.id}`, "POST", { resolve: true }), "Note resolved.")}>Resolve</Button>}</div>}</div>) : <span className="text-mute">No review notes.</span>}
        </Card>
        <Table title="Evidence" search={false} rows={w.evidence} empty="No files attached." right={live && w.status !== "Approved" && can("documents.upload") && <Button small onClick={() => dlg.open((c) => <FormModal title="Attach evidence" onClose={c} submit="Upload" fields={[{ name: "file", label: "File", type: "file", required: true }]} onSubmit={(v) => uploadDoc(v, { client_id: w.client_id, workpaper_id: id, category: "Audit Working Papers" })} done="Evidence attached." />)}>Attach file</Button>} cols={[{ key: "name", label: "File" }, { key: "created_at", label: "Added", render: (r) => day(r.created_at) }, { key: "x", label: "", right: true, render: (r) => can("documents.download") && <Button small onClick={() => act(() => download(r.id))}>Download</Button> }]} />
        <Table title="History" search={false} rows={w.history} onRow={(h) => dlg.open((c) => <Modal wide title={`Version ${h.version}, ${h.action.toLowerCase()}`} onClose={c}><Note>This is a saved copy. It cannot be changed.</Note><Facts items={[["Status", h.snapshot.status], ["Area", h.snapshot.area]]} />{["work_done", "exceptions", "conclusion"].map((k) => h.snapshot[k] && <div key={k} className="mt-4"><h3 className="font-semibold capitalize">{k.replace("_", " ")}</h3><p className="whitespace-pre-wrap">{h.snapshot[k]}</p></div>)}</Modal>)} cols={[{ key: "action", label: "Step" }, { key: "user", label: "By" }, { key: "version", label: "Version" }, { key: "created_at", label: "When", render: (r) => when(r.created_at) }, { key: "comment", label: "Comment", wide: true }]} />
      </div>)}</Load>
    </Modal>
  );
}
