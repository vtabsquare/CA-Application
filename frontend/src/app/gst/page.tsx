"use client";
import { useState } from "react";
import { AiRun } from "@/components/ai";
import { ImportModal, importCols, Obligations } from "@/components/shared";
import { Badge, Button, Card, Facts, Field, FormModal, Input, Load, Page, Table, Tabs, useAct, useDialog } from "@/components/ui";
import { api, day, inr2, Row, today, useApi, useCan, useLookups, useParam } from "@/lib/api";

const DEC = ["Follow up supplier", "Accept books", "Accept GSTR-2B", "Defer credit", "No action"];
export default function Gst() {
  const [tab, setTab] = useState("Reconciliation"), can = useCan();
  return <Page title="GST" note="Match the purchase register with GSTR-2B, decide each difference, and track returns."><Tabs tabs={["Reconciliation", "Returns", ...(can("ai.execute") ? ["AI"] : [])]} value={tab} onChange={setTab} />{tab === "Reconciliation" ? <Recons /> : tab === "Returns" ? <Obligations category="GST" title="GST returns" /> : <AiRun agent="gst" />}</Page>;
}
function Recons() {
  const l = useLookups(), can = useCan(), w = can("gst.write"), dlg = useDialog(), [client, setClient] = useState(useParam("client")), [period, setPeriod] = useState(today().slice(0, 7)), [sel, setSel] = useState("");
  const q = useApi(`/gst/reconciliations${client ? `?client_id=${client}` : ""}`), im = useApi(client ? `/imports?client_id=${client}&kind=purchase,gstr2b` : null), c = useApi(client ? `/clients/${client}` : null);
  if (sel) return <Recon id={sel} back={() => setSel("")} />;
  const gst = (c.data?.registrations || []).filter((r: Row) => r.kind === "GSTIN").map((r: Row) => r.value), have = (k: string) => im.data?.items.find((i: Row) => i.kind === k && i.period === period && i.active);
  return (
    <div className="space-y-4">{dlg.node}
      {w && <Card title="New reconciliation">
        <div className="grid gap-4 sm:grid-cols-2 lg:max-w-2xl"><Input f={{ name: "c", label: "Client", type: "select", options: l.clients }} value={client} set={(v) => setClient(String(v))} /><Input f={{ name: "p", label: "Return period", type: "month" }} value={period} set={(v) => setPeriod(String(v))} /></div>
        {client && period && <div className="mt-4 space-y-3">{c.data && <div className="ca-client-context"><span><strong>{c.data.name}</strong><span> {c.data.code} · {gst.length} saved GST registration{gst.length===1?"":"s"}</span></span></div>}
          {[["purchase", "Purchase register"], ["gstr2b", "GSTR-2B"]].map(([k, label]) => <div key={k} className="flex flex-wrap items-center gap-3"><span className="w-40 font-medium">{label}</span><span className="text-mute">{have(k) ? `${have(k).filename}, ${have(k).rows_ok} invoices` : "Not imported for this period"}</span><Button small onClick={() => dlg.open((x) => <ImportModal kind={k} client={client} period={period} onClose={x} />)}>{have(k) ? "Replace" : "Import"}</Button></div>)}
          <Button kind="primary" disabled={!have("purchase") || !have("gstr2b") || !gst.length} onClick={() => dlg.open((x) => <FormModal title="Reconcile" onClose={x} submit="Reconcile" initial={{ gstin: gst[0], tolerance: "1" }} fields={[{ name: "gstin", label: "GSTIN", type: "select", options: gst, required: true }, { name: "tolerance", label: "Allowed difference (₹)", type: "number", required: true }] as Field[]} onSubmit={async (v) => { const r = await api("/gst/reconciliations", "POST", { ...v, client_id: client, period }); setSel(r.id); }} done="Reconciliation finished." />)}>Reconcile</Button>
          {c.data && !gst.length && <p className="text-amber-900">Add a GSTIN on the client record first.</p>}
        </div>}
      </Card>}
      <Load q={q}><Table title="Reconciliations" rows={q.data?.items || []} onRow={(r) => setSel(r.id)} empty="No reconciliations yet. Choose a client and import both files." cols={[{ key: "client_id", label: "Client", value: (r) => l.client(r.client_id), render: (r) => l.client(r.client_id) || "Client" }, { key: "period", label: "Period" }, { key: "gstin", label: "GSTIN" }, { key: "m", label: "Matched", right: true, render: (r) => r.summary.Matched?.count || 0 }, { key: "d", label: "Differences", right: true, render: (r) => Object.entries(r.summary as Row).reduce((t, [k, v]) => t + (k === "Matched" ? 0 : v.count), 0) }, { key: "created_at", label: "Run on", render: (r) => day(r.created_at) }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} /></Load>
      {client && im.data && <Table title="Import history" search={false} rows={im.data.items} cols={importCols} />}
    </div>
  );
}
function Recon({ id, back }: { id: string; back: () => void }) {
  const q = useApi(`/gst/reconciliations/${id}`), d = q.data, l = useLookups(), can = useCan(), dlg = useDialog(), { act, busy } = useAct();
  const w = can("gst.write") && d?.status !== "Approved", left = d?.items.filter((i: Row) => !i.decision).length;
  return (
    <Load q={q}>{dlg.node}{d && <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2"><Button onClick={back}>Back to reconciliations</Button><span className="grow" />{can("gst.approve") && d.status !== "Approved" && <Button kind="primary" busy={busy} disabled={!!left} title={left ? `${left} differences still need a decision` : undefined} onClick={() => act(() => api(`/gst/reconciliations/${id}/approve`, "POST"), "Reconciliation approved.")}>Approve</Button>}</div>
      <Card title={`${l.client(d.client_id)}, ${d.period}`} right={<Badge>{d.status}</Badge>}><Facts items={[["GSTIN", d.gstin], ["Allowed difference", inr2(d.tolerance)], ["Decisions still needed", String(left)]]} /></Card>
      <Table title="Summary" search={false} rows={Object.entries(d.summary as Row).map(([k, v]) => ({ id: k, bucket: k, ...v }))} cols={[{ key: "bucket", label: "Result" }, { key: "count", label: "Invoices", right: true }, { key: "books_tax", label: "Tax in books", right: true, render: (r) => inr2(r.books_tax) }, { key: "portal_tax", label: "Tax in GSTR-2B", right: true, render: (r) => inr2(r.portal_tax) }]} />
      <Table title="Invoices" rows={[...d.items].sort((a: Row, b: Row) => Number(a.bucket === "Matched") - Number(b.bucket === "Matched"))} filters={[{ key: "bucket", label: "Any result" }, { key: "decision", label: "Any decision" }]} cols={[{ key: "supplier", label: "Supplier", render: (r) => <>{r.supplier}<span className="block text-[13px] text-mute">{r.supplier_gstin}</span></> }, { key: "invoice_no", label: "Invoice" }, { key: "bucket", label: "Result", wide: true, render: (r) => <><Badge tone={r.bucket === "Matched" ? "good" : "warn"}>{r.bucket}</Badge><span className="block text-[13px] text-mute">{r.explanation}</span></> }, { key: "books_tax", label: "Tax in books", right: true, render: (r) => inr2(r.books_tax) }, { key: "portal_tax", label: "Tax in GSTR-2B", right: true, render: (r) => inr2(r.portal_tax) }, { key: "decision", label: "Decision", render: (r) => <>{r.decision || "Not decided"}{r.note && <span className="block text-[13px] text-mute">{r.note}</span>}</> },
        ...(w ? [{ key: "x", label: "", render: (r: Row) => r.bucket !== "Matched" && <Button small onClick={() => dlg.open((c) => <FormModal title={`Decide ${r.invoice_no}`} note={r.explanation} onClose={c} initial={r} fields={[{ name: "decision", label: "Decision", type: "select", options: DEC, required: true }, { name: "note", label: "Note", type: "textarea" }]} onSubmit={(v) => api(`/gst/items/${r.id}`, "POST", { decision: v.decision, note: v.note || "" })} done="Decision saved." />)}>Decide</Button> }] : [])]} />
    </div>}</Load>
  );
}
