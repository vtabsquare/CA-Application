"use client";
import { useState } from "react";
import { api, day, Row, useApi, useCan, useLookups, when } from "@/lib/api";
import { Badge, Button, Card, Form, Input, Load, Modal, Note, Table, useAct } from "./ui";

const source = (r: Row) => (r.provider === "rules" ? "Built by deterministic rules (no external LLM used)." : `Written by ${r.model}.`);

function inlineMd(line: string) {
  const parts = line.split(/(\*\*[^*]+\*\*|\[ALERT\])/g);
  return parts.map((p, i) => {
    if (p === "[ALERT]") return <span key={i} className="mr-1 inline-block rounded bg-red-100 px-1.5 py-0.5 text-[11px] font-semibold text-red-800">ALERT</span>;
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={i} className="font-semibold text-navy">{p.slice(2, -2)}</strong>;
    return <span key={i}>{p}</span>;
  });
}

function MarkdownView({ text }: { text: string }) {
  const lines = (text || "").split(/\r?\n/);
  const blocks: React.ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = (k: number) => {
    if (!list) return;
    blocks.push(
      list.ordered
        ? <ol key={`l${k}`} className="my-2 list-decimal space-y-1 pl-6 text-[13.5px]">{list.items.map((it, j) => <li key={j}>{inlineMd(it)}</li>)}</ol>
        : <ul key={`l${k}`} className="my-2 list-disc space-y-1 pl-6 text-[13.5px]">{list.items.map((it, j) => <li key={j}>{inlineMd(it)}</li>)}</ul>
    );
    list = null;
  };
  lines.forEach((raw, idx) => {
    const t = raw.trim();
    if (!t) { flush(idx); return; }
    if (t.startsWith("### ")) { flush(idx); blocks.push(<h4 key={idx} className="mt-3 mb-1 text-[14px] font-semibold text-navy">{inlineMd(t.slice(4))}</h4>); }
    else if (t.startsWith("## ") || t.startsWith("# ")) { flush(idx); blocks.push(<h3 key={idx} className="mt-3 mb-1.5 border-b border-line pb-1 text-[15px] font-semibold text-navy">{inlineMd(t.replace(/^#+\s*/, ""))}</h3>); }
    else if (/^[-*]\s+/.test(t)) {
      if (!list || list.ordered) { flush(idx); list = { ordered: false, items: [] }; }
      list.items.push(t.replace(/^[-*]\s+/, ""));
    } else if (/^\d+\.\s+/.test(t)) {
      if (!list || !list.ordered) { flush(idx); list = { ordered: true, items: [] }; }
      list.items.push(t.replace(/^\d+\.\s+/, ""));
    } else {
      flush(idx);
      blocks.push(<p key={idx} className="my-1.5 text-[13.5px] leading-relaxed">{inlineMd(t)}</p>);
    }
  });
  flush(lines.length);
  return <div className="rounded-md border border-line bg-page p-4">{blocks}</div>;
}

export function AiRun({ agent, audit, client, note }: { agent: string; audit?: string; client?: string; note?: string }) {
  const q = useApi(`/ai-executions${audit ? `?audit_id=${audit}` : ""}`), st = useApi("/ai-agents"), { act, busy } = useAct(), [ask, setAsk] = useState(""), [sel, setSel] = useState("");
  const l = useLookups(), rows: Row[] = (q.data?.items || []).filter((r: Row) => r.agent === agent), r = rows.find((x) => x.id === sel);
  const s = st.data;
  return (
    <div className="space-y-4">{r && <Run key={r.id} r={r} onClose={() => setSel("")} />}
      <Card title={s?.agents.find((x: Row) => x.key === agent)?.name || "AI"}>
        {note && <p className="mb-3">{note}</p>}
        {s && !s.live && <p className="mb-3 text-mute">{s.provider.ready ? "An AI model is connected, but this firm has not allowed it in Firm settings. " : "No AI model is connected. "}You still get a rule-based summary of the records.</p>}
        <form onSubmit={async (e) => { e.preventDefault(); const x = await act(() => api(`/ai-agents/${agent}/run`, "POST", { audit_id: audit || null, client_id: client || null, question: ask })); if (x) { setAsk(""); setSel(x.id); } }}>
          <Input f={{ name: "q", label: "Question or instruction (optional)", type: "textarea", rows: 2, help: s?.live ? "Only facts you may see are sent, with PAN, GSTIN, email and phone numbers removed." : "Used only when an AI model is connected." }} value={ask} set={(v) => setAsk(String(v))} />
          <div className="mt-3 text-right"><Button type="submit" kind="primary" busy={busy}>{busy ? "Working" : "Run"}</Button></div>
        </form>
      </Card>
      <Load q={q}><Table title="Previous runs" rows={rows} onRow={(x) => setSel(x.id)} empty="No runs yet." cols={[{ key: "created_at", label: "When", render: (x) => when(x.created_at) }, { key: "client_id", label: "Client", render: (x) => l.client(x.client_id) || "All clients" }, { key: "created_by", label: "Run by", render: (x) => l.user(x.created_by) }, { key: "provider", label: "Written by", render: (x) => (x.provider === "rules" ? "Fixed rules" : x.model) }, { key: "status", label: "Status", render: (x) => <Badge>{x.status}</Badge> }]} /></Load>
    </div>
  );
}
export function Run({ r, onClose }: { r: Row; onClose: () => void }) {
  const can = useCan(), l = useLookups(), [picked, setPicked] = useState<number[]>([]), [text, setText] = useState(r.output as string), [editing, setEditing] = useState(false), { act } = useAct(), changed = text !== r.output;
  const send = async (v: Row) => { await api(`/ai-executions/${r.id}/review`, "POST", { decision: v.decision === "Rejected" ? "Rejected" : changed ? "Edited" : "Approved", output: changed ? text : null, feedback: v.feedback || "", actions: v.decision === "Rejected" ? [] : picked }); act(async () => {}, v.decision === "Rejected" ? "Rejected. Nothing was done." : picked.length ? `Approved, and ${picked.length} actions carried out.` : "Approved."); onClose(); };
  const review = r.status === "Draft" && can("ai.approve");
  const alerts = (r.facts || []).filter((f: Row) => /overdue|missing|no document|not assigned|not set|high |not assessed|duplicate|exact copy|expires on|could not be read|unassigned|left out|incomplete|bottleneck|improper|draft invoice|no trial balance/i.test(f.text || ""));
  return (
    <Modal wide title="AI Agent Findings & Draft" onClose={onClose}>
      <div className="mb-4 grid grid-cols-3 gap-2.5">
        <div className="rounded-md border border-line bg-page px-3 py-2"><div className="text-[12px] text-mute">Verified Facts</div><div className="text-[18px] font-semibold text-navy">{r.facts.length}</div></div>
        <div className={`rounded-md border px-3 py-2 ${alerts.length ? "border-amber-300 bg-amber-50" : "border-line bg-page"}`}><div className="text-[12px] text-mute">Drawbacks / Alerts</div><div className="text-[18px] font-semibold text-amber-900">{alerts.length}</div></div>
        <div className="rounded-md border border-line bg-page px-3 py-2"><div className="text-[12px] text-mute">Proposed Actions</div><div className="text-[18px] font-semibold text-teal">{r.actions.length}</div></div>
      </div>
      <p className="mb-3 text-mute">{source(r)} {r.tokens_in ? `${r.tokens_in + r.tokens_out} tokens, about $${Number(r.cost_usd).toFixed(4)}.` : ""} <Badge>{r.status}</Badge></p>
      {!!alerts.length && <Note tone="warn"><strong>Key drawbacks &amp; risks detected ({alerts.length}):</strong><ul className="mt-1 list-disc pl-5 text-[13px]">{alerts.slice(0, 5).map((f: Row, i: number) => <li key={i}>{f.text}</li>)}{alerts.length > 5 && <li>…and {alerts.length - 5} more in the report below.</li>}</ul></Note>}
      {r.error && <Note tone="warn">{r.error}</Note>}
      {review && (
        <div className="mb-2 flex items-center justify-between">
          <span className="font-medium">Draft for review</span>
          <Button small onClick={() => setEditing((e) => !e)}>{editing ? "Preview formatted" : "Edit raw draft"}</Button>
        </div>
      )}
      {review && editing ? <Input f={{ name: "t", label: "Edit draft text", type: "textarea", rows: 14 }} value={text} set={(v) => setText(String(v))} /> : <MarkdownView text={text} />}
      <details className="mt-4"><summary className="cursor-pointer font-semibold">Facts used ({r.facts.length})</summary><ol className="mt-2 list-decimal space-y-1 pl-8">{r.facts.map((f: Row, i: number) => <li key={i}>{f.text}</li>)}</ol></details>
      {!!r.actions.length && <div className="mt-5"><h3 className="font-semibold">Proposed actions</h3><p className="mb-2 text-mute">Nothing happens until someone approves. Tick only the ones you want.</p>{r.actions.map((x: Row, i: number) => <label key={i} className="flex items-start gap-2 py-1"><input type="checkbox" className="mt-1" disabled={!review} checked={x.done || picked.includes(i)} onChange={(e) => setPicked(e.target.checked ? [...picked, i] : picked.filter((n) => n !== i))} /><span>{({ create_task: "Create task", request_document: "Request document", send_message: "Send to client portal" } as Record<string, string>)[x.type]}: {x.title}{x.due_on && `, due ${day(x.due_on)}`}{x.client_id && <span className="text-mute"> ({l.client(x.client_id)})</span>}</span></label>)}</div>}
      {review && <div className="mt-5 border-t border-line pt-4"><Form submit="Save review" initial={{ decision: "Approved" }} fields={[{ name: "decision", label: "Your decision", type: "select", required: true, options: [{ value: "Approved", label: changed ? "Approve my edited version" : "Approve" }, { value: "Rejected", label: "Reject" }] }, { name: "feedback", label: "What was wrong", required: true, show: (v) => v.decision === "Rejected" }]} onSubmit={send} /></div>}
      {r.reviewed_by && <p className="mt-4 text-mute">Reviewed by {l.user(r.reviewed_by)}. {r.feedback}</p>}
    </Modal>
  );
}
