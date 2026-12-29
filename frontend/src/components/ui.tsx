"use client";
import { AlertTriangle, ArrowDown, ArrowUp, CheckCircle2, ChevronLeft, ChevronRight, Eye, EyeOff, Loader2, Search, X } from "lucide-react";
import Link from "next/link";
import { createContext, ReactNode, useCallback, useContext, useEffect, useId, useMemo, useRef, useState } from "react";
import { ApiError, Row, useRefresh } from "@/lib/api";

/* ---------- messages ---------- */
type Toast = { id: number; text: string; bad?: boolean };
const ToastCtx = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function Toasts({ children }: { children: ReactNode }) {
  const [list, setList] = useState<Toast[]>([]), box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // A popover sits above open dialogs, so messages are never hidden behind one.
    const b = box.current;
    if (!b?.showPopover) return;
    try {
      if (b.matches(":popover-open")) b.hidePopover();
      if (list.length) b.showPopover();
    } catch {
      // Fallback safely if popover state changes mid-transition
    }
  }, [list]);
  const add = useCallback((text: string, bad?: boolean) => {
    const id = Date.now() + Math.random();
    setList((l) => [...l.slice(-3), { id, text, bad }]);
    setTimeout(() => setList((l) => l.filter((t) => t.id !== id)), bad ? 9000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={add}>
      {children}
      <div ref={box} popover="manual" className="no-print fixed inset-auto bottom-4 right-4 z-[10000] m-0 w-[min(420px,calc(100vw-2rem))] space-y-2 bg-transparent text-ink" role="status" aria-live="polite">
        {list.map((t) => (
          <div key={t.id} className={`flex items-start gap-2 rounded-lg border bg-white p-3 shadow-lg ${t.bad ? "border-red-300" : "border-line"}`}>
            {t.bad ? <AlertTriangle size={18} className="mt-0.5 shrink-0 text-red-700" /> : <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-teal" />}
            <span className="grow">{t.text}</span>
            <button aria-label="Dismiss" onClick={() => setList((l) => l.filter((x) => x.id !== t.id))}><X size={16} /></button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/** Runs a change on the server, shows the real result, then refreshes the screen. */
export function useAct() {
  const toast = useToast(), refresh = useRefresh();
  const [busy, setBusy] = useState(false);
  const act = async <T,>(fn: () => Promise<T>, ok?: string | ((r: T) => string)): Promise<T | undefined> => {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast(typeof ok === "string" ? ok : ok(r));
      refresh();
      return r;
    } catch (e) {
      toast(e instanceof Error ? e.message : "Something went wrong.", true);
    } finally {
      setBusy(false);
    }
  };
  return { act, busy };
}

/* ---------- basics ---------- */
const kinds = { primary: "bg-navy text-white hover:bg-navy-2", plain: "border border-[#cbd3db] bg-white hover:bg-page", danger: "border border-red-300 bg-white text-red-800 hover:bg-red-50", ghost: "text-teal hover:bg-teal-soft" };
export function Button({ kind = "plain", busy, small, children, className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: keyof typeof kinds; busy?: boolean; small?: boolean }) {
  return (
    <button type="button" {...p} disabled={p.disabled || busy} data-kind={kind} className={`ca-button inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium disabled:opacity-50 ${small ? "px-2.5 py-1 text-[13px]" : "px-3.5 py-2"} ${kinds[kind]} ${className}`}>
      {busy && <Loader2 size={15} className="ca360-spin" />}
      {children}
    </button>
  );
}
export function Page({ title, note, actions, back, children }: { title: ReactNode; note?: ReactNode; actions?: ReactNode; back?: { href: string; label: string }; children: ReactNode }) {
  return (
    <div className="ca-page mx-auto max-w-[1600px]">
      {back && <nav aria-label="Breadcrumb" className="mb-1"><Link href={back.href} className="inline-flex items-center gap-1 text-mute hover:text-ink"><ChevronLeft size={15} />{back.label}</Link></nav>}
      <header className="ca-pagehead mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="ca-page-title text-[22px] font-semibold leading-tight">{title}</h1>
          {note && <div className="ca-page-note mt-1 max-w-3xl text-mute">{note}</div>}
        </div>
        <div className="no-print flex flex-wrap gap-2">{actions}</div>
      </header>
      {children}
    </div>
  );
}
export function Card({ title, right, children, className = "", flush }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; flush?: boolean }) {
  return (
    <section className={`ca-card min-w-0 rounded-lg border border-line bg-white ${className}`}>
      {title && <div className="ca-card-head flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3"><h2 className="font-semibold">{title}</h2>{right}</div>}
      <div className={flush ? "" : "p-4"}>{children}</div>
    </section>
  );
}
const tones: Record<string, string> = { good: "bg-green-100 text-green-900", warn: "bg-amber-100 text-amber-900", bad: "bg-red-100 text-red-900", info: "bg-blue-100 text-blue-900", none: "bg-slate-100 text-slate-700" };
const toneOf: Record<string, string> = {
  good: "Active,Completed,Approved,Paid,Matched,Done,Resolved,Won,Signed,Accepted,Agreed,Filed,Low,Submitted,Closed,Explained,Investigated,active,Edited",
  warn: "Pending Review,Under Review,Part paid,Medium,Pending Information,On Hold,Documents Requested,Submitted for review,Requested,Unresolved,Suspended,Returned,Rework Required,Reviewed,In review,Answered,Negotiation,Superseded,Not assessed",
  bad: "Overdue,High,Critical,Significant,Escalated,Rejected,Cancelled,Lost,suspended,Exception,Failed,Not available",
  info: "In Progress,In progress,Issued,Open,Assigned,Fieldwork,Drafting,Proposed,Received,Documents Received,Planning,Registered,Qualified,Proposal sent,Contacted,Meeting scheduled,Response received,Reported",
};
const toneMap = Object.fromEntries(Object.entries(toneOf).flatMap(([t, l]) => l.split(",").map((s) => [s, t])));
export const Badge = ({ children, tone }: { children: string; tone?: keyof typeof tones }) => <span className={`ca-badge inline-flex items-center whitespace-nowrap rounded px-2 py-0.5 text-[12px] font-medium ${tones[tone || toneMap[children] || "none"]}`}>{children || "–"}</span>;
export const Status = ({ row }: { row: Row }) => <span className="inline-flex flex-wrap gap-1"><Badge>{row.status}</Badge>{row.overdue && <Badge>Overdue</Badge>}</span>;
export const Empty = ({ children }: { children: ReactNode }) => <div className="px-4 py-10 text-center text-mute">{children}</div>;
export const Note = ({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warn" | "bad" }) => <div className={`ca-note mb-4 rounded-md border px-3.5 py-2.5 ${tone === "bad" ? "border-red-200 bg-red-50" : tone === "warn" ? "border-amber-200 bg-amber-50" : "border-blue-200 bg-blue-50"}`}>{children}</div>;
export function Load({ q, children, compact }: { q: { isLoading: boolean; isPending?: boolean; error: ApiError | null; refetch: () => unknown }; children: ReactNode; compact?: boolean }) {
  if (q.error) return <Card><div className="py-6 text-center"><p className="mb-3">{q.error.message}</p><Button onClick={() => q.refetch()}>Try again</Button></div></Card>;
  if (q.isLoading || q.isPending) {
    if (compact) return <div aria-busy="true" aria-label="Loading" className="h-28 animate-pulse rounded-lg border border-line bg-slate-200/50" />;
    return (
      <div aria-busy="true" aria-label="Loading" className="space-y-4">
        <div className="flex items-center gap-2.5 rounded-lg border border-line bg-white px-4 py-3 text-[13px] text-mute shadow-xs">
          <Loader2 size={16} className="ca360-spin text-teal" />
          <span>Loading data, please wait…</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {[0, 1, 2].map((i) => <div key={i} className="h-20 animate-pulse rounded-lg border border-line bg-slate-200/60" />)}
        </div>
        <div className="h-44 animate-pulse rounded-lg border border-line bg-slate-200/50" />
      </div>
    );
  }
  return <>{children}</>;
}
export function Tabs({ tabs, value, onChange }: { tabs: string[]; value: string; onChange: (t: string) => void }) {
  return (
    <div role="tablist" className="ca-tabs no-print mb-4 flex flex-wrap gap-x-1 gap-y-0.5 border-b border-line">
      {tabs.map((t) => (
        <button key={t} role="tab" aria-selected={t === value} onClick={() => onChange(t)} className={`whitespace-nowrap border-b-2 px-2.5 py-2 text-[13.5px] font-medium ${t === value ? "border-teal text-teal" : "border-transparent text-mute hover:text-ink"}`}>{t}</button>
      ))}
    </div>
  );
}
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">{items.map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-[13px] text-mute">{k}</dt><dd className="break-words">{v === 0 ? "0" : v || "–"}</dd></div>)}</dl>;
}

/* ---------- table ---------- */
export type Col = { key: string; label: string; render?: (r: Row) => ReactNode; value?: (r: Row) => string | number; right?: boolean; wide?: boolean };
export function Table({ rows, cols, search = true, empty = "Nothing here yet.", onRow, filters, pageSize = 25, title, right }: { rows: Row[]; cols: Col[]; search?: boolean; empty?: ReactNode; onRow?: (r: Row) => void; filters?: { key: string; label: string }[]; pageSize?: number; title?: ReactNode; right?: ReactNode }) {
  const [q, setQ] = useState(""), [sort, setSort] = useState<{ k: string; up: boolean } | null>(null), [pg, setPg] = useState(0), [f, setF] = useState<Record<string, string>>({});
  const val = (r: Row, c: Col) => (c.value ? c.value(r) : (r[c.key] ?? ""));
  const shown = useMemo(() => {
    let l = rows.filter((r) => Object.entries(f).every(([k, v]) => !v || String(r[k]) === v));
    if (q) l = l.filter((r) => cols.some((c) => String(val(r, c)).toLowerCase().includes(q.toLowerCase())));
    if (sort) {
      const c = cols.find((x) => x.key === sort.k)!;
      l = [...l].sort((a, b) => {
        const x = val(a, c), y = val(b, c), n = Number(x) - Number(y);
        const r = x !== "" && y !== "" && !Number.isNaN(n) ? n : String(x).localeCompare(String(y));
        return sort.up ? r : -r;
      });
    }
    return l;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, q, sort, f]);
  const pages = Math.max(1, Math.ceil(shown.length / pageSize)), at = Math.min(pg, pages - 1);
  const bar = search && rows.length > 6;
  return (
    <section className="ca-card ca-table min-w-0 rounded-lg border border-line bg-white">
      {(title || right || bar || filters) && (
        <div className="ca-table-tools no-print flex flex-wrap items-center gap-2 border-b border-line px-4 py-2.5">
          {title && <h2 className="mr-2 font-semibold">{title}</h2>}
          {bar && <label className="relative"><span className="sr-only">Search this table</span><Search size={15} className="absolute left-2.5 top-2.5 text-mute" /><input className="input !w-56 !pl-8" placeholder="Search this table" value={q} onChange={(e) => { setQ(e.target.value); setPg(0); }} /></label>}
          {filters?.map((x) => (
            <select key={x.key} aria-label={x.label} className="input !w-auto max-w-[210px]" value={f[x.key] || ""} onChange={(e) => { setF({ ...f, [x.key]: e.target.value }); setPg(0); }}>
              <option value="">{x.label}</option>
              {[...new Set(rows.map((r) => String(r[x.key] ?? "")))].filter(Boolean).sort().map((o) => <option key={o}>{o}</option>)}
            </select>
          ))}
          <div className="ml-auto flex gap-2">{right}</div>
        </div>
      )}
      {!shown.length ? <Empty>{rows.length ? "No rows match." : empty}</Empty> : (
        <div className="overflow-x-auto">
          <table className="ca-data-table w-full text-left">
            <thead>
              <tr className="border-b border-line text-[13px] text-mute">
                {cols.map((c) => (
                  <th key={c.key} scope="col" aria-sort={sort?.k === c.key ? (sort.up ? "ascending" : "descending") : undefined} className={`px-4 py-2 font-medium ${c.right ? "text-right" : ""}`}>
                    {c.label && <button className="inline-flex items-center gap-1 whitespace-nowrap hover:text-ink" onClick={() => setSort({ k: c.key, up: sort?.k === c.key ? !sort.up : true })}>{c.label}{sort?.k === c.key && (sort.up ? <ArrowUp size={13} /> : <ArrowDown size={13} />)}</button>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.slice(at * pageSize, (at + 1) * pageSize).map((r, i) => (
                <tr key={r.id || i} onClick={onRow ? () => onRow(r) : undefined} className={`border-b border-line last:border-0 ${onRow ? "cursor-pointer hover:bg-page" : ""}`}>
                  {cols.map((c, j) => (
                    <td key={c.key} className={`px-4 py-2.5 align-top ${c.right ? "whitespace-nowrap text-right" : ""} ${c.wide ? "min-w-[240px]" : ""} ${/(_on|_at|_ref|^code$|date|voucher_no|invoice_no|number)$/.test(c.key) ? "whitespace-nowrap" : ""}`}>
                      {onRow && j === 0 ? <button className="text-left font-medium text-[#1757ac] hover:underline" onClick={(e) => { e.stopPropagation(); onRow(r); }}>{c.render ? c.render(r) : r[c.key] || "–"}</button> : c.render ? c.render(r) : (r[c.key] ?? "") === "" ? "–" : String(r[c.key])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <div className="ca-table-footer no-print flex items-center justify-end gap-2 border-t border-line px-4 py-2 text-mute">
          <span>{at * pageSize + 1} to {Math.min(shown.length, (at + 1) * pageSize)} of {shown.length}</span>
          <Button small aria-label="Previous page" disabled={!at} onClick={() => setPg(at - 1)}><ChevronLeft size={15} /></Button>
          <Button small aria-label="Next page" disabled={at >= pages - 1} onClick={() => setPg(at + 1)}><ChevronRight size={15} /></Button>
        </div>
      )}
    </section>
  );
}

/* ---------- dialogs and forms ---------- */
export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null), id = useId();
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  return (
    <dialog ref={ref} aria-labelledby={id} onCancel={(e) => { e.preventDefault(); onClose(); }} className={`ca-dialog m-auto max-h-[92vh] w-[calc(100vw-1.5rem)] overflow-y-auto rounded-xl p-0 text-ink shadow-2xl backdrop:bg-navy/40 ${wide ? "max-w-4xl" : "max-w-xl"}`}>
      <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-white px-5 py-3"><h2 id={id} className="text-[17px] font-semibold">{title}</h2><button aria-label="Close" className="rounded p-1 hover:bg-page" onClick={onClose}><X size={18} /></button></div>
      <div className="p-5">{children}</div>
    </dialog>
  );
}
export type Field = { name: string; label: string; type?: "text" | "textarea" | "select" | "date" | "number" | "checkbox" | "email" | "password" | "file" | "month"; options?: ({ value: string; label: string } | string)[]; required?: boolean; help?: string; full?: boolean; rows?: number; accept?: string; show?: (v: Row) => boolean; nullable?: boolean; step?: string };
const opt = (o: { value: string; label: string } | string) => (typeof o === "string" ? { value: o, label: o } : o);
export function Input({ f, value, set }: { f: Field; value: unknown; set: (v: unknown) => void }) {
  const id = useId(), hid = f.help ? id + "h" : undefined, [showPw, setShowPw] = useState(false);
  const common = { id, className: "input", required: f.required, "aria-describedby": hid };
  const v = (value ?? "") as string;
  if (f.type === "checkbox") return <label className="flex items-start gap-2 py-1"><input type="checkbox" className="mt-1" checked={!!value} onChange={(e) => set(e.target.checked)} /><span>{f.label}{f.help && <span className="block text-[13px] text-mute">{f.help}</span>}</span></label>;
  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-medium">{f.label}{f.required && <span className="text-red-700" title="Required"> *</span>}</label>
      {f.type === "textarea" ? <textarea {...common} rows={f.rows || 3} value={v} onChange={(e) => set(e.target.value)} />
        : f.type === "select" ? <select {...common} value={v} onChange={(e) => set(e.target.value)}><option value="">{f.required ? "Choose" : "None"}</option>{f.options?.map(opt).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
        : f.type === "file" ? <input {...common} type="file" accept={f.accept} onChange={(e) => set(e.target.files?.[0])} />
        : f.type === "password" ? <div className="relative"><input {...common} className="input pr-9" type={showPw ? "text" : "password"} value={v} onChange={(e) => set(e.target.value)} /><button type="button" aria-label={showPw ? "Hide password" : "Show password"} title={showPw ? "Hide password" : "Show password"} className="absolute right-2.5 top-2.5 text-mute hover:text-navy" onClick={() => setShowPw((s) => !s)}>{showPw ? <EyeOff size={17} /> : <Eye size={17} />}</button></div>
        : <input {...common} type={f.type || "text"} step={f.type === "number" ? f.step || "0.01" : undefined} min={f.type === "number" ? 0 : undefined} value={v} onChange={(e) => set(e.target.value)} />}
      {f.help && <p id={hid} className="mt-1 text-[13px] text-mute">{f.help}</p>}
    </div>
  );
}
export function Form({ fields, initial = {}, onSubmit, submit = "Save", onCancel, wide, children }: { fields: Field[]; initial?: Row; onSubmit: (v: Row) => Promise<unknown>; submit?: string; onCancel?: () => void; wide?: boolean; children?: (v: Row, set: (k: string, x: unknown) => void) => ReactNode }) {
  const [v, setV] = useState<Row>(initial), [err, setErr] = useState(""), [busy, setBusy] = useState(false);
  const set = (k: string, x: unknown) => setV((o) => ({ ...o, [k]: x }));
  const go = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    setBusy(true);
    const data = { ...v };
    for (const f of fields) {
      if (f.show && !f.show(v)) { delete data[f.name]; continue; }
      if (typeof data[f.name] === "string") data[f.name] = data[f.name].trim();
      if (!data[f.name] && (f.type === "date" || f.nullable || f.name.endsWith("_id"))) data[f.name] = null;
      if (f.type === "number" && (data[f.name] === "" || data[f.name] == null)) delete data[f.name];
      if (data[f.name] === undefined && !["file", "number"].includes(f.type || "")) data[f.name] = f.type === "checkbox" ? false : "";
    }
    try { await onSubmit(data); } catch (x) { setErr(x instanceof Error ? x.message : "Something went wrong."); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={go}>
      <div className={`grid gap-4 ${wide ? "md:grid-cols-2" : ""}`}>{fields.filter((f) => !f.show || f.show(v)).map((f) => <div key={f.name} className={f.full || f.type === "textarea" ? "md:col-span-full" : ""}><Input f={f} value={v[f.name]} set={(x) => set(f.name, x)} /></div>)}</div>
      {children?.(v, set)}
      {err && <p role="alert" className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-red-900">{err}</p>}
      <div className="mt-5 flex justify-end gap-2">{onCancel && <Button onClick={onCancel}>Cancel</Button>}<Button type="submit" kind="primary" busy={busy}>{submit}</Button></div>
    </form>
  );
}
export function FormModal({ title, onClose, onSubmit, done, note, ...p }: { title: string; onClose: () => void; done?: string; note?: ReactNode } & React.ComponentProps<typeof Form>) {
  const toast = useToast(), refresh = useRefresh();
  return <Modal title={title} onClose={onClose} wide={p.wide}>{note && <Note>{note}</Note>}<Form {...p} onCancel={onClose} onSubmit={async (v) => { await onSubmit(v); if (done) toast(done); refresh(); onClose(); }} /></Modal>;
}
/** Opens dialogs without a state variable for each one. */
export function useDialog() {
  const [node, setNode] = useState<ReactNode>(null);
  return { node, open: (fn: (close: () => void) => ReactNode) => setNode(fn(() => setNode(null))) };
}
