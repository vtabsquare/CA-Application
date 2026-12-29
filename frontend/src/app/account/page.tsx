"use client";
import { useState } from "react";
import { Badge, Button, Card, Form, FormModal, Page, Table, useAct, useDialog } from "@/components/ui";
import { api, Row, useApi, useMe, when } from "@/lib/api";

export default function Account() {
  const me = useMe().data!, s = useApi<Row[]>("/auth/sessions"), { act } = useAct(), dlg = useDialog();
  const [secret, setSecret] = useState(""), [qr, setQr] = useState(""), [n, setN] = useState(0);
  return (
    <Page title="Your account" note={`${me.user.name}, ${me.user.email}`}>
      {dlg.node}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Change password">
          <Form key={n} submit="Change password" fields={[{ name: "current", label: "Current password", type: "password", required: true }, { name: "new", label: "New password", type: "password", required: true, help: "At least 10 characters, with a number or symbol. Your other sessions will be signed out." }]} onSubmit={async (v) => { await api("/auth/password", "POST", v); setN(n + 1); act(async () => {}, "Password changed."); }} />
        </Card>
        <Card title="Two-step sign-in" right={<Badge tone={me.user.mfa_enabled ? "good" : "none"}>{me.user.mfa_enabled ? "On" : "Off"}</Badge>}>
          {me.user.mfa_enabled ? <Button kind="danger" onClick={() => dlg.open((c) => <FormModal title="Turn off two-step sign-in" note="Your account will be protected by the password alone." onClose={c} submit="Turn off" fields={[{ name: "code", label: "Current 6-digit code", required: true }]} onSubmit={(v) => api("/auth/mfa/disable", "POST", v)} done="Two-step sign-in is off." />)}>Turn off</Button>
            : !secret ? <><p className="mb-3 text-mute">Ask for a code from an authenticator app each time you sign in.</p><Button kind="primary" onClick={() => act(async () => { const r = await api("/auth/mfa/start", "POST"); setSecret(r.secret); setQr(r.qr || ""); })}>Set up</Button></>
            : <><p className="mb-2">Scan this QR code with Microsoft or Google Authenticator, or enter the key manually.</p>{qr && <div className="mb-3 flex justify-center rounded border border-line bg-white p-3"><img src={qr} alt="Two-step sign-in QR code" width={180} height={180} /></div>}<p className="mb-4 break-all rounded bg-page p-3 text-center font-mono text-[14px]">{secret.match(/.{1,4}/g)?.join(" ")}</p><Form submit="Turn on" fields={[{ name: "code", label: "6-digit code", required: true }]} onSubmit={async (v) => { await api("/auth/mfa/enable", "POST", v); setSecret(""); setQr(""); act(async () => {}, "Two-step sign-in is on."); }} /></>}
        </Card>
      </div>
      <div className="mt-4"><Table title="Where you're signed in" search={false} rows={s.data || []} cols={[{ key: "agent", label: "Device", wide: true, render: (r) => <span className="line-clamp-1">{r.agent}</span> }, { key: "ip", label: "Address" }, { key: "created_at", label: "Signed in", render: (r) => when(r.created_at) }, { key: "x", label: "", right: true, render: (r) => r.current ? <Badge tone="good">This device</Badge> : <Button small onClick={() => act(() => api(`/auth/sessions/${r.id}`, "DELETE"), "Session ended.")}>Sign out</Button> }]} /></div>
    </Page>
  );
}
