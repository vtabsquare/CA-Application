"use client";
import { useEffect, useState } from "react";
import { Logo } from "@/components/shell";
import { Button, Form } from "@/components/ui";
import { api, useApi } from "@/lib/api";

const DEMO = [["Firm Owner", "owner"], ["Partner", "partner"], ["Audit Manager", "manager"], ["Audit Executive", "audit"], ["GST Executive", "tax"], ["Accountant", "accounts"], ["Client portal", "client"], ["Platform admin", "admin"], ["Second firm's owner", "owner2"]];

export default function Login() {
  const { data } = useApi("/health");
  const [mfa, setMfa] = useState(false), [pick, setPick] = useState("");
  const [mode, setMode] = useState<"login" | "forgot" | "reset">("login");
  const [resetToken, setResetToken] = useState("");
  const [notice, setNotice] = useState("");
  const [devLink, setDevLink] = useState("");

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("reset");
    if (t) { setResetToken(t); setMode("reset"); }
  }, []);

  const go = async (v: Record<string, unknown>) => {
    const r = await api("/auth/login", "POST", v);
    if (r.mfa_required) setMfa(true);
    else window.location.assign("/");
  };

  const requestReset = async (v: Record<string, unknown>) => {
    const r = await api("/auth/password-reset/request", "POST", v);
    setDevLink(r.reset_path || "");
    setNotice(r.emailed ? "Password reset link sent to your email." : "If that account exists, a password reset link has been generated.");
  };

  const confirmReset = async (v: Record<string, unknown>) => {
    await api("/auth/password-reset/confirm", "POST", { token: resetToken, new_password: v.new_password });
    setResetToken("");
    setDevLink("");
    setNotice("Password updated. You can now sign in with your new password.");
    setMode("login");
    window.history.replaceState({}, "", "/login/");
  };

  return (
    <main className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-navy p-10 text-white lg:flex">
        <Logo light />
        <div><p className="max-w-md text-[30px] font-semibold leading-tight">The intelligent digital office for Chartered Accountants</p><p className="mt-4 max-w-md text-slate-300">Clients, audits, GST, compliance, documents and billing in one place, with AI that drafts and people who decide.</p></div>
        <p className="text-slate-400">VTAB Square</p>
      </div>
      <div className="flex items-center justify-center p-5">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Logo /></div>
          {notice && <div className="mb-4 rounded-md border border-teal/40 bg-teal-soft px-3 py-2 text-[13px]">{notice}{devLink && <div className="mt-1"><a className="underline font-medium" href={devLink}>Open reset link (local dev)</a></div>}</div>}

          {mode === "login" && (
            <>
              <h1 className="mb-5 text-[22px] font-semibold">Sign in</h1>
              <Form key={pick} initial={pick ? { email: `${pick}@demo.ca360.test`, password: "Demo@12345" } : {}} submit={mfa ? "Verify and sign in" : "Sign in"} onSubmit={go}
                fields={[{ name: "email", label: "Email", type: "email", required: true }, { name: "password", label: "Password", type: "password", required: true }, { name: "code", label: "6-digit code from your authenticator app", show: () => mfa, required: true }]} />
              <div className="mt-3 text-right">
                <button type="button" className="text-[13px] text-teal hover:underline" onClick={() => { setNotice(""); setDevLink(""); setMode("forgot"); }}>Forgot password?</button>
              </div>
            </>
          )}

          {mode === "forgot" && (
            <>
              <h1 className="mb-2 text-[22px] font-semibold">Reset password</h1>
              <p className="mb-5 text-[13px] text-mute">Enter your email address to receive a one-time reset link.</p>
              <Form submit="Send reset link" onSubmit={requestReset} fields={[{ name: "email", label: "Email", type: "email", required: true }]} />
              <div className="mt-4 text-center">
                <button type="button" className="text-[13px] text-teal hover:underline" onClick={() => { setNotice(""); setDevLink(""); setMode("login"); }}>Back to sign in</button>
              </div>
            </>
          )}

          {mode === "reset" && (
            <>
              <h1 className="mb-2 text-[22px] font-semibold">Set new password</h1>
              <p className="mb-5 text-[13px] text-mute">Use at least 10 characters with letters and a number or symbol.</p>
              <Form submit="Update password" onSubmit={confirmReset} fields={[{ name: "new_password", label: "New password", type: "password", required: true }]} />
              <div className="mt-4 text-center">
                <button type="button" className="text-[13px] text-teal hover:underline" onClick={() => { setNotice(""); setMode("login"); }}>Back to sign in</button>
              </div>
            </>
          )}

          {mode === "login" && data?.demo && (
            <div className="mt-8 border-t border-line pt-5">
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
