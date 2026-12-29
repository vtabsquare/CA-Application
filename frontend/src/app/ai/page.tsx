"use client";
import { useState } from "react";
import { Bot, ArrowUpRight } from "lucide-react";
import { AiRun, Run } from "@/components/ai";
import { Badge, Button, Input, Load, Note, Page, Table, Tabs } from "@/components/ui";
import { Row, useApi, useCan, useLookups, when } from "@/lib/api";

const META: Record<string, { area: string; flags: string }> = {
  audit: { area: "Audit", flags: "Materiality gaps, High/Med/Low exceptions & follow-ups" },
  gst: { area: "Tax & GST", flags: "GSTR-2B tax diffs, unapproved recons & 30d due dates" },
  tax: { area: "Tax & GST", flags: "Missing IT/Bank/FS docs & pending IT/TDS filings" },
  compliance: { area: "Compliance", flags: "Overdue obligations, unassigned items & Critical tasks" },
  document: { area: "Practice", flags: "Duplicates, wrong folders, 60d expiry & missing KYC" },
  financial: { area: "Finance", flags: "YoY variances, ratio formulas & unclassified accounts" },
  risk: { area: "Risk", flags: "High audit exceptions, overdue items & client risk rating" },
  notice: { area: "Tax & Legal", flags: "Tailored GST/TDS/IT/ROC checklists & reply drafts" },
  communication: { area: "Client Portal", flags: "Pending doc requests, 21d due items & reminder draft" },
  research: { area: "Rules", flags: "Firm-approved compliance rules & missing rule gaps" },
  billing: { area: "Finance", flags: "Open receivables, overdue aging & collection follow-ups" },
  workforce: { area: "Team", flags: "Staff capacity, overdue load & unassigned tasks" },
};

export default function Ai() {
  const q = useApi("/ai-agents"), d = q.data, l = useLookups(), can = useCan(), au = useApi(can("audits.read") ? "/audits" : null), [tab, setTab] = useState("Agents"), [agent, setAgent] = useState<Row>(), [client, setClient] = useState(""), [audit, setAudit] = useState("");
  const ready = !agent || !agent.needs || (agent.needs === "client" ? client : audit);
  const allowedCount = d?.agents?.filter((a: Row) => a.allowed).length || 0;
  return (
    <Page title="AI Agent Centre" note="12 specialized firm agents grounded in your database. They surface drawbacks, draft responses, and wait for human approval.">
      <Load q={q}>{d && <>
        <Note>{d.live ? `Connected to ${d.provider.model} (External AI enabled).` : d.provider.ready ? "Gemini/Claude is configured, but External AI is OFF in Firm settings. Agents run on deterministic rules." : "Running on deterministic firm rules (₹0 offline)."} {allowedCount} of {d.agents.length} agents enabled for your role · {d.used} of {d.limit} monthly runs used.</Note>
        <Tabs tabs={["Agents", "Drafts and history"]} value={tab} onChange={(t) => { setTab(t); setAgent(undefined); }} />
        {tab !== "Agents" ? <Runs names={Object.fromEntries(d.agents.map((a: Row) => [a.key, a.name]))} /> : agent ? <div className="space-y-4"><Button onClick={() => setAgent(undefined)}>All agents</Button>
          <div className="max-w-md">{agent.key === "audit" ? <Input f={{ name: "a", label: "Audit", type: "select", required: true, options: (au.data?.items || []).map((a: Row) => ({ value: a.id, label: `${l.client(a.client_id)}, ${a.audit_type}` })) }} value={audit} set={(v) => setAudit(String(v))} /> : <Input f={{ name: "c", label: agent.needs ? "Client" : "Client (optional)", type: "select", required: !!agent.needs, options: l.clients }} value={client} set={(v) => setClient(String(v))} />}</div>
          {ready && <AiRun key={agent.key + client + audit} agent={agent.key} client={agent.key === "audit" ? undefined : client} audit={agent.key === "audit" ? audit : undefined} />}</div>
          : <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{d.agents.map((a: Row) => {
            const m = META[a.key] || { area: "Agent", flags: "" };
            return (
              <button key={a.key} disabled={!a.allowed} onClick={() => setAgent(a)} className="ca-agent flex flex-col justify-between rounded-lg border border-line bg-white p-4 text-left transition enabled:hover:border-teal enabled:hover:shadow-sm disabled:opacity-55">
                <div>
                  <span className="ca-agent-top"><span className="ca-kpi-icon"><Bot size={20} aria-hidden="true" /></span><ArrowUpRight size={16} className="ca-kpi-arrow" aria-hidden="true" /></span>
                  <div className="mb-1.5 flex items-center justify-between gap-2">
                    <span className="font-semibold text-navy">{a.name}</span>
                    <Badge tone={a.allowed ? "info" : "none"}>{a.allowed ? m.area : "Restricted"}</Badge>
                  </div>
                  <p className="text-[13px] first-letter:uppercase text-ink">{a.purpose}</p>
                  {m.flags && <p className="mt-2 rounded bg-page px-2.5 py-1.5 text-[12px] text-mute"><strong>Detects:</strong> {m.flags}</p>}
                </div>
                <div className="mt-3 flex items-center justify-between text-[12px]">
                  <span className="text-mute">{a.needs ? `Needs: ${a.needs}` : "Scope: Firm-wide"}</span>
                  {a.allowed ? <span className="font-medium text-teal">Open agent →</span> : <span className="text-mute">Role does not include this area</span>}
                </div>
              </button>
            );
          })}</div>}
      </>}</Load>
    </Page>
  );
}
function Runs({ names }: { names: Record<string, string> }) {
  const q = useApi("/ai-executions"), l = useLookups(), [sel, setSel] = useState(""), r = q.data?.items.find((x: Row) => x.id === sel);
  return <Load q={q}>{r && <Run key={r.id} r={r} onClose={() => setSel("")} />}<Table rows={q.data?.items || []} onRow={(x) => setSel(x.id)} empty="No runs yet." filters={[{ key: "status", label: "Any status" }]} cols={[{ key: "agent", label: "Agent", value: (x) => names[x.agent], render: (x) => names[x.agent] }, { key: "client_id", label: "Client", render: (x) => l.client(x.client_id) || "All clients" }, { key: "created_by", label: "Run by", render: (x) => l.user(x.created_by) }, { key: "provider", label: "Written by", render: (x) => (x.provider === "rules" ? "Fixed rules" : x.model) }, { key: "created_at", label: "When", render: (x) => when(x.created_at) }, { key: "status", label: "Status", render: (x) => <Badge>{x.status}</Badge> }]} /></Load>;
}
