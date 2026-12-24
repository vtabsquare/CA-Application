"use client";
import { useRouter } from "next/navigation";
import { Badge, Button, FormModal, Load, Page, Table, useDialog } from "@/components/ui";
import { api, day, useApi, useCan, useLookups } from "@/lib/api";

export default function Audits() {
  const q = useApi("/audits"), o = useApi("/audits/options"), e = useApi("/engagements"), l = useLookups(), can = useCan(), dlg = useDialog(), router = useRouter();
  const taken = new Set((q.data?.items || []).map((a: { engagement_id: string }) => a.engagement_id));
  const free = (e.data?.items || []).filter((x: { id: string; status: string }) => !taken.has(x.id) && !["Completed", "Archived", "Cancelled"].includes(x.status)).map((x: { id: string; ref: string; title: string; client_id: string }) => ({ value: x.id, label: `${x.ref} ${x.title}, ${l.client(x.client_id)}` }));
  return (
    <Page title="Audit Studio" note="Import the books, test every entry, record the work and get it reviewed. The signing professional writes the opinion."
      actions={can("audits.write") && <Button kind="primary" onClick={() => dlg.open((c) => <FormModal title="Start an audit" note={free.length ? "A starting programme is added for the audit type. Edit it to suit this client." : "Every open engagement already has an audit. Create an engagement first."} onClose={c} submit="Create audit" initial={{ audit_type: "Statutory audit" }} fields={[{ name: "engagement_id", label: "Engagement", type: "select", options: free, required: true }, { name: "audit_type", label: "Audit type", type: "select", options: o.data?.types, required: true }, { name: "framework", label: "Reporting framework", help: "For example, Indian GAAP or Ind AS" }]} onSubmit={async (v) => { const r = await api("/audits", "POST", v); router.push(`/audit/view/?id=${r.id}`); }} done="Audit created." />)}>Start an audit</Button>}>
      {dlg.node}
      <Load q={q}><Table rows={q.data?.items || []} onRow={(r) => router.push(`/audit/view/?id=${r.id}`)} empty="No audits yet." filters={[{ key: "status", label: "Any status" }]}
        cols={[{ key: "client_id", label: "Client", value: (r) => l.client(r.client_id), render: (r) => l.client(r.client_id) || "Client" }, { key: "audit_type", label: "Type" }, { key: "period_to", label: "Year ended", render: (r) => day(r.period_to) }, { key: "p", label: "Procedures", value: (r) => r.progress.procedures_done, render: (r) => `${r.progress.procedures_done} of ${r.progress.procedures}` }, { key: "w", label: "Papers approved", value: (r) => r.progress.workpapers_approved, render: (r) => `${r.progress.workpapers_approved} of ${r.progress.workpapers}` }, { key: "e", label: "Exceptions to review", value: (r) => r.progress.exceptions_open, render: (r) => r.progress.exceptions_open }, { key: "status", label: "Status", render: (r) => <Badge>{r.status}</Badge> }]} /></Load>
    </Page>
  );
}
