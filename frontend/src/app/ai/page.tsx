"use client";
import { useState } from "react";
import { Bot, ArrowUpRight } from "lucide-react";
import { AiRun, Run } from "@/components/ai";
import { Badge, Button, Input, Load, Note, Page, Table, Tabs } from "@/components/ui";
import { Row, useApi, useCan, useLookups, when } from "@/lib/api";

export default function Ai() {
  const q = useApi("/ai-agents"), d = q.data, l = useLookups(), can = useCan(), au = useApi(can("audits.read") ? "/audits" : null), [tab, setTab] = useState("Agents"), [agent, setAgent] = useState<Row>(), [client, setClient] = useState(""), [audit, setAudit] = useState("");
  const ready = !agent || !agent.needs || (agent.needs === "client" ? client : audit);
  return (
    <Page title="AI Agent Centre" note="Agents read only what you may see. They draft and suggest, and people approve every action.">
      <Load q={q}>{d && <>
        <Note>{d.live ? `Connected to ${d.provider.model}.` : d.provider.ready ? "An AI model is connected, but this firm has not allowed it in Firm settings. Agents use fixed rules until then." : "No AI model is connected, so agents use fixed rules. To connect one, add a Claude or Gemini key to the .env file and restart."} {d.used} of {d.limit} runs used this month.</Note>
        <Tabs tabs={["Agents", "Drafts and history"]} value={tab} onChange={(t) => { setTab(t); setAgent(undefined); }} />
        {tab !== "Agents" ? <Runs names={Object.fromEntries(d.agents.map((a: Row) => [a.key, a.name]))} /> : agent ? <div className="space-y-4"><Button onClick={() => setAgent(undefined)}>All agents</Button>
          <div className="max-w-md">{agent.key === "audit" ? <Input f={{ name: "a", label: "Audit", type: "select", required: true, options: (au.data?.items || []).map((a: Row) => ({ value: a.id, label: `${l.client(a.client_id)}, ${a.audit_type}` })) }} value={audit} set={(v) => setAudit(String(v))} /> : <Input f={{ name: "c", label: agent.needs ? "Client" : "Client (optional)", type: "select", required: !!agent.needs, options: l.clients }} value={client} set={(v) => setClient(String(v))} />}</div>
          {ready && <AiRun key={agent.key + client + audit} agent={agent.key} client={agent.key === "audit" ? undefined : client} audit={agent.key === "audit" ? audit : undefined} />}</div>
          : <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{d.agents.map((a: Row) => <button key={a.key} disabled={!a.allowed} onClick={() => setAgent(a)} className="ca-agent rounded-lg border border-line bg-white p-4 text-left enabled:hover:border-teal disabled:opacity-60"><span className="ca-agent-top"><span className="ca-kpi-icon"><Bot size={21} aria-hidden="true" /></span><ArrowUpRight size={16} className="ca-kpi-arrow" aria-hidden="true" /></span><span className="block font-semibold">{a.name}</span><span className="block first-letter:uppercase text-mute">{a.purpose}</span>{!a.allowed && <span className="mt-1 block text-[13px]">Your role does not include this area.</span>}</button>)}</div>}
      </>}</Load>
    </Page>
  );
}
function Runs({ names }: { names: Record<string, string> }) {
  const q = useApi("/ai-executions"), l = useLookups(), [sel, setSel] = useState(""), r = q.data?.items.find((x: Row) => x.id === sel);
  return <Load q={q}>{r && <Run key={r.id} r={r} onClose={() => setSel("")} />}<Table rows={q.data?.items || []} onRow={(x) => setSel(x.id)} empty="No runs yet." filters={[{ key: "status", label: "Any status" }]} cols={[{ key: "agent", label: "Agent", value: (x) => names[x.agent], render: (x) => names[x.agent] }, { key: "client_id", label: "Client", render: (x) => l.client(x.client_id) || "All clients" }, { key: "created_by", label: "Run by", render: (x) => l.user(x.created_by) }, { key: "provider", label: "Written by", render: (x) => (x.provider === "rules" ? "Fixed rules" : x.model) }, { key: "created_at", label: "When", render: (x) => when(x.created_at) }, { key: "status", label: "Status", render: (x) => <Badge>{x.status}</Badge> }]} /></Load>;
}
