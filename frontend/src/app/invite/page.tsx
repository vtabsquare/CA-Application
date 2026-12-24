"use client";
import { useState } from "react";
import { Logo } from "@/components/shell";
import { Button, Card, Form, Load } from "@/components/ui";
import { api, useApi, useParam } from "@/lib/api";

export default function Invite() {
  const token = useParam("token"), q = useApi(`/auth/invitation/${encodeURIComponent(token || "none")}`);
  const [ok, setOk] = useState(false), d = q.data;
  return (
    <main className="mx-auto max-w-md p-5 pt-16">
      <div className="mb-6"><Logo /></div>
      {ok ? <Card title="You're in"><p className="mb-4">Your access is ready.</p><Button kind="primary" onClick={() => window.location.assign("/login/")}>Go to sign in</Button></Card> : (
        <Load q={q}>{d && (
          <Card title={`Join ${d.firm}`}>
            <p className="mb-4 text-mute">{d.email}, as {d.role}. {d.existing ? "You already have an account, so enter its password to accept." : "Choose a password of at least 10 characters with a number or symbol."}</p>
            <Form submit="Accept invitation" initial={{ name: d.name }} fields={[{ name: "name", label: "Your name", required: true, show: () => !d.existing }, { name: "password", label: "Password", type: "password", required: true }]} onSubmit={async (v) => { await api(`/auth/invitation/${token}`, "POST", v); setOk(true); }} />
          </Card>
        )}</Load>
      )}
    </main>
  );
}
