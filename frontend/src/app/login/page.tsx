"use client";
import { useState } from "react";
import { Logo } from "@/components/shell";
import { Button, Form } from "@/components/ui";
import { api, useApi } from "@/lib/api";

const DEMO = [["Firm Owner", "owner"], ["Partner", "partner"], ["Audit Manager", "manager"], ["Audit Executive", "audit"], ["GST Executive", "tax"], ["Accountant", "accounts"], ["Client portal", "client"], ["Platform admin", "admin"], ["Second firm's owner", "owner2"]];

export default function Login() {
  const { data } = useApi("/health");
  const [mfa, setMfa] = useState(false), [pick, setPick] = useState("");
  const go = async (v: Record<string, unknown>) => {
    const r = await api("/auth/login", "POST", v);
    if (r.mfa_required) setMfa(true);
    else window.location.assign("/");
  };
  return (
    <main className="ca-login grid min-h-screen lg:grid-cols-2">
      <div className="ca-login-hero hidden flex-col justify-between bg-navy p-10 text-white lg:flex">
        <Logo light />
        <div className="ca-login-copy"><p className="ca-login-headline">The intelligent digital office for <em>Chartered Accountants.</em></p><p className="mt-5 max-w-md text-slate-300">Clients, audits, GST, compliance, documents and billing in one place, with AI that drafts and people who decide.</p></div>
        <p className="text-slate-400">VTAB Square</p>
      </div>
      <div className="ca-login-panel flex items-center justify-center p-5">
        <div className="ca-login-box w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Logo /></div>
          <h1 className="ca-login-title mb-5 text-[22px] font-semibold">Sign in</h1>
          <Form key={pick} initial={pick ? { email: `${pick}@demo.ca360.test`, password: "Demo@12345" } : {}} submit={mfa ? "Verify and sign in" : "Sign in"} onSubmit={go}
            fields={[{ name: "email", label: "Email", type: "email", required: true }, { name: "password", label: "Password", type: "password", required: true }, { name: "code", label: "6-digit code from your authenticator app", show: () => mfa, required: true }]} />
          {data?.demo && (
            <div className="ca-demo mt-8 border-t border-line pt-5">
              <h2 className="font-semibold">Demo sign-ins</h2>
              <p className="mb-3 text-mute">Fictional data. Choose a person to fill the form, then sign in.</p>
              <div className="flex flex-wrap gap-2">{DEMO.map(([l, k]) => <Button small key={k} aria-pressed={pick === k} className={pick === k ? "!border-teal !bg-teal-soft" : ""} onClick={() => { setMfa(false); setPick(k); }}>{l}</Button>)}</div>
            </div>
          )}
        </div>
      </div>
    </main>
  );
}
