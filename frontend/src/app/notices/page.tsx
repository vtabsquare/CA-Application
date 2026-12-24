"use client";
import { useState } from "react";
import { AiRun } from "@/components/ai";
import { Badge, Button, Facts, Field, FormModal, Load, Modal, Note, Page, Table, Tabs, useAct, useDialog } from "@/components/ui";
import { api, day, Row, useApi, useCan, useLookups } from "@/lib/api";

export default function Notices() {
  const q = useApi("/notices"), l = useLookups(), can = useCan(), w = can("notices.write"), dlg = useDialog(), [sel, setSel] = useState(""), [tab, setTab] = useState("Notices");
  const n = q.data?.items.find((x: Row) => x.id === sel);
  const fields: Field[] = [{ name: "client_id", label: "Client", type: "select", options: l.clients, required: true }, { name: "category", label: "Category", type: "select", options: ["GST", "Income Tax", "TDS/TCS", "ROC/MCA", "Labour", "Other"], required: true }, { name: "authority", label: "Issued by", required: true }, { name: "reference", label: "Reference number", required: true }, { name: "notice_date", label: "Notice date", type: "date" }, { name: "due_on", label: "Reply due", type: "date" }, { name: "hearing_on", label: "Hearing date", type: "date" }, { name: "assignee_id", label: "Assigned to", type: "select", options: l.users }, { name: "issue", label: "What it is about", type: "textarea" }, { name: "draft_response", label: "Draft reply", type: "textarea", rows: 8 }];
  const form = (r?: Row) => dlg.open((c) => <FormModal wide title={r ? `Edit ${r.reference}` : "Register notice"} onClose={c} initial={r} fields={r ? fields.slice(1) : fields} onSubmit={(v) => api(r ? `/notices/${r.id}` : "/notices", r ? "PUT" : "POST", { ...Object.fromEntries(fields.map((f) => [f.name, v[f.name]])), client_id: r?.client_id || v.client_id, document_id: r?.document_id || null })} done="Notice saved." />);
  return (
    <Page title="Notices" note="Register, reply, review and record submission." actions={w && <Button kind="primary" onClick={() => form()}>Register notice</Button>}>
      <Tabs tabs={["Notices", ...(can("ai.execute") ? ["AI"] : [])]} value={tab} onChange={setTab} />
      {dlg.node}{n && <Detail n={n} w={w} edit={() => form(n)} onClose={() => setSel("")} />}
      {tab === "AI" ? <AiRun agent="notice" /> : <Load q={q}><Table rows={q.data?.items || []} onRow={(r) => setSel(r.id)} empty="No notices registered." filters={[{ key: "status", label: "Any status" }, { key: "category", label: "Any category" }]} cols={[{ key: "reference", label: "Reference" }, { key: "client_id", label: "Client", value: (r) => l.client(r.client_id), render: (r) => l.client(r.client_id) }, { key: "authority", label: "Issued by" }, { key: "category", label: "Category" }, { key: "due_on", label: "Reply due", render: (r) => day(r.due_on) }, { key: "assignee_id", label: "Assigned to", value: (r) => l.user(r.assignee_id), render: (r) => l.user(r.assignee_id) || "Nobody" }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} /></Load>}
    </Page>
  );
}
function Detail({ n, w, edit, onClose }: { n: Row; w: boolean; edit: () => void; onClose: () => void }) {
  const l = useLookups(), can = useCan(), { act, busy } = useAct(), dlg = useDialog(), url = `/notices/${n.id}/action`, ap = can("notices.approve");
  const go = (action: string, ok: string) => act(() => api(url, "POST", { action }), ok);
  return (
    <Modal wide title={n.reference} onClose={onClose}>{dlg.node}
      <Facts items={[["Client", l.client(n.client_id)], ["Issued by", n.authority], ["Status", <Badge key="s">{n.status}</Badge>], ["Notice date", day(n.notice_date)], ["Reply due", day(n.due_on)], ["Hearing", day(n.hearing_on)], ["Assigned to", l.user(n.assignee_id)], ["Approved by", l.user(n.approved_by)], ["Submission", n.submission_ref && `${n.submission_ref}, ${day(n.submitted_on)}`]]} />
      <h3 className="mt-5 font-semibold">What it is about</h3><p className="whitespace-pre-wrap">{n.issue || "Not described yet."}</p>
      <h3 className="mt-5 font-semibold">Reply</h3><p className="whitespace-pre-wrap">{n.draft_response || "Not drafted yet."}</p>
      <div className="mt-5 flex flex-wrap gap-2">
        {w && n.status === "Drafting" && <Button kind="primary" busy={busy} onClick={() => go("submit", "Sent for review.")}>Submit for review</Button>}
        {ap && n.status === "Pending Review" && <Button kind="primary" busy={busy} onClick={() => go("approve", "Reply approved.")}>Approve reply</Button>}
        {ap && ["Pending Review", "Approved"].includes(n.status) && <Button onClick={() => dlg.open((c) => <FormModal title="Send back" onClose={c} fields={[{ name: "note", label: "What needs to change", type: "textarea", required: true }]} onSubmit={(v) => api(url, "POST", { ...v, action: "return" })} done="Sent back." />)}>Send back</Button>}
        {w && n.status === "Approved" && <Button kind="primary" onClick={() => dlg.open((c) => <FormModal title="Record submission" onClose={c} fields={[{ name: "reference", label: "Acknowledgement reference", required: true }, { name: "on", label: "Submitted on", type: "date", required: true }]} onSubmit={(v) => api(url, "POST", { ...v, action: "submitted" })} done="Submission recorded." />)}>Record submission</Button>}
        {w && n.status === "Submitted" && <Button busy={busy} onClick={() => go("close", "Notice closed.")}>Close notice</Button>}
        {w && n.status !== "Closed" && <Button onClick={edit}>Edit</Button>}
      </div>
      {n.status === "Approved" && <div className="mt-4"><Note>Submit the reply on the authority&apos;s portal yourself, then record the acknowledgement here.</Note></div>}
    </Modal>
  );
}
