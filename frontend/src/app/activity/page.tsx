"use client";
import { Button, Load, Page, Table, useToast } from "@/components/ui";
import { api, Row, useApi, useLookups, when } from "@/lib/api";
import { useState } from "react";

export default function Activity() {
  const q = useApi<Row[]>("/activity?limit=500"), l = useLookups(), toast = useToast(), [busy, setBusy] = useState(false);
  const check = async () => { setBusy(true); try { const r = await api("/activity/verify"); toast(r.ok ? `All ${r.checked} entries are intact.` : `The log has been altered${r.broken_at ? ` at entry ${r.broken_at}` : ""}.`, !r.ok); } catch (e) { toast((e as Error).message, true); } setBusy(false); };
  return <Page title="Activity log" note="Who did what and when. Each entry is linked to the one before it, so changes to the log can be detected." actions={<Button busy={busy} onClick={check}>Check the log is intact</Button>}><Load q={q}><Table rows={q.data || []} pageSize={50} filters={[{ key: "user", label: "Anyone" }]} cols={[{ key: "created_at", label: "When", render: (r) => when(r.created_at) }, { key: "user", label: "Who" }, { key: "action", label: "Action" }, { key: "client_id", label: "Client", value: (r) => l.client(r.client_id), render: (r) => l.client(r.client_id) }, { key: "detail", label: "Detail", wide: true }]} /></Load><p className="mt-2 text-mute">Shows the latest 500 entries.</p></Page>;
}
