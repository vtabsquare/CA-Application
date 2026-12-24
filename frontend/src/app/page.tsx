"use client";
import Link from "next/link";
import { useState } from "react";
import { Bars } from "@/components/charts";
import { Badge, Card, Empty, Load, Page, Status } from "@/components/ui";
import { day, fyList, inr, monthName, Row, short, thisFy, useApi, useLookups } from "@/lib/api";

const Kpi = ({ k }: { k: Row }) => (
  <Link href={k.link} title={k.about} className="rounded-lg border border-line bg-white p-3.5 hover:border-teal">
    <div className="text-mute">{k.label}</div>
    <div className={`mt-0.5 text-[24px] font-semibold ${k.label.startsWith("Overdue") && k.value ? "text-red-800" : ""}`}>{k.value}</div>
  </Link>
);

export default function Dashboard() {
  const [fy, setFy] = useState(thisFy()), q = useApi(`/dashboard?fy=${fy}`), d = q.data, look = useLookups();
  return (
    <Page title="Dashboard" note={d ? `Figures from saved records as of ${day(d.as_of)}. Counts are current. Charts and fee totals follow the financial year.` : ""}
      actions={<select aria-label="Financial year" className="input !w-auto" value={fy} onChange={(e) => setFy(e.target.value)}>{fyList().slice(1).map((y) => <option key={y} value={y}>FY {y}</option>)}</select>}>
      <Load q={q}>{d && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-7">{d.kpis.map((k: Row) => <Kpi key={k.label} k={k} />)}</div>
          {d.billing && <div className="grid gap-3 sm:grid-cols-3">
            {[["Invoiced this year", d.billing.invoiced, "Value of invoices issued in the year, including tax"], ["Cash collected this year", d.billing.collected, "Payments received in the year, whichever year they were billed"], ["Outstanding now", d.billing.outstanding, "Unpaid balance of all open invoices"]].map(([l, v, a]) => <Link href="/billing/" key={l} className="rounded-lg border border-line bg-white p-3.5 hover:border-teal"><div className="text-mute">{l}</div><div className="mt-0.5 text-[24px] font-semibold">{inr(v)}</div><div className="text-[13px] text-mute">{a}</div></Link>)}
          </div>}
          <div className="grid gap-4 xl:grid-cols-2">
            {d.billing && <Bars title="Invoiced and collected by month" x="m" data={d.billing.months.map((m: Row) => ({ ...m, m: monthName(m.month) }))} series={[{ key: "invoiced", label: "Invoiced (with tax)" }, { key: "collected", label: "Cash collected" }]} format={short} />}
            <Bars title={`Compliance status, FY ${fy}`} x="name" data={d.compliance} series={[{ key: "value", label: "Items" }]} horizontal />
            {d.workload && <Bars title="Open tasks by person" x="name" data={d.workload} series={[{ key: "open", label: "Open" }, { key: "overdue", label: "Of these, overdue" }]} horizontal />}
            <Bars title="Engagements by status" x="name" data={d.engagements} series={[{ key: "value", label: "Engagements" }]} horizontal />
          </div>
          <div className="grid gap-4 xl:grid-cols-3">
            <Card title="Next deadlines" flush>{d.deadlines.length ? d.deadlines.map((o: Row) => <Link key={o.id} href="/compliance/" className="flex justify-between gap-3 border-b border-line px-4 py-2.5 last:border-0 hover:bg-page"><span className="min-w-0"><span className="block font-medium">{o.name}</span><span className="block truncate text-mute">{look.client(o.client_id)}, {o.period}</span></span><span className="shrink-0 text-right">{day(o.due_on)}<br /><Status row={o} /></span></Link>) : <Empty>Nothing is due in the next 30 days.</Empty>}</Card>
            <Card title="High-priority tasks" flush>{d.tasks.length ? d.tasks.map((t: Row) => <Link key={t.id} href={`/tasks/?id=${t.id}`} className="flex justify-between gap-3 border-b border-line px-4 py-2.5 last:border-0 hover:bg-page"><span className="min-w-0"><span className="block font-medium">{t.title}</span><span className="block truncate text-mute">{look.client(t.client_id) || "Internal"}</span></span><span className="shrink-0 text-right">{day(t.due_on)}<br />{t.overdue ? <Badge>Overdue</Badge> : <Badge>{t.priority}</Badge>}</span></Link>) : <Empty>No high-priority tasks.</Empty>}</Card>
            {d.exceptions && <Card title="Audit exceptions to review" flush>{d.exceptions.length ? d.exceptions.map((e: Row) => <Link key={e.id} href={`/audit/view/?id=${e.audit_id}&tab=Exceptions`} className="block border-b border-line px-4 py-2.5 last:border-0 hover:bg-page"><span className="font-medium">{e.title}</span><span className="block text-mute">{e.explanation}</span></Link>) : <Empty>No high exceptions are open.</Empty>}</Card>}
          </div>
        </div>
      )}</Load>
    </Page>
  );
}
