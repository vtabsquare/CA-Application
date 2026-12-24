"use client";
import { useState } from "react";
import { Bars } from "@/components/charts";
import { Button, FormModal, Load, Page, Table, Tabs, useDialog } from "@/components/ui";
import { api, day, Row, today, useApi, useCan, useLookups } from "@/lib/api";

export default function Team() {
  const can = useCan(), [tab, setTab] = useState("People"), q = useApi<Row[]>("/team");
  return (
    <Page title="Team and time"><Tabs tabs={["People", ...(can("time.write") ? ["Time"] : [])]} value={tab} onChange={setTab} />
      {tab === "Time" ? <Time /> : <Load q={q}><div className="space-y-4"><Bars title="Open tasks by person" x="name" data={q.data || []} series={[{ key: "open", label: "Open" }, { key: "overdue", label: "Of these, overdue" }]} horizontal />
        <Table title="People" rows={q.data || []} cols={[{ key: "name", label: "Name", render: (r) => <><span className="font-medium">{r.name}</span><span className="block text-mute">{r.designation || r.role}</span></> }, { key: "department", label: "Department" }, { key: "skills", label: "Skills" }, { key: "open", label: "Open tasks", right: true }, { key: "overdue", label: "Overdue", right: true }, { key: "critical", label: "High priority", right: true }, { key: "hours_7d", label: "Hours, last 7 days", right: true, render: (r) => r.hours_7d ?? "Private" }, { key: "weekly_hours", label: "Weekly hours", right: true }]} /></div></Load>}
    </Page>
  );
}
function Time() {
  const q = useApi("/time"), l = useLookups(), dlg = useDialog();
  return <Load q={q}>{dlg.node}<Table title="Time entries" rows={q.data?.items || []} empty="No time logged yet." right={<Button small kind="primary" onClick={() => dlg.open((c) => <FormModal wide title="Log time" onClose={c} initial={{ work_date: today(), billable: true }} fields={[{ name: "work_date", label: "Date", type: "date", required: true }, { name: "hours", label: "Hours", type: "number", step: "0.25", required: true }, { name: "client_id", label: "Client", type: "select", options: l.clients }, { name: "engagement_id", label: "Engagement", type: "select", options: l.engagementOptions() }, { name: "note", label: "What you did", full: true }, { name: "billable", label: "Billable", type: "checkbox" }]} onSubmit={({ hours, ...v }) => api("/time", "POST", { ...v, minutes: Math.round(Number(hours) * 60) })} done="Time logged." />)}>Log time</Button>} cols={[{ key: "work_date", label: "Date", render: (r) => day(r.work_date) }, { key: "user_id", label: "Person", value: (r) => l.user(r.user_id), render: (r) => l.user(r.user_id) }, { key: "client_id", label: "Client", value: (r) => l.client(r.client_id), render: (r) => l.client(r.client_id) || "Internal" }, { key: "note", label: "Work", wide: true }, { key: "minutes", label: "Hours", right: true, render: (r) => (r.minutes / 60).toFixed(2) }, { key: "billable", label: "Billable", render: (r) => (r.billable ? "Yes" : "No") }]} /></Load>;
}
