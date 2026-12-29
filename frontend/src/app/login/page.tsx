"use client";
import { ArrowDownRight, ArrowLeft, ArrowRight, Building2, CheckCircle2, ChevronDown, CircleAlert, Eye, EyeOff, FileCheck2, FileScan, Fingerprint, LayoutGrid, LoaderCircle, LockKeyhole, Mail, ShieldCheck, Sparkles, Users } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Logo } from "@/components/shell";
import { api, useApi } from "@/lib/api";

const DEMO = [["Firm Owner", "owner"], ["Partner", "partner"], ["Audit Manager", "manager"], ["Audit Executive", "audit"], ["GST Executive", "tax"], ["Accountant", "accounts"], ["Client portal", "client"], ["Platform admin", "admin"], ["Second firm's owner", "owner2"]];

export default function Login() {
  const { data } = useApi("/health");
  const [email, setEmail] = useState(""), [password, setPassword] = useState(""), [code, setCode] = useState(""), [show, setShow] = useState(false), [mfa, setMfa] = useState(false), [pick, setPick] = useState(""), [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [mode, setMode] = useState<"login" | "forgot" | "reset">("login");
  const [resetToken, setResetToken] = useState(""), [newPassword, setNewPassword] = useState(""), [notice, setNotice] = useState(""), [devLink, setDevLink] = useState("");
  const codeRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (mfa) codeRef.current?.focus();
  }, [mfa]);

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("reset");
    if (t) { setResetToken(t); setMode("reset"); }
  }, []);

  const chooseDemo = (role: string) => {
    setPick(role); setMfa(false); setCode(""); setError(""); setShow(false);
    setEmail(role ? role + "@demo.ca360.test" : ""); setPassword(role ? "Demo@12345" : "");
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); if (busy) return;
    setBusy(true); setError(""); setNotice(""); setDevLink("");
    try {
      if (mode === "forgot") {
        const r = await api("/auth/password-reset/request", "POST", { email: email.trim() });
        setDevLink(r.reset_path || "");
        setNotice(r.emailed ? "Password reset link sent to your email." : "If that account exists, a password reset link has been generated.");
      } else if (mode === "reset") {
        await api("/auth/password-reset/confirm", "POST", { token: resetToken, new_password: newPassword });
        setResetToken(""); setNewPassword("");
        setNotice("Password updated. You can now sign in with your new password.");
        setMode("login");
        window.history.replaceState({}, "", "/login/");
      } else {
        const r = await api("/auth/login", "POST", { email: email.trim(), password, code: mfa ? code : "" });
        if (r.mfa_required) { setMfa(true); setCode(""); setShow(false); }
        else window.location.assign("/");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to proceed. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return <main className="ca-auth">
    <div className="ca-auth-ambient" aria-hidden="true" />
    <header className="ca-auth-header">
      <div className="ca-auth-brand"><Logo light /><span>Practice management for Chartered Accountants</span></div>
      <div className="ca-auth-header-note"><ShieldCheck size={17} /> Role-based workspace access</div>
    </header>
    <div className="ca-auth-layout">
      <section className="ca-auth-intro" aria-label="About CA360">
        <div className="ca-auth-eyebrow"><span /> YOUR PRACTICE, CONNECTED</div>
        <h1 className="ca-auth-display">Clarity in every<br className="ca-auth-desktop-break" /> client decision.<br /><em>Confidence in every detail.</em></h1>
        <p className="ca-auth-lead">One intelligent workspace for client onboarding, audit, tax, compliance and firm operations.</p>
        <div className="ca-auth-preview">
          <div className="ca-auth-preview-top"><div className="ca-auth-preview-mark"><Sparkles size={22} /></div><div><strong>Intelligent client onboarding</strong><span>Document-to-client workflow</span></div><span className="ca-auth-preview-tag">Preview</span></div>
          <div className="ca-auth-preview-inner">
            <div className="ca-auth-doc"><FileScan size={20} /><div><strong>Client documents</strong><span>Upload supporting evidence</span></div><span className="ca-auth-doc-check"><CheckCircle2 size={17} /></span></div>
            <div className="ca-auth-doc"><FileCheck2 size={20} /><div><strong>Smart field mapping</strong><span>Review extracted details</span></div><span className="ca-auth-doc-check"><CheckCircle2 size={17} /></span></div>
            <div className="ca-auth-doc ca-auth-doc-last"><ShieldCheck size={20} /><div><strong>Client master</strong><span>Confirm and reuse information</span></div><ArrowDownRight size={17} /></div>
          </div>
        </div>
        <div className="ca-auth-capabilities"><span><Building2 size={17} /> Client 360</span><span><LayoutGrid size={17} /> Audit &amp; compliance</span><span><Users size={17} /> Firm collaboration</span></div>
      </section>
      <section className="ca-auth-form-side" aria-label="Sign in">
        <div className="ca-auth-card">
          <div className="ca-auth-card-accent" aria-hidden="true" />
          <div className="ca-auth-card-heading"><div className="ca-auth-key">{mfa ? <Fingerprint size={25} /> : <LockKeyhole size={24} />}</div><div className="ca-auth-card-context">CA360 WORKSPACE</div></div>
          <h2 className="ca-auth-title">{mode === "forgot" ? "Reset password." : mode === "reset" ? "Set new password." : mfa ? "Verify your identity." : "Welcome back."}</h2>
          <p className="ca-auth-subtitle">{mode === "forgot" ? "Enter your work email to receive a one-time reset link." : mode === "reset" ? "Use at least 10 characters with letters and a number or symbol." : mfa ? "Enter the six-digit code from your authenticator app." : "Sign in to manage your practice."}</p>
          {notice && <div className="mb-4 rounded-lg border border-emerald-400/35 bg-emerald-950/50 px-3 py-2 text-[12.5px] text-emerald-100">{notice}{devLink && <div className="mt-1"><a className="font-semibold underline" href={devLink}>Open reset link (local dev)</a></div>}</div>}
          <form onSubmit={submit} className="ca-auth-form">
            {mode === "forgot" ? <>
              <label className="ca-auth-label" htmlFor="auth-email">Work email</label>
              <div className="ca-auth-input-wrap"><Mail size={19} /><input id="auth-email" type="email" autoComplete="username" placeholder="name@yourfirm.com" value={email} onChange={e => { setEmail(e.target.value); setError(""); }} required maxLength={200} disabled={busy} /></div>
            </> : mode === "reset" ? <>
              <label className="ca-auth-label" htmlFor="auth-new-pw">New password</label>
              <div className="ca-auth-input-wrap"><LockKeyhole size={19} /><input id="auth-new-pw" type={show ? "text" : "password"} autoComplete="new-password" placeholder="Enter new password" value={newPassword} onChange={e => { setNewPassword(e.target.value); setError(""); }} required maxLength={200} disabled={busy} /><button className="ca-auth-show" type="button" onClick={() => setShow(v => !v)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show}>{show ? <EyeOff size={20} /> : <Eye size={20} />}</button></div>
            </> : !mfa ? <>
              <label className="ca-auth-label" htmlFor="auth-email">Work email</label><div className="ca-auth-input-wrap"><Mail size={19} /><input id="auth-email" type="email" autoComplete="username" placeholder="name@yourfirm.com" value={email} onChange={e => { setEmail(e.target.value); setPick(""); setError(""); }} required maxLength={200} disabled={busy} /></div>
              <label className="ca-auth-label" htmlFor="auth-password">Password</label><div className="ca-auth-input-wrap"><LockKeyhole size={19} /><input id="auth-password" type={show ? "text" : "password"} autoComplete="current-password" placeholder="Enter your password" value={password} onChange={e => { setPassword(e.target.value); setPick(""); setError(""); }} required maxLength={200} disabled={busy} /><button className="ca-auth-show" type="button" onClick={() => setShow(v => !v)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show}>{show ? <EyeOff size={20} /> : <Eye size={20} />}</button></div>
              <div className="mt-2 text-right"><button type="button" className="text-[12px] font-medium text-[#d9c49b] hover:underline" onClick={() => { setError(""); setNotice(""); setDevLink(""); setMode("forgot"); }}>Forgot password?</button></div>
            </> : <>
              <div className="ca-auth-account"><Mail size={17} /><span>{email}</span><button type="button" onClick={() => { setMfa(false); setCode(""); setError(""); }} disabled={busy}>Change</button></div>
              <label className="ca-auth-label" htmlFor="auth-code">Authenticator code</label><div className="ca-auth-input-wrap ca-auth-code"><Fingerprint size={20} /><input id="auth-code" ref={codeRef} autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} placeholder="000000" value={code} onChange={e => { setCode(e.target.value.replace(/\D/g, "").slice(0, 6)); setError(""); }} required disabled={busy} /></div>
            </>}
            {error && <div role="alert" className="ca-auth-error"><CircleAlert size={18} /><span>{error}</span></div>}
            <button type="submit" disabled={busy} className="ca-auth-submit">{busy ? <LoaderCircle size={19} className="animate-spin" /> : <span>{mode === "forgot" ? "Send reset link" : mode === "reset" ? "Update password" : mfa ? "Verify and sign in" : "Sign in to workspace"}</span>}{!busy && <ArrowRight size={19} />}</button>
            {(mfa || mode !== "login") && <button type="button" className="ca-auth-back" disabled={busy} onClick={() => { setMfa(false); setCode(""); setError(""); setNotice(""); setMode("login"); }}><ArrowLeft size={15} /> Back to sign in</button>}
          </form>
          {mode === "login" && !mfa && data?.demo && <div className="ca-auth-demo">
            <div className="ca-auth-demo-title"><span>Explore the demo</span><span className="ca-auth-demo-chip">Fictional data</span></div>
            <label htmlFor="auth-demo-role">Choose a demo role to fill its credentials.</label>
            <div className="ca-auth-select-wrap"><Users size={19} /><select id="auth-demo-role" value={pick} onChange={e => chooseDemo(e.target.value)} disabled={busy}><option value="">Select a demo role</option>{DEMO.map(([label, k]) => <option key={k} value={k}>{label}</option>)}</select><ChevronDown size={17} /></div>
          </div>}
          <p className="ca-auth-support">Need help signing in? Contact your firm administrator.</p>
        </div>
        <div className="ca-auth-trust"><ShieldCheck size={16} /><span>Role-based access <span className="ca-auth-dot">·</span> Authenticator verification when enabled</span></div>
      </section>
    </div>
    <footer className="ca-auth-footer"><span>VTAB Square Private Limited</span><span>Client information stays within your workspace.</span></footer>
  </main>;
}
