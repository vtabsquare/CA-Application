"use client";
import { ArrowRight, CheckCircle2, FileCheck2, FileScan, LockKeyhole, ShieldCheck, Sparkles } from "lucide-react";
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
      <section className="ca-login-hero hidden flex-col lg:flex">
        <div className="ca-login-brand"><Logo light /><span>Practice management for Chartered Accountants</span></div>
        <div className="ca-login-copy">
          <p className="ca-login-headline">Every client.<br/>Every deadline.<br/><em>One intelligent office.</em></p>
          <p className="ca-login-description">Manage your practice, from document-led onboarding and audit to compliance and billing.</p>
          <div className="ca-login-showcase">
            <div className="ca-login-showcase-head"><span className="ca-login-showcase-icon"><Sparkles size={20}/></span><div><strong>Intelligent onboarding</strong><span>Review, confirm and reuse client information.</span></div><ShieldCheck size={20}/></div>
            <div className="ca-login-flow"><div><FileScan size={22}/><span>Upload KYC</span></div><ArrowRight size={15}/><div><FileCheck2 size={22}/><span>Review details</span></div><ArrowRight size={15}/><div><CheckCircle2 size={22}/><span>Client ready</span></div></div>
          </div>
        </div>
        <div className="ca-login-foot"><span>VTAB Square Private Limited</span><span><LockKeyhole size={14}/> Role-based workspace</span></div>
      </section>
      <section className="ca-login-panel flex items-center justify-center">
        <div className="ca-login-box w-full">
          <div className="mb-6 lg:hidden"><Logo /></div>
          <div className="ca-login-lock"><LockKeyhole size={21}/></div>
          <h1 className="ca-login-title">Welcome back.</h1>
          <p className="ca-login-subtitle">Sign in to your CA360 workspace.</p>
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
      </section>
    </main>
  );
}
