"use client";
import { day, inr2, Row } from "@/lib/api";
import { Badge } from "./ui";

export function InvoiceView({ r, from, to }: { r: Row; from: Row; to: string }) {
  return (
    <div className="print-area">
      <div className="flex flex-wrap justify-between gap-4"><div><div className="text-[17px] font-semibold">{from.name}</div><div className="whitespace-pre-wrap text-mute">{[from.address, from.email, from.phone, from.gstin && `GSTIN ${from.gstin}`].filter(Boolean).join("\n")}</div></div><div className="text-right"><div className="text-[17px] font-semibold">{r.number || "Draft invoice"}</div><div className="text-mute">Issued {day(r.issue_date)}<br />Due {day(r.due_on)}</div><Badge>{r.status}</Badge></div></div>
      <p className="mt-4"><span className="text-mute">Billed to</span><br /><strong>{to}</strong></p>
      <div className="mt-4 overflow-x-auto"><table className="w-full"><thead><tr className="border-b border-line text-left text-[13px] text-mute"><th className="py-2 font-medium">Description</th><th className="py-2 text-right font-medium">Quantity</th><th className="py-2 text-right font-medium">Rate</th><th className="py-2 text-right font-medium">Amount</th></tr></thead>
        <tbody>{r.items.map((i: Row, n: number) => <tr key={n} className="border-b border-line"><td className="py-2">{i.description}</td><td className="py-2 text-right">{Number(i.quantity)}</td><td className="py-2 text-right">{inr2(i.rate)}</td><td className="py-2 text-right">{inr2(i.amount)}</td></tr>)}</tbody></table></div>
      <dl className="ml-auto mt-3 w-64 space-y-1">{[["Subtotal", r.subtotal], [`Tax at ${Number(r.tax_rate)}%`, r.tax], ["Total", r.total], ["Paid", r.paid], ["Balance", r.balance]].map(([k, v]) => <div key={k} className={`flex justify-between ${k === "Balance" ? "border-t border-line pt-1 font-semibold" : ""}`}><dt>{k}</dt><dd>{inr2(v)}</dd></div>)}</dl>
    </div>
  );
}
