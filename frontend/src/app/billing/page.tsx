"use client";
import { ClientDefaults } from "@/components/client-defaults";
import { useState } from "react";
import { AiRun } from "@/components/ai";
import { Bars } from "@/components/charts";
import { InvoiceView } from "@/components/invoice";
import { Badge, Button, Form, FormModal, Input, Load, Modal, Page, Table, Tabs, useAct, useDialog } from "@/components/ui";
import { api, day, inr, inr2, Row, short, today, useApi, useCan, useLookups, useMe, useParam } from "@/lib/api";

const blank = () => ({ description: "", quantity: "1", rate: "" });
export default function Billing() {
  const client = useParam("client");
  const q = useApi(`/billing/invoices${client ? `?client_id=${client}` : ""}`), s = useApi("/billing/summary"), l = useLookups(), can = useCan(), dlg = useDialog(), [sel, setSel] = useState(""), [tab, setTab] = useState("Invoices"), d = s.data;
  const r = q.data?.items.find((x: Row) => x.id === sel);
  return (
    <Page title="Billing" note={client ? `Invoices for ${l.client(client)||"selected client"}. You can create a draft using an agreed engagement.` : "Issue invoices and record payments received. The app does not collect money."} actions={can("billing.write") && <Button kind="primary" onClick={() => dlg.open((c) => <New onClose={c} client={client} />)}>New invoice</Button>}>
      {dlg.node}{r && <Detail r={r} onClose={() => setSel("")} />}
      <Tabs tabs={["Invoices", ...(can("ai.execute") ? ["AI"] : [])]} value={tab} onChange={setTab} />
      {tab === "AI" ? <AiRun agent="billing" /> : <div className="space-y-4">
        {!client && <Load q={s}>{d && <><div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[["Invoiced to date", d.invoiced], ["Collected to date", d.collected], ["Outstanding", d.outstanding], ["Of this, overdue", d.overdue]].map(([k, v]) => <div key={k} className="rounded-lg border border-line bg-white p-3.5"><div className="text-mute">{k}</div><div className="text-[22px] font-semibold">{inr(v)}</div></div>)}</div>
          <div className="grid gap-4 xl:grid-cols-2"><Bars title="Outstanding by age" x="name" data={d.ageing} series={[{ key: "value", label: "Outstanding" }]} format={short} horizontal /><Bars title="Invoiced by service" x="name" data={d.by_service} series={[{ key: "value", label: "Invoiced" }]} format={short} horizontal /></div></>}</Load>}
        <Load q={q}><Table title="Invoices" rows={q.data?.items || []} onRow={(x) => setSel(x.id)} empty="No invoices yet." filters={[{ key: "status", label: "Any status" }]} cols={[{ key: "number", label: "Number", render: (x) => x.number || "Draft" }, { key: "client_id", label: "Client", value: (x) => l.client(x.client_id), render: (x) => l.client(x.client_id) }, { key: "service", label: "Service" }, { key: "issue_date", label: "Issued", render: (x) => day(x.issue_date) }, { key: "due_on", label: "Due", render: (x) => day(x.due_on) }, { key: "total", label: "Total", right: true, render: (x) => inr2(x.total) }, { key: "balance", label: "Balance", right: true, render: (x) => inr2(x.balance) }, { key: "status", label: "Status", render: (x) => <span className="inline-flex gap-1"><Badge>{x.status}</Badge>{x.overdue && <Badge>Overdue</Badge>}</span> }]} /></Load>
      </div>}
    </Page>
  );
}
function New({ onClose, client }: { onClose: () => void; client?: string }) {
  const l = useLookups(), [items, setItems] = useState<Record<string, string>[]>([blank()]), { act } = useAct();
  const set = (i: number, k: string, v: unknown) => setItems(items.map((x, n) => (n === i ? { ...x, [k]: String(v) } : x)));
  const total = items.reduce((t, i) => t + (Number(i.quantity) || 0) * (Number(i.rate) || 0), 0);
  return (
    <Modal wide title="New invoice" onClose={onClose}>
      <Form wide submit="Save draft" onCancel={onClose} initial={{client_id:client}} fields={[{ name: "client_id", label: "Client", type: "select", options: l.clients, required: true }, { name: "service", label: "Service", required: true }, { name: "due_on", label: "Due date", type: "date", required: true }]} onSubmit={async (v) => { await api("/billing/invoices", "POST", { ...v, items }); act(async () => {}, "Draft invoice saved."); onClose(); }}>
        {(v,setForm) => <><ClientDefaults values={v} set={setForm} mode="invoice" applyInvoice={e=>setItems([{description:e.title,quantity:"1",rate:String(e.fee||"")}])}/><fieldset className="mt-5"><legend className="mb-2 font-semibold">Lines</legend>{items.map((x, i) => <div key={i} className="mb-3 grid items-end gap-2 sm:grid-cols-[1fr_90px_130px_auto]"><Input f={{ name: "d", label: "Description", required: true }} value={x.description} set={(v) => set(i, "description", v)} /><Input f={{ name: "q", label: "Quantity", type: "number", required: true }} value={x.quantity} set={(v) => set(i, "quantity", v)} /><Input f={{ name: "r", label: "Rate (₹)", type: "number", required: true }} value={x.rate} set={(v) => set(i, "rate", v)} /><Button disabled={items.length === 1} onClick={() => setItems(items.filter((_, n) => n !== i))}>Remove</Button></div>)}<div className="flex items-center justify-between"><Button small onClick={() => setItems([...items, blank()])}>Add line</Button><span>Subtotal <strong>{inr2(total)}</strong>, before tax</span></div></fieldset></>}
      </Form>
    </Modal>
  );
}
function Detail({ r, onClose }: { r: Row; onClose: () => void }) {
  const l = useLookups(), can = useCan(), me = useMe().data!, f = useApi(can("tenant.settings.manage") ? "/firm" : null), { act, busy } = useAct(), dlg = useDialog(), url = `/billing/invoices/${r.id}`;
  return (
    <Modal wide title={r.number || "Draft invoice"} onClose={onClose}>{dlg.node}
      <InvoiceView r={r} from={f.data || me.firm} to={l.client(r.client_id)} />
      {r.cancel_reason && <p className="mt-4">Cancelled: {r.cancel_reason}</p>}
      <div className="no-print mt-6 flex flex-wrap justify-end gap-2">
        {can("billing.issue") && ["Draft", "Issued"].includes(r.status) && <Button kind="danger" onClick={() => dlg.open((c) => <FormModal title="Cancel this invoice?" note="The number stays in your records and is not reused." onClose={c} submit="Cancel invoice" fields={[{ name: "reason", label: "Reason", required: true }]} onSubmit={(v) => api(url + "/action", "POST", { ...v, action: "cancel" })} done="Invoice cancelled." />)}>Cancel invoice</Button>}
        <Button onClick={() => window.print()}>Print</Button>
        {can("billing.issue") && r.status === "Draft" && <Button kind="primary" busy={busy} onClick={() => act(() => api(url + "/action", "POST", { action: "issue" }), (x) => `Issued as ${x.number}. The client can see it in the portal.`)}>Issue invoice</Button>}
        {can("billing.write") && ["Issued", "Part paid"].includes(r.status) && <Button kind="primary" onClick={() => dlg.open((c) => <FormModal title="Record payment received" onClose={c} initial={{ amount: r.balance, received_on: today(), mode: "Bank transfer" }} fields={[{ name: "amount", label: "Amount (₹)", type: "number", required: true }, { name: "received_on", label: "Received on", type: "date", required: true }, { name: "mode", label: "Paid by", type: "select", required: true, options: ["Bank transfer", "UPI", "Cheque", "Cash", "Card", "Other"] }, { name: "reference", label: "Reference" }]} onSubmit={(v) => api(url + "/payments", "POST", v)} done="Payment recorded." />)}>Record payment</Button>}
        {can("billing.write") && ["Issued", "Part paid"].includes(r.status) && <Button busy={busy} onClick={() => act(() => api(`/demo-integrations/invoices/${r.id}/mock-pay`, "POST", { method: "UPI" }), (x) => `[DEMO MOCK] Paid ₹${x.amount_paid} (${x.reference})`)}>Pay Online [DEMO MOCK]</Button>}
      </div>
    </Modal>
  );
}
