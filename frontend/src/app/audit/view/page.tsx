"use client";
import { useEffect, useState } from "react";
import { AiRun } from "@/components/ai";
import { ImportModal, importCols } from "@/components/shared";
import { Badge, Button, Card, Empty, Facts, Field, Form, FormModal, Input, Load, Modal, Note, Page, Table, Tabs, useAct, useDialog } from "@/components/ui";
import { Workpapers } from "@/components/workpapers";
import { api, day, inr, inr2, Row, useApi, useCan, useLookups, useParam, when } from "@/lib/api";

const TABS = ["Overview", "Planning", "Risks", "Procedures", "Books", "Exceptions", "Sampling", "Working papers", "Observations", "Report", "AI"];
const ASSERT = ["Occurrence", "Completeness", "Accuracy", "Cut-off", "Classification", "Existence", "Rights and obligations", "Valuation", "Presentation"];
const fyOf = (to: string) => { const y = +to.slice(0, 4), m = +to.slice(5, 7), s = m >= 4 ? y : y - 1; return `${s}-${String(s + 1).slice(2)}`; };

export default function AuditView() {
  const id = useParam("id"), t = useParam("tab"), wp = useParam("wp"), q = useApi(`/audits/${id || "none"}`), a = q.data, l = useLookups(), can = useCan();
  const [tab, setTab] = useState(TABS.includes(t) ? t : "Overview");
  useEffect(() => { if (TABS.includes(t)) setTab(t); }, [t]);
  const open = !!a && a.status !== "Closed";
  const p = { a: a as Row, prep: open && can("audit_workpapers.prepare"), write: open && can("audits.write") };
  return (
    <Page title={a ? <span className="flex flex-wrap items-center gap-2">{l.client(a.client_id)}<Badge>{a.status}</Badge></span> : "Audit"} note={a && `${a.audit_type}, ${day(a.period_from)} to ${day(a.period_to)}, ${a.engagement.ref}`} back={{ href: "/audit/", label: "Audit Studio" }}>
      <Load q={q}>{a && <>
        <Tabs tabs={can("ai.execute") ? TABS : TABS.slice(0, -1)} value={tab} onChange={setTab} />
        {!open && <Note>This audit is signed off and closed. Its records are read-only.</Note>}
        {tab === "Overview" && <Overview {...p} go={setTab} />}
        {tab === "Planning" && <Planning {...p} />}
        {tab === "Risks" && <Items {...p} kind="risks" />}
        {tab === "Procedures" && <Items {...p} kind="procedures" />}
        {tab === "Books" && <Books {...p} />}
        {tab === "Exceptions" && <Exceptions {...p} />}
        {tab === "Sampling" && <Sampling {...p} />}
        {tab === "Working papers" && <Workpapers {...p} openId={wp} />}
        {tab === "Observations" && <Items {...p} kind="observations" />}
        {tab === "Report" && <Report {...p} />}
        {tab === "AI" && <AiRun agent="audit" audit={a.id} />}
      </>}</Load>
    </Page>
  );
}
type P = { a: Row; prep: boolean; write: boolean };

function Overview({ a, write, go }: P & { go: (t: string) => void }) {
  const p = a.progress, { act, busy } = useAct();
  const steps: [string, string, string][] = [["Planning", "Independence and materiality", a.status === "Planning" ? "Not confirmed" : "Confirmed"], ["Procedures", "Procedures done", `${p.procedures_done} of ${p.procedures}`], ["Exceptions", "Exceptions to review", `${p.exceptions_open} of ${p.exceptions}`], ["Working papers", "Working papers approved", `${p.workpapers_approved} of ${p.workpapers}`], ["Working papers", "Review notes open", String(p.notes_open)], ["Observations", "Observations open", String(p.observations_open)]];
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{steps.map(([t, label, v]) => <button key={label} onClick={() => go(t)} className="rounded-lg border border-line bg-white p-3.5 text-left hover:border-teal"><span className="block text-mute">{label}</span><span className="block text-[20px] font-semibold">{v}</span></button>)}</div>
      <Card title="Engagement" right={write && a.status === "Planning" && <Button kind="primary" small busy={busy} onClick={() => act(() => api(`/audits/${a.id}/start`, "POST"), "Fieldwork has started.")}>Start fieldwork</Button>}>
        <Facts items={[["Framework", a.framework], ["Overall materiality", inr(a.overall_materiality)], ["Performance materiality", inr(a.performance_materiality)], ["Benchmark", a.benchmark && `${a.materiality_pct}% of ${a.benchmark}`], ["Engagement", a.engagement.title], ["Status", a.status]]} />
        {a.materiality_reason && <p className="mt-4">{a.materiality_reason}</p>}
      </Card>
    </div>
  );
}

function Planning({ a, write }: P) {
  const { act } = useAct();
  const labels = a.check_labels as Record<string, string>;
  if (!write) return <Card title="Plan"><Facts items={[...Object.entries(labels).map(([k, v]) => [v, a.checks?.[k] ? "Yes" : "Not confirmed"] as [string, string]), ["Overall materiality", inr(a.overall_materiality)], ["Performance materiality", inr(a.performance_materiality)]]} /><p className="mt-4 whitespace-pre-wrap">{a.plan}</p></Card>;
  const fields: Field[] = [...Object.entries(labels).map(([k, label]) => ({ name: "c_" + k, label, type: "checkbox" as const })), { name: "framework", label: "Reporting framework" }, { name: "benchmark", label: "Materiality benchmark", help: "For example, revenue or profit before tax" }, { name: "period_from", label: "Period from", type: "date", required: true }, { name: "period_to", label: "Period to", type: "date", required: true }, { name: "benchmark_amount", label: "Benchmark amount (₹)", type: "number" }, { name: "materiality_pct", label: "Overall materiality (%)", type: "number" }, { name: "performance_pct", label: "Performance materiality (% of overall)", type: "number" }, { name: "materiality_reason", label: "Why this materiality", type: "textarea" }, { name: "plan", label: "Scope and audit plan", type: "textarea", rows: 10 }];
  return (
    <Card title="Audit plan">
      <Form wide submit="Save plan" fields={fields} initial={{ ...a, ...Object.fromEntries(Object.keys(labels).map((k) => ["c_" + k, !!a.checks?.[k]])) }}
        onSubmit={(v) => { const d: Row = { checks: {} }; for (const f of fields) if (f.name.startsWith("c_")) d.checks[f.name.slice(2)] = !!v[f.name]; else if (v[f.name] !== undefined) d[f.name] = v[f.name]; return api(`/audits/${a.id}`, "PUT", d).then(() => act(async () => {}, "Plan saved.")); }}>
        {(v) => <p className="mt-4 rounded-md bg-page p-3">Overall materiality is <strong>{inr((Number(v.benchmark_amount) || 0) * (Number(v.materiality_pct) || 0) / 100)}</strong> and performance materiality is <strong>{inr((Number(v.benchmark_amount) || 0) * (Number(v.materiality_pct) || 0) * (Number(v.performance_pct) || 0) / 10000)}</strong>.</p>}
      </Form>
    </Card>
  );
}

function Items({ a, prep, write, kind }: P & { kind: "risks" | "procedures" | "observations" }) {
  const q = useApi<Row[]>(`/audits/${a.id}/items/${kind}`), o = useApi("/audits/options"), l = useLookups(), dlg = useDialog(), edit = kind === "risks" ? write : prep;
  const area: Field = { name: "area", label: "Area", type: "select", options: o.data?.areas, required: true }, asr: Field = { name: "assertion", label: "Assertion", type: "select", options: ASSERT };
  const spec = {
    risks: { one: "risk", title: "Assessed risks", first: { level: "Medium" }, fields: [area, asr, { name: "level", label: "Level", type: "select", options: ["Low", "Medium", "High", "Significant"], required: true }, { name: "description", label: "Risk", type: "textarea", required: true }, { name: "response", label: "Planned response", type: "textarea" }] as Field[], cols: [{ key: "description", label: "Risk", wide: true }, { key: "area", label: "Area" }, { key: "assertion", label: "Assertion" }, { key: "response", label: "Response", wide: true }, { key: "level", label: "Level", render: (r: Row) => <Badge>{r.level}</Badge> }] },
    procedures: { one: "procedure", title: "Audit programme", first: { status: "Not started" }, fields: [area, asr, { name: "title", label: "Procedure", required: true, full: true }, { name: "assignee_id", label: "Assigned to", type: "select", options: l.users }, { name: "status", label: "Status", type: "select", options: ["Not started", "In progress", "Done", "Not applicable"], required: true }, { name: "result", label: "Result", type: "textarea", help: "Required when the procedure is done or not applicable" }] as Field[], cols: [{ key: "title", label: "Procedure", wide: true }, { key: "area", label: "Area" }, { key: "assertion", label: "Assertion" }, { key: "assignee_id", label: "Assigned to", value: (r: Row) => l.user(r.assignee_id), render: (r: Row) => l.user(r.assignee_id) || "Nobody" }, { key: "result", label: "Result" }, { key: "status", label: "Status", render: (r: Row) => <Badge>{r.status}</Badge> }] },
    observations: { one: "observation", title: "Observations", first: { severity: "Medium", status: "Open" }, fields: [area, { name: "severity", label: "Severity", type: "select", options: ["Low", "Medium", "High"], required: true }, { name: "title", label: "Title", required: true, full: true }, { name: "detail", label: "What was found", type: "textarea", rows: 4 }, { name: "recommendation", label: "Recommendation", type: "textarea" }, { name: "management_response", label: "Management response", type: "textarea" }, { name: "status", label: "Status", type: "select", options: ["Open", "Response received", "Resolved", "Reported"], required: true }] as Field[], cols: [{ key: "title", label: "Observation", wide: true }, { key: "area", label: "Area" }, { key: "severity", label: "Severity", render: (r: Row) => <Badge>{r.severity}</Badge> }, { key: "management_response", label: "Management response", wide: true }, { key: "status", label: "Status", render: (r: Row) => <Badge>{r.status}</Badge> }] },
  }[kind];
  const form = (r?: Row) => dlg.open((c) => <FormModal wide title={`${r ? "Edit" : "Add"} ${spec.one}`} onClose={c} initial={r || spec.first} fields={spec.fields} done="Saved." onSubmit={(v) => { const d = Object.fromEntries(spec.fields.map((f) => [f.name, v[f.name]])); return api(`/audits/${a.id}/items/${kind}${r ? "/" + r.id : ""}`, r ? "PUT" : "POST", d); }} />);
  return <Load q={q}>{dlg.node}<Table title={spec.title} rows={q.data || []} cols={spec.cols} onRow={edit ? form : undefined} filters={[{ key: "area", label: "Any area" }]} empty={`No ${kind} recorded yet.`} right={edit && <Button small kind="primary" onClick={() => form()}>Add {spec.one}</Button>} /></Load>;
}

const GL = [{ key: "row_no", label: "Row" }, { key: "date", label: "Date", render: (r: Row) => day(r.date) }, { key: "voucher_no", label: "Voucher" }, { key: "voucher_type", label: "Type" }, { key: "account", label: "Account" }, { key: "party", label: "Party" }, { key: "narration", label: "Narration", wide: true }, { key: "debit", label: "Debit", right: true, render: (r: Row) => inr2(r.debit) }, { key: "credit", label: "Credit", right: true, render: (r: Row) => inr2(r.credit) }];
const TB = [{ key: "account", label: "Account" }, { key: "group", label: "Group" }, { key: "debit", label: "Debit", right: true, render: (r: Row) => inr2(r.debit) }, { key: "credit", label: "Credit", right: true, render: (r: Row) => inr2(r.credit) }];

function Books({ a }: P) {
  const [kind, setKind] = useState("gl"), [text, setText] = useState(""), [find, setFind] = useState(""), [at, setAt] = useState(0), can = useCan(), dlg = useDialog(), { act, busy } = useAct();
  const q = useApi(`/audits/${a.id}/ledger?kind=${kind}&q=${encodeURIComponent(find)}&offset=${at}`), im = useApi(`/imports?client_id=${a.client_id}&kind=tb,gl`), d = q.data;
  const load = (k: string) => dlg.open((c) => <ImportModal kind={k} client={a.client_id} period={fyOf(a.period_to)} audit={a.id} onClose={c} />);
  return (
    <div className="space-y-4">{dlg.node}
      {a.status !== "Closed" && can("accounting.import") && <div className="flex flex-wrap gap-2"><Button kind="primary" onClick={() => load("gl")}>Import general ledger</Button><Button onClick={() => load("tb")}>Import trial balance</Button><Button busy={busy} onClick={() => act(() => api(`/demo-integrations/clients/${a.client_id}/mock-sync`, "POST", { source: "Tally Prime" }), (x) => `[DEMO MOCK] Synced ${x.records_preview.vouchers} vouchers from Tally (${x.sync_id})`)}>Sync Tally Prime [DEMO MOCK]</Button></div>}
      <Card flush title={kind === "gl" ? "General ledger" : "Trial balance"} right={<form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setAt(0); setFind(text); }}><select aria-label="Book" className="input !w-auto" value={kind} onChange={(e) => { setKind(e.target.value); setAt(0); }}><option value="gl">General ledger</option><option value="tb">Trial balance</option></select><input aria-label="Find account, party or voucher" placeholder="Account, party or voucher" className="input !w-52" value={text} onChange={(e) => setText(e.target.value)} /><Button type="submit">Find</Button></form>}>
        <Load q={q}>{d && (d.items.length ? <><Table search={false} pageSize={100} rows={d.items} cols={kind === "gl" ? GL : TB} /><div className="flex items-center justify-end gap-2 px-4 py-2 text-mute"><span>{at + 1} to {at + d.items.length} of {d.total}{d.batch && `, from ${d.batch.filename}`}</span><Button small disabled={!at} onClick={() => setAt(Math.max(0, at - 100))}>Previous</Button><Button small disabled={at + 100 >= d.total} onClick={() => setAt(at + 100)}>Next</Button></div></> : <Empty>{d.batch ? "No entries match." : `Nothing imported for ${fyOf(a.period_to)} yet.`}</Empty>)}</Load>
      </Card>
      <Load q={im}><Table title="Import history" search={false} rows={im.data?.items || []} cols={importCols} /></Load>
    </div>
  );
}

const SET: Record<string, string> = { journal_min: "Manual journal from (₹)", round_min: "Round amounts from (₹)", round_unit: "Round to the nearest (₹)", cash_limit: "Cash payment limit (₹)", movement_times: "Month above usual by (times)", outlier_sigma: "Outlier distance (standard deviations)", mismatch_tolerance: "Ledger and trial balance tolerance (₹)" };
function Exceptions({ a, prep }: P) {
  const q = useApi<Row[]>(`/audits/${a.id}/exceptions`), o = useApi("/audits/options"), dlg = useDialog(), { act, busy } = useAct();
  const run = (params: Row = {}) => api(`/audits/${a.id}/analyse`, "POST", { params });
  const said = (r: Row) => `Tested ${r.ledger_lines} ledger lines and ${r.tb_lines} trial balance lines. ${r.exceptions} exceptions, ${r.new} new.`;
  return (
    <Load q={q}>{dlg.node}
      <Table title="Exceptions" rows={q.data || []} onRow={(r) => dlg.open((c) => <Exception a={a} e={r} prep={prep} onClose={c} />)} filters={[{ key: "status", label: "Any status" }, { key: "severity", label: "Any severity" }, { key: "rule_name", label: "Any test" }]}
        empty="No exceptions. Import the books, then run the tests."
        right={prep && <><Button small onClick={() => dlg.open((c) => <FormModal wide title="Test settings" note="Set these to suit the client's size. The settings used are saved in the activity log." onClose={c} submit="Run with these settings" initial={o.data?.defaults} fields={Object.entries(SET).map(([name, label]) => ({ name, label, type: "number", required: true }))} onSubmit={async (v) => { const r = await run(v); act(async () => {}, said(r)); }} />)}>Settings</Button><Button small kind="primary" busy={busy} onClick={() => act(() => run(), said)}>Run tests</Button></>}
        cols={[{ key: "title", label: "Exception", wide: true }, { key: "rule_name", label: "Test" }, { key: "amount", label: "Amount", right: true, render: (r) => inr2(r.amount) }, { key: "severity", label: "Severity", render: (r) => <Badge>{r.severity}</Badge> }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} />
      <p className="mt-2 text-mute">An exception is something to enquire into. It is not a finding of error or fraud.</p>
    </Load>
  );
}
function Exception({ a, e, prep, onClose }: { a: Row; e: Row; prep: boolean; onClose: () => void }) {
  const src = useApi(`/audits/${a.id}/ledger?kind=${e.source === "tb" ? "tb" : "gl"}&ids=${(e.source_ids || []).slice(0, 100).join(",") || "none"}`), l = useLookups(), { act } = useAct();
  return (
    <Modal wide title={e.title} onClose={onClose}>
      <p className="mb-4">{e.explanation}</p>
      <Facts items={[["Test", e.rule_name], ["Amount", inr2(e.amount)], ["Severity", <Badge key="s">{e.severity}</Badge>], ["Status", <Badge key="t">{e.status}</Badge>], ["Reviewed by", e.reviewed_by && `${l.user(e.reviewed_by)}, ${when(e.reviewed_at)}`]]} />
      {e.note && <p className="mt-4 whitespace-pre-wrap rounded-md bg-page p-3">{e.note}</p>}
      <div className="my-5"><Load q={src}><Table title="Source entries" search={false} rows={src.data?.items || []} cols={e.source === "tb" ? TB : GL} empty="This test compares totals, so there is no single entry behind it." /></Load></div>
      {prep && <Form submit="Save review" initial={{ status: e.status === "Open" ? "" : e.status, note: e.note }} fields={[{ name: "status", label: "Outcome", type: "select", required: true, options: ["Explained", "Investigated", "Unresolved", "Escalated"], help: "Escalating notifies the manager and partner" }, { name: "note", label: "What you checked and found", type: "textarea", required: true }]} onSubmit={async (v) => { await api(`/audits/${a.id}/exceptions/${e.id}`, "POST", v); act(async () => {}, "Review saved."); onClose(); }} />}
    </Modal>
  );
}

const METHOD: Record<string, string> = { random: "Random", systematic: "Every nth entry", value: "Largest amounts", risk: "Flagged entries first", manual: "Chosen by hand" };
function Sampling({ a, prep }: P) {
  const q = useApi<Row[]>(`/audits/${a.id}/samples`), ac = useApi(`/audits/${a.id}/accounts`), dlg = useDialog(), [sel, setSel] = useState(""), l = useLookups();
  const s = q.data?.find((x) => x.id === sel);
  return (
    <Load q={q}>{dlg.node}{s && <Sample a={a} s={s} prep={prep} onClose={() => setSel("")} />}
      <Table title="Samples" rows={q.data || []} onRow={(r) => setSel(r.id)} empty="No samples yet." right={prep && <Button small kind="primary" onClick={() => dlg.open((c) => <FormModal wide title="Select a sample" note="The method, seed and population are saved so the selection can be repeated." onClose={c} submit="Select" initial={{ method: "random", size: 25 }} done="Sample selected."
        fields={[{ name: "name", label: "Name", required: true }, { name: "method", label: "Method", type: "select", required: true, options: Object.entries(METHOD).filter(([k]) => k !== "manual").map(([value, label]) => ({ value, label })) }, { name: "account", label: "Account", type: "select", options: ac.data?.accounts, help: "None means all accounts" }, { name: "voucher_type", label: "Voucher type", type: "select", options: ac.data?.voucher_types }, { name: "size", label: "Number of entries", type: "number", step: "1", required: true }, { name: "min_value", label: "Minimum amount (₹)", type: "number" }, { name: "seed", label: "Seed", type: "number", step: "1", help: "Leave blank for a new one", show: (v) => ["random", "systematic"].includes(v.method) }, { name: "exclusions", label: "Exclusions and reasons", type: "textarea" }]} onSubmit={(v) => api(`/audits/${a.id}/samples`, "POST", v)} />)}>Select sample</Button>}
        cols={[{ key: "name", label: "Sample" }, { key: "method", label: "Method", render: (r) => METHOD[r.method] }, { key: "population", label: "Population", wide: true }, { key: "n", label: "Entries", right: true, value: (r) => r.items.length, render: (r) => `${r.items.length} of ${r.population_count}` }, { key: "t", label: "Tested", right: true, value: (r) => Object.keys(r.results || {}).length, render: (r) => Object.keys(r.results || {}).length }, { key: "approved_by", label: "Approved by", render: (r) => l.user(r.approved_by) || "Not approved" }]} />
    </Load>
  );
}
function Sample({ a, s, prep, onClose }: { a: Row; s: Row; prep: boolean; onClose: () => void }) {
  const can = useCan(), { act, busy } = useAct(), dlg = useDialog(), url = `/audits/${a.id}/samples/${s.id}`;
  const rows = s.items.map((i: Row) => ({ ...i, result: s.results?.[i.id]?.result || "", note: s.results?.[i.id]?.note || "" }));
  const bad = rows.filter((r: Row) => r.result === "Exception");
  return (
    <Modal wide title={s.name} onClose={onClose}>{dlg.node}
      <Facts items={[["Method", METHOD[s.method]], ["Population", s.population], ["Population value", inr2(s.population_value)], ["Seed", s.params.seed ?? "Not used"], ["Exceptions found", `${bad.length}, worth ${inr2(bad.reduce((t: number, r: Row) => t + Number(r.amount), 0))}`], ["Exclusions", s.exclusions]]} />
      <div className="mt-5"><Table title="Entries" rows={rows} cols={[{ key: "date", label: "Date", render: (r) => day(r.date) }, { key: "voucher_no", label: "Voucher" }, { key: "account", label: "Account", render: (r) => <>{r.account}<span className="block text-mute">{r.party}</span></> }, { key: "amount", label: "Amount", right: true, render: (r) => inr2(r.amount) }, { key: "result", label: "Result", render: (r) => r.result ? <><Badge>{r.result}</Badge>{r.note && <span className="block text-mute">{r.note}</span>}</> : "Not tested" },
        ...(prep ? [{ key: "x", label: "", render: (r: Row) => <span className="inline-flex gap-1.5"><Button small busy={busy} onClick={() => act(() => api(url + "/result", "POST", { item_id: r.id, result: "Agreed" }))}>Agrees</Button><Button small onClick={() => dlg.open((c) => <FormModal title={`Record a problem with ${r.voucher_no}`} onClose={c} fields={[{ name: "result", label: "Result", type: "select", options: [{ value: "Exception", label: "Exception found" }, { value: "Not available", label: "Evidence not available" }], required: true }, { name: "note", label: "What was found", type: "textarea", required: true }]} onSubmit={(v) => api(url + "/result", "POST", { ...v, item_id: r.id })} />)}>Problem</Button></span> }] : [])]} /></div>
      {!s.approved_by && a.status !== "Closed" && can("audit_workpapers.review") && <div className="mt-4 text-right"><Button kind="primary" busy={busy} onClick={() => act(() => api(url + "/approve", "POST"), "Sample approved.")}>Approve sample</Button></div>}
    </Modal>
  );
}

function Report({ a, write }: P) {
  const q = useApi(`/audits/${a.id}/reports`), l = useLookups(), can = useCan(), { act, busy } = useAct(), dlg = useDialog(), [sel, setSel] = useState(""), [body, setBody] = useState<string>();
  const list: Row[] = q.data?.reports || [], r = list.find((x) => x.id === sel) || list[0], left: string[] = q.data?.blockers || [];
  const pick = (id: string) => { setSel(id); setBody(undefined); };
  return (
    <Load q={q}>{dlg.node}
      {a.status !== "Closed" && <Note tone={left.length ? "warn" : "info"}>{left.length ? <>Still to do before sign-off: {left.join("; ").toLowerCase()}.</> : "All audit work is reviewed. The report can be signed once the professional completes it."}</Note>}
      <Card title={r ? `${r.title}, version ${r.version}` : "Report"} right={<span className="no-print flex flex-wrap gap-2">
        {list.length > 1 && <select aria-label="Version" className="input !w-auto" value={r?.id} onChange={(e) => pick(e.target.value)}>{list.map((x) => <option key={x.id} value={x.id}>Version {x.version}</option>)}</select>}
        {write && <Button small busy={busy} onClick={async () => { const n = await act(() => api(`/audits/${a.id}/reports/draft`, "POST"), "Draft built from the audit records."); if (n) pick(n.id); }}>{r ? "Build a new version" : "Build draft from records"}</Button>}
        {r && <Button small onClick={() => window.print()}>Print</Button>}
        {r?.status === "Draft" && write && <Button small kind="primary" busy={busy} disabled={body === undefined || body === r.body} onClick={async () => { if (await act(() => api(`/audit-reports/${r.id}`, "PUT", { title: r.title, body }), "Report saved.")) setBody(undefined); }}>Save</Button>}
        {r?.status === "Draft" && a.status !== "Closed" && can("audit_reports.sign") && <Button small disabled={body !== undefined && body !== r.body} onClick={() => dlg.open((c) => <FormModal title="Record sign-off" note="This records that you have signed the report as the responsible professional. The app does not sign or certify anything. The audit is then closed." onClose={c} submit="Record sign-off" fields={[{ name: "membership_no", label: "ICAI membership number", required: true }, { name: "udin", label: "UDIN", help: "18 characters, from the ICAI portal" }, { name: "confirm", label: "I have reviewed this report and signed it", type: "checkbox" }]} onSubmit={(v) => api(`/audit-reports/${r.id}/sign`, "POST", v)} done="Sign-off recorded. The audit is closed." />)}>Record sign-off</Button>}
        {a.status !== "Closed" && can("audit_reports.sign") && <Button small busy={busy} onClick={() => act(() => api(`/demo-integrations/audits/${a.id}/mock-esign`, "POST"), (x) => `[DEMO MOCK] e-Signed with DSC (${x.certificate_id})`)}>e-Sign with DSC [DEMO MOCK]</Button>}
      </span>}>
        {!r ? <Empty>No report yet. Build a draft from the working papers and observations.</Empty> : <>
          {r.status === "Signed" && <p className="mb-4">Signed by {l.user(r.signed_by)} on {when(r.signed_at)}, member {r.membership_no}{r.udin && `, UDIN ${r.udin}`}.</p>}
          {r.status === "Draft" && write ? <><div className="no-print"><Input f={{ name: "body", label: "Report text", type: "textarea", rows: 26, help: "The opinion and any bracketed sections are for the signing professional to write." }} value={body ?? r.body} set={(v) => setBody(String(v))} /></div><pre className="hidden whitespace-pre-wrap font-sans print:block">{body ?? r.body}</pre></> : <pre className="whitespace-pre-wrap font-sans">{r.body}</pre>}
        </>}
      </Card>
    </Load>
  );
}
