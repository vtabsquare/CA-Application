"use client";
import { useState } from "react";
import { Card, Empty, Input, Load, Page, Table } from "@/components/ui";
import { Row, useApi, useCan, useLookups } from "@/lib/api";

const DATED = ["compliance", "tasks", "invoices", "payments", "notices"];
export default function Reports() {
  const list = useApi<Row[]>("/reports"), l = useLookups(), can = useCan(), [key, setKey] = useState(""), [client, setClient] = useState(""), [frm, setFrm] = useState(""), [to, setTo] = useState("");
  const p = new URLSearchParams(Object.entries({ client_id: client, frm: DATED.includes(key) ? frm : "", to: DATED.includes(key) ? to : "" }).filter(([, v]) => v)).toString();
  const q = useApi(key ? `/reports/${key}?${p}` : null), d = q.data, file = (f: string) => `/api/v1/reports/${key}?${p}${p ? "&" : ""}fmt=${f}`;
  const link = "inline-flex rounded-md border border-[#cbd3db] bg-white px-2.5 py-1 text-[13px] font-medium hover:bg-page";
  return (
    <Page title="Reports" note="Built from saved records you may see. Every export is logged.">
      <Load q={list}><Card className="mb-4"><div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"><Input f={{ name: "k", label: "Report", type: "select", required: true, options: (list.data || []).map((r) => ({ value: r.key, label: r.title })) }} value={key} set={(v) => setKey(String(v))} /><Input f={{ name: "c", label: "Client", type: "select", options: l.clients }} value={client} set={(v) => setClient(String(v))} />{DATED.includes(key) && <><Input f={{ name: "f", label: "From", type: "date" }} value={frm} set={(v) => setFrm(String(v))} /><Input f={{ name: "t", label: "To", type: "date" }} value={to} set={(v) => setTo(String(v))} /></>}</div></Card></Load>
      {!key ? <Card><Empty>Choose a report.</Empty></Card> : <Load q={q}>{d && <Table key={key} title={`${d.title}, ${d.total} rows${d.total > d.rows.length ? ` (first ${d.rows.length} shown)` : ""}`} rows={d.rows.map((r: unknown[], i: number) => ({ id: String(i), ...Object.fromEntries(r.map((v, n) => ["c" + n, v])) }))} cols={d.columns.map((c: string, n: number) => ({ key: "c" + n, label: c }))} empty="No records match." right={can("reports.export") && <><a className={link} href={file("csv")} download>CSV</a><a className={link} href={file("xlsx")} download>Excel</a></>} />}</Load>}
    </Page>
  );
}
