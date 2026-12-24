"use client";
import { useState } from "react";
import { ENTITY, Obligations } from "@/components/shared";
import { Badge, Button, Facts, Field, Form, FormModal, Load, Modal, Note, Page, Table, Tabs, useDialog, useToast } from "@/components/ui";
import { api, day, fyList, Row, thisFy, useApi, useCan, useLookups, useRefresh, when } from "@/lib/api";

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export default function Compliance() {
  const [tab, setTab] = useState("Calendar"), can = useCan(), dlg = useDialog(), l = useLookups(), toast = useToast();
  return (
    <Page title="Compliance calendar" note="Due dates come only from rules your firm has checked and approved." actions={can("compliance.write") && <Button kind="primary" onClick={() => dlg.open((c) => <FormModal title="Generate compliance items" note="Running this again does not create duplicates." submit="Generate" onClose={c} initial={{ y: thisFy() }} fields={[{ name: "client_id", label: "Client", type: "select", options: l.clients, required: true }, { name: "y", label: "Financial year", type: "select", options: fyList(), required: true }]} onSubmit={async (v) => { const r = await api("/compliance/generate", "POST", { client_id: v.client_id, financial_year: v.y }); if (!r.rules_used.length) throw new Error("No approved rules apply to this client. Check the rule library, and the client's GSTIN, TAN and CIN."); toast(`${r.created} items created, ${r.updated} due dates changed.`); }} />)}>Generate items</Button>}>
      {dlg.node}<Tabs tabs={["Calendar", "Rule library"]} value={tab} onChange={setTab} />
      {tab === "Calendar" ? <Obligations /> : <Rules />}
    </Page>
  );
}
const describe = (s: Row) => s.type === "monthly" ? `Day ${s.day}, ${s.months_after ? `${s.months_after} month${s.months_after > 1 ? "s" : ""} after the period` : "same month"}${s.special ? `. Exceptions: ${Object.entries(s.special as Record<string, number[]>).map(([m, [mm, d]]) => `${MON[+m - 1]} due ${d} ${MON[mm - 1]}`).join(", ")}` : ""}` : s.items.map((i: Row) => `${i.period}: ${i.day} ${MON[i.month - 1]}${i.year ? " next year" : ""}`).join(", ");
/** "Q1 = 31/07, Q4 = 31/05 next" to the schedule the server stores. */
const readDates = (t: string) => t.split(/[\n,]+/).map((x) => x.trim()).filter(Boolean).map((x) => { const m = x.match(/^(.+?)\s*=\s*(\d{1,2})\/(\d{1,2})(\s+next)?$/i); if (!m) throw new Error(`Could not read "${x}". Write it like Q1 = 31/07, or Annual = 31/10 next.`); return { period: m[1], day: +m[2], month: +m[3], year: m[4] ? 1 : 0 }; });
function Rules() {
  const q = useApi<Row[]>("/compliance/rules"), can = useCan(), w = can("compliance.rules"), dlg = useDialog();
  const fields: Field[] = [{ name: "code", label: "Code", required: true, help: "Using an existing code makes a new version" }, { name: "name", label: "Name", required: true }, { name: "category", label: "Category", type: "select", required: true, options: ["GST", "Income Tax", "TDS/TCS", "ROC/MCA", "Payroll", "Other"] }, { name: "authority", label: "Authority" }, { name: "entity", label: "Only for entity type", type: "select", options: ENTITY, help: "None means every type" }, { name: "needs", label: "Only if the client has a", type: "select", options: ["GSTIN", "TAN", "CIN"] }, { name: "type", label: "Repeats", type: "select", required: true, options: [{ value: "monthly", label: "Every month" }, { value: "dates", label: "On set dates" }] },
    { name: "day", label: "Due day", type: "number", step: "1", required: true, show: (v) => v.type === "monthly" }, { name: "after", label: "Months after the period", type: "number", step: "1", show: (v) => v.type === "monthly" }, { name: "dates", label: "Dates", type: "textarea", required: true, show: (v) => v.type === "dates", help: "One per line, like Q1 = 31/07. Add the word next for the following calendar year." }, { name: "effective_from", label: "Applies from", type: "date", required: true }, { name: "effective_to", label: "Applies to", type: "date" }, { name: "source", label: "Official source", required: true, full: true, help: "Notification, section or portal page you checked" }, { name: "notes", label: "Notes", type: "textarea" }];
  const form = (r?: Row) => dlg.open((c) => <FormModal wide title={r ? `New version of ${r.code}` : "Add rule"} onClose={c} fields={fields} done="Saved as a draft. Approve it before it is used." initial={r ? { ...r, entity: r.entity_types.length === 1 ? r.entity_types[0] : "", type: r.schedule.type, day: r.schedule.day, after: r.schedule.months_after, dates: r.schedule.items?.map((i: Row) => `${i.period} = ${i.day}/${i.month}${i.year ? " next" : ""}`).join("\n") } : { type: "monthly", after: 1 }}
    onSubmit={(v) => api("/compliance/rules", "POST", { ...Object.fromEntries(["code", "name", "category", "authority", "needs", "effective_from", "effective_to", "source", "notes"].map((k) => [k, v[k]])), entity_types: v.entity ? [v.entity] : r && r.entity_types.length > 1 ? r.entity_types : [], schedule: v.type === "monthly" ? { type: "monthly", day: +v.day, months_after: +(v.after ?? 1), ...(r?.schedule.special ? { special: r.schedule.special } : {}) } : { type: "dates", items: readDates(v.dates) } })} />);
  return (
    <Load q={q}>{dlg.node}<Note tone="warn">The starter rules are examples to check, not legal advice. Confirm each date against the official notification before approving it. Extensions and changes need a new version.</Note>
      <Table title="Rules" rows={q.data || []} filters={[{ key: "status", label: "Any status" }, { key: "category", label: "Any category" }]} right={w && <Button small kind="primary" onClick={() => form()}>Add rule</Button>} onRow={(r) => dlg.open((c) => <Rule r={r} w={w} onClose={c} edit={() => form(r)} />)} cols={[{ key: "name", label: "Rule" }, { key: "category", label: "Category" }, { key: "s", label: "Due", wide: true, value: (r) => describe(r.schedule), render: (r) => describe(r.schedule) }, { key: "needs", label: "Needs" }, { key: "version", label: "Version", right: true }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} />
    </Load>
  );
}
function Rule({ r, w, onClose, edit }: { r: Row; w: boolean; onClose: () => void; edit: () => void }) {
  const toast = useToast(), refresh = useRefresh(), l = useLookups(), approve = r.status !== "Approved";
  return (
    <Modal wide title={r.name} onClose={onClose}>
      <Facts items={[["Code", r.code], ["Version", r.version], ["Status", <Badge key="s">{r.status}</Badge>], ["Authority", r.authority], ["Applies to", r.entity_types.join(", ") || "Every entity type"], ["Needs", r.needs], ["Applies from", day(r.effective_from)], ["Applies to date", day(r.effective_to)], ["Approved by", r.approved_by && `${l.user(r.approved_by)}, ${when(r.approved_at)}`]]} />
      <p className="mt-4"><strong>Due:</strong> {describe(r.schedule)}</p><p className="mt-2"><strong>Source:</strong> {r.source}</p>{r.notes && <p className="mt-2 whitespace-pre-wrap">{r.notes}</p>}
      {w && r.status !== "Superseded" && <div className="mt-5 border-t border-line pt-4"><Form submit={approve ? "Approve rule" : "Suspend rule"} fields={[{ name: "reason", label: approve ? "How did you check this rule?" : "Reason for suspending", type: "textarea", required: true }]} onSubmit={async (v) => { const x = await api(`/compliance/rules/${r.id}`, "POST", { action: approve ? "approve" : "suspend", reason: v.reason }); toast(approve ? "Rule approved. Generate items to use it." : `Rule suspended. ${x.open_obligations} open items still use its dates.`); refresh(); onClose(); }} /><Button onClick={edit}>Make a new version</Button></div>}
    </Modal>
  );
}
