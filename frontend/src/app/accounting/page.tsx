"use client";
import { useState } from "react";
import { AiRun } from "@/components/ai";
import { Bars } from "@/components/charts";
import { ImportModal, importCols } from "@/components/shared";
import { Badge, Button, Card, Empty, Form, Load, Modal, Note, Page, Table, useAct, useDialog } from "@/components/ui";
import { api, fyList, inr, monthName, Row, short, thisFy, useApi, useCan, useLookups } from "@/lib/api";

const LINES: [string, string, boolean?][] = [["revenue", "Revenue"], ["purchases", "Purchases"], ["direct_exp", "Direct expenses"], ["gross_profit", "Gross profit", true], ["other_income", "Other income"], ["indirect_exp", "Indirect expenses"], ["net_profit", "Net profit", true], ["net_worth", "Net worth", true], ["borrowings", "Borrowings"], ["current_liabilities", "Current liabilities"], ["cash_bank", "Cash and bank"], ["receivables", "Receivables"], ["inventory", "Inventory"], ["current_assets", "Current assets", true]];
export default function Accounting() {
  const l = useLookups(), can = useCan(), dlg = useDialog(), { act, busy } = useAct(), [pick, setPick] = useState(""), [syncInfo, setSyncInfo] = useState<Row>(), client = pick || l.withBooks || l.clients[0]?.value || "";
  const q = useApi(client ? `/accounting/analysis?client_id=${client}` : null), im = useApi(client ? `/imports?client_id=${client}&kind=tb,gl` : null), d = q.data, y: Row[] = d?.years || [];
  const load = () => dlg.open((c) => <Pick client={client} onClose={c} />);
  return (
    <Page title="Financial analysis" note="Worked out from the imported trial balance and ledger. Each ratio shows its formula." actions={<><select aria-label="Client" className="input !w-60" value={client} onChange={(e) => { setPick(e.target.value); setSyncInfo(undefined); }}>{l.clients.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</select>{can("accounting.import") && client && <><Button busy={busy} onClick={() => act(async () => { const r = await api(`/demo-integrations/clients/${client}/mock-sync`, "POST", { source: "Tally Prime" }); setSyncInfo(r); return r; }, (r) => `[DEMO MOCK] Synced ${r.records_preview.vouchers} vouchers from Tally (${r.sync_id})`)}>Sync Tally / Zoho [DEMO MOCK]</Button><Button kind="primary" onClick={load}>Import books</Button></>}</>}>
      {dlg.node}
      {syncInfo && <Note><span className="inline-flex flex-wrap items-center gap-2"><Badge tone="good">{`[DEMO MOCK] ${syncInfo.source} Synced`}</Badge><span>ID: <strong>{syncInfo.sync_id}</strong> — {syncInfo.records_preview?.ledgers} ledgers, {syncInfo.records_preview?.vouchers} vouchers, {syncInfo.records_preview?.invoices} invoices.</span></span></Note>}
      {!client ? <Card><Empty>Add a client first.</Empty></Card> : <Load q={q}>{!y.length ? <Card><Empty>No trial balance has been imported for this client.</Empty></Card> : <div className="space-y-4">
        {y.map((r) => <div key={r.period}>{Number(r.difference) !== 0 && r.difference && <Note tone="warn">The {r.period} trial balance does not agree by {inr(r.difference, 2)}. Treat its figures with care.</Note>}{!!r.unclassified.length && <Note tone="warn">{r.period}: these accounts were not recognised and are left out: {r.unclassified.join(", ")}.</Note>}</div>)}
        <div className="grid gap-4 xl:grid-cols-2">
          <Bars title="Revenue and net profit" x="period" data={[...y].reverse().map((r) => ({ period: r.period, revenue: r.values.revenue, profit: r.values.net_profit }))} series={[{ key: "revenue", label: "Revenue" }, { key: "profit", label: "Net profit" }]} format={short} />
          <Bars title="Revenue and expenses by month" x="m" data={d!.months.map((r: Row) => ({ m: monthName(r.month), revenue: r.revenue, expenses: r.expenses }))} series={[{ key: "revenue", label: "Revenue" }, { key: "expenses", label: "Expenses" }]} format={short} />
        </div>
        <Table title="Figures" search={false} rows={LINES.map(([k, label, b]) => ({ id: k, k, label, b }))} cols={[{ key: "label", label: "Item", render: (r) => <span className={r.b ? "font-semibold" : ""}>{r.label}</span> }, ...y.map((r) => ({ key: r.period, label: r.period, right: true, render: (x: Row) => <span className={x.b ? "font-semibold" : ""}>{inr(r.values[x.k])}</span> }))]} />
        <Table title="Ratios" search={false} rows={y[0].ratios.map((r: Row) => ({ ...r, id: r.name }))} cols={[{ key: "name", label: "Ratio" }, ...y.map((r, i) => ({ key: r.period, label: r.period, right: true, render: (x: Row) => { const v = y[i].ratios.find((z: Row) => z.name === x.name); return v?.value == null ? "Not available" : `${v.value} ${v.unit}`; } })), { key: "formula", label: "Formula", wide: true }]} />
        {can("ai.execute") && <AiRun key={client} agent="financial" client={client} />}
      </div>}</Load>}
      {im.data && !!im.data.items.length && <div className="mt-4"><Table title="Import history" search={false} rows={im.data.items} cols={importCols} /></div>}
    </Page>
  );
}
function Pick({ client, onClose }: { client: string; onClose: () => void }) {
  const [v, setV] = useState<Row>();
  return v ? <ImportModal kind={v.kind} client={client} period={v.period} onClose={onClose} /> : <Modal title="Import books" onClose={onClose}><Form onCancel={onClose} submit="Next" initial={{ kind: "tb", period: thisFy() }} fields={[{ name: "kind", label: "What are you importing?", type: "select", required: true, options: [{ value: "tb", label: "Trial balance" }, { value: "gl", label: "General ledger" }] }, { name: "period", label: "Financial year", type: "select", required: true, options: fyList() }]} onSubmit={async (x) => setV(x)} /></Modal>;
}
