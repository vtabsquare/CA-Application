"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BarChart3, Bell, Bot, Briefcase, Building2, CalendarCheck, ClipboardCheck, FileSpreadsheet, FileText, FolderLock, Gavel, HandCoins, History, Landmark, LayoutDashboard, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Receipt, Scale, Search, Settings, Users, UserRound, UserSearch, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { api, ApiError, Row, useApi, useCan, useMe, useNetworkActivity, useRefresh, when } from "@/lib/api";
import { Toasts } from "./ui";

const NAV: [string, [string, string, LucideIcon, string][]][] = [
  ["Practice", [["Dashboard", "/", LayoutDashboard, "dashboard.read"], ["Clients", "/clients/", Building2, "clients.read"], ["Leads and onboarding", "/crm/", UserSearch, "crm.read"], ["Engagements", "/engagements/", Briefcase, "engagements.read"], ["Tasks", "/tasks/", ClipboardCheck, "tasks.read"], ["Documents", "/documents/", FolderLock, "documents.read"]]],
  ["Audit", [["Audit Studio", "/audit/", FileSpreadsheet, "audits.read"], ["Financial analysis", "/accounting/", BarChart3, "accounting.read"]]],
  ["Tax and compliance", [["Compliance calendar", "/compliance/", CalendarCheck, "compliance.read"], ["GST", "/gst/", Receipt, "gst.read"], ["Income tax", "/income-tax/", Landmark, "compliance.read"], ["TDS and TCS", "/tds/", Scale, "compliance.read"], ["ROC and MCA", "/roc/", Gavel, "compliance.read"], ["Notices", "/notices/", FileText, "notices.read"]]],
  ["Firm", [["AI Agent Centre", "/ai/", Bot, "ai.execute"], ["Billing", "/billing/", HandCoins, "billing.read"], ["Team and time", "/team/", Users, "employees.read"], ["Reports", "/reports/", BarChart3, "reports.read"], ["Activity log", "/activity/", History, "activity.read"], ["Firm settings", "/settings/", Settings, "tenant.settings.manage"]]],
];
const OPEN = ["/login/", "/invite/"];
const normPath = (p: string) => (!p || p === "/" ? "/" : p.replace(/\/+$/, "") + "/");

function GlobalLoader({ navBusy }: { navBusy: boolean }) {
  const { reads, writes } = useNetworkActivity();
  // Only block the viewport for explicit mutations or route changes; page reads use the top progress bar + <Load> skeletons so background refetches never cover toasts.
  const showCard = writes > 0 || navBusy;
  const active = reads > 0 || writes > 0 || navBusy;
  if (!active) return null;
  return (
    <>
      <div aria-hidden className="no-print pointer-events-none fixed inset-x-0 top-0 z-[8000] h-1 overflow-hidden bg-slate-200/80">
        <div className="h-full w-full animate-pulse bg-teal" />
      </div>
      {showCard && (
        <div
          role="status"
          aria-live="polite"
          className="no-print fixed inset-0 z-[9000] flex items-center justify-center bg-slate-900/20 p-4 backdrop-blur-[1px]"
        >
          <div className="flex flex-col items-center gap-3 rounded-xl border border-navy/15 bg-white px-8 py-6 shadow-2xl">
            <Logo />
            <svg className="ca360-spin h-10 w-10 text-teal" viewBox="0 0 36 36" fill="none" aria-hidden>
              <circle cx="18" cy="18" r="14" stroke="#e2e8f0" strokeWidth="3.5" />
              <path d="M18 4a14 14 0 0 1 14 14" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
            </svg>
            <p className="text-[14px] font-medium text-navy">
              {writes > 0 ? "Processing, please wait…" : "Loading, please wait…"}
            </p>
          </div>
        </div>
      )}
    </>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const path = normPath(usePathname());
  const [navBusy, setNavBusy] = useState(false);
  useEffect(() => { setNavBusy(false); }, [path]);
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      const a = (e.target as HTMLElement | null)?.closest("a[href]");
      if (!a) return;
      const href = a.getAttribute("href") || "";
      if (href.startsWith("/") && !href.startsWith("/api/") && normPath(href.split("?")[0]) !== path) setNavBusy(true);
    };
    document.addEventListener("click", onDocClick, true);
    return () => document.removeEventListener("click", onDocClick, true);
  }, [path]);
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { staleTime: 120_000, gcTime: 600_000, refetchOnWindowFocus: false, retry: (n, e) => !(e instanceof ApiError && e.status >= 400 && e.status < 500) && n < 1 } } }));
  return <QueryClientProvider client={qc}><Toasts><GlobalLoader navBusy={navBusy} /><Gate>{children}</Gate></Toasts></QueryClientProvider>;
}

export const Logo = ({ light }: { light?: boolean }) => (
  <span className="ca-brand inline-flex items-center gap-2 font-semibold">
    <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="7" fill={light ? "#1b3a5f" : "#0f2744"} /><path d="M23 11.5a8 8 0 1 0 0 9" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" /><path d="M13.5 16.5l2.5 2.5 6-6" fill="none" stroke="#2dd4bf" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
    <span className="whitespace-nowrap">VTAB CA360 AI</span>
  </span>
);

function Gate({ children }: { children: ReactNode }) {
  const path = normPath(usePathname()), router = useRouter(), me = useMe();
  const open = OPEN.includes(path), signedOut = me.error?.status === 401 || me.error?.status === 403;
  const home = me.data ? (me.data.role === "client" ? "/portal/" : me.data.role === "platform" ? "/admin/" : "/") : "";
  const alreadySignedIn = !!home && path === "/login/";
  const wrong = !!home && !open && ((home !== "/" && !path.startsWith(home) && path !== "/account/") || (home === "/" && (path.startsWith("/portal/") || path.startsWith("/admin/"))));
  useEffect(() => {
    if (!open && signedOut) router.replace("/login/");
    else if (alreadySignedIn || wrong) router.replace(home);
  }, [open, signedOut, alreadySignedIn, wrong, home, router]);
  if (open && !alreadySignedIn) return <>{children}</>;
  if (me.error && !signedOut) return <div className="p-10 text-center"><p className="mb-3">{me.error.message}</p><button className="underline" onClick={() => me.refetch()}>Try again</button></div>;
  if (!me.data || alreadySignedIn || wrong) return (
    <div aria-busy="true" aria-label="Loading workspace" className="flex min-h-screen flex-col items-center justify-center bg-page p-6">
      <div className="flex flex-col items-center gap-4 rounded-xl border border-line bg-white px-10 py-8 shadow-sm">
        <Logo />
        <svg className="ca360-spin h-10 w-10 text-navy" viewBox="0 0 36 36" fill="none" aria-hidden>
          <circle cx="18" cy="18" r="14" stroke="#e2e8f0" strokeWidth="3.5" />
          <path d="M18 4a14 14 0 0 1 14 14" stroke="currentColor" strokeWidth="3.5" strokeLinecap="round" />
        </svg>
        <div className="text-center">
          <p className="font-medium text-navy">Loading workspace…</p>
          <p className="mt-0.5 text-[13px] text-mute">Verifying session and permissions</p>
        </div>
      </div>
    </div>
  );
  return <Frame me={me.data} home={home}>{children}</Frame>;
}

function Frame({ me, home, children }: { me: Row; home: string; children: ReactNode }) {
  const can = useCan(), path = usePathname();
  const [small, setSmall] = useState(false), [drawer, setDrawer] = useState(false);
  const staff = home === "/";
  useEffect(() => setDrawer(false), [path]);
  const nav = (mini: boolean) => (
    <nav aria-label="Main" className="ca-nav grow overflow-y-auto px-2 pb-4">
      {NAV.map(([group, items]) => {
        const l = items.filter((i) => can(i[3]));
        return l.length ? (
          <div key={group} className="ca-nav-group mt-4">
            {!mini && <div className="ca-nav-label px-3 pb-1 text-[12px] text-slate-400">{group}</div>}
            {l.map(([label, href, Icon]) => {
              const on = href === "/" ? path === "/" : path.startsWith(href);
              return <Link key={href} href={href} title={mini ? label : undefined} aria-label={label} aria-current={on ? "page" : undefined} className={`ca-nav-link flex items-center gap-2.5 rounded-md px-3 py-[7px] ${on ? "bg-white/15 font-medium text-white" : "text-slate-200 hover:bg-white/10"} ${mini ? "justify-center" : ""}`}><Icon size={17} className="shrink-0" />{!mini && label}</Link>;
            })}
          </div>
        ) : null;
      })}
    </nav>
  );
  return (
    <div className="ca-shell flex min-h-screen">
      {staff && (
        <aside className={`ca-sidebar no-print sticky top-0 hidden h-screen shrink-0 flex-col bg-navy text-white lg:flex ${small ? "w-[64px]" : "w-[240px]"}`}>
          <div className="ca-sidebar-logo flex h-14 shrink-0 items-center px-3.5">{small ? null : <Logo light />}<button aria-label={small ? "Expand menu" : "Collapse menu"} className="ml-auto rounded p-1 hover:bg-white/10" onClick={() => setSmall(!small)}>{small ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button></div>
          {nav(small)}
        </aside>
      )}
      {drawer && <div className="fixed inset-0 z-40 bg-navy/40 lg:hidden" onClick={() => setDrawer(false)}><aside className="ca-sidebar flex h-full w-[270px] flex-col bg-navy text-white" onClick={(e) => e.stopPropagation()}><div className="ca-sidebar-logo flex h-14 items-center px-4"><Logo light /></div>{nav(false)}</aside></div>}
      <div className="flex min-w-0 grow flex-col">
        <header className="ca-topbar no-print sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-white px-3 sm:px-5">
          {staff && <button aria-label="Open menu" className="rounded p-1.5 hover:bg-page lg:hidden" onClick={() => setDrawer(true)}><Menu size={20} /></button>}
          {!staff && <span className="hidden sm:block"><Logo /></span>}
          <FirmPicker me={me} />
          {staff && <Find />}
          <div className="ml-auto flex items-center gap-1">
            {me.firm && <Alerts />}
            <Link href="/account/" className="ca-profile flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-page"><span className="ca-avatar" aria-hidden="true">{String(me.user.name || "").trim().split(/\s+/).slice(0, 2).map((x: string) => x[0]).join("").toUpperCase() || <UserRound size={17} />}</span><span className="hidden text-left leading-tight md:block"><span className="block font-medium">{me.user.name}</span><span className="block text-[12px] text-mute">{me.role_name}</span></span></Link>
            <button aria-label="Sign out" title="Sign out" className="rounded-md p-2 hover:bg-page" onClick={async () => { await api("/auth/logout", "POST").catch(() => {}); window.location.assign("/login/"); }}><LogOut size={18} /></button>
          </div>
        </header>
        <main className="ca-main min-w-0 grow p-3 sm:p-5">{children}</main>
      </div>
    </div>
  );
}

function FirmPicker({ me }: { me: Row }) {
  if (!me.firm) return <span className="ca-firm font-medium">Platform console</span>;
  if (me.firms.length < 2) return <span className="ca-firm hidden truncate font-medium sm:inline-flex"><Building2 size={17} aria-hidden="true" /><span className="truncate">{me.firm.name}</span></span>;
  return <select aria-label="Firm" className="input !w-auto" value={me.firm.id} onChange={async (e) => { await api(`/auth/switch/${e.target.value}`, "POST"); window.location.assign("/"); }}>{me.firms.map((f: Row) => <option key={f.id} value={f.id}>{f.name}</option>)}</select>;
}

function useOutside(close: () => void) {
  const ref = useRef<HTMLDivElement>(null), fn = useRef(close);
  useEffect(() => { fn.current = close; });
  useEffect(() => {
    const h = (e: Event) => { if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) fn.current(); };
    document.addEventListener("mousedown", h);
    document.addEventListener("keydown", h);
    return () => { document.removeEventListener("mousedown", h); document.removeEventListener("keydown", h); };
  }, []);
  return ref;
}

function Find() {
  const [q, setQ] = useState(""), [term, setTerm] = useState(""), [show, setShow] = useState(false);
  useEffect(() => { const t = setTimeout(() => setTerm(q.trim()), 250); return () => clearTimeout(t); }, [q]);
  const { data, isFetching } = useApi<Row[]>(term.length > 1 ? `/search?q=${encodeURIComponent(term)}` : null);
  const ref = useOutside(() => setShow(false));
  return (
    <div ref={ref} className="ca-search relative w-full max-w-sm">
      <Search size={16} className="absolute left-2.5 top-2.5 text-mute" />
      <input aria-label="Search clients, tasks, documents and more" placeholder="Search your workspace" className="input !bg-page !pl-8" value={q} onFocus={() => setShow(true)} onChange={(e) => { setQ(e.target.value); setShow(true); }} />
      {show && term.length > 1 && (
        <div className="absolute mt-1 max-h-96 w-full min-w-[260px] overflow-y-auto rounded-lg border border-line bg-white py-1 shadow-xl">
          {data?.map((r, i) => <Link key={i} href={r.link} onClick={() => { setShow(false); setQ(""); }} className="flex justify-between gap-3 px-3 py-2 hover:bg-page"><span className="min-w-0 truncate">{r.title}</span><span className="shrink-0 text-mute">{r.kind}</span></Link>)}
          {!data?.length && <div className="px-3 py-3 text-mute">{isFetching ? "Searching…" : "Nothing found."}</div>}
        </div>
      )}
    </div>
  );
}

function Alerts() {
  const { data } = useApi("/notifications"), refresh = useRefresh();
  const [show, setShow] = useState(false), ref = useOutside(() => setShow(false));
  return (
    <div ref={ref} className="relative">
      <button aria-label={`Notifications, ${data?.unread || 0} unread`} aria-expanded={show} className="relative rounded-md p-2 hover:bg-page" onClick={() => setShow(!show)}><Bell size={18} />{!!data?.unread && <span className="absolute right-0.5 top-0.5 min-w-4 rounded-full bg-red-700 px-1 text-center text-[10px] leading-4 text-white">{data.unread}</span>}</button>
      {show && (
        <div className="absolute right-0 mt-1 w-[min(360px,90vw)] rounded-lg border border-line bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-line px-3 py-2"><strong>Notifications</strong>{!!data?.unread && <button className="text-teal" onClick={async () => { await api("/notifications/read", "POST"); refresh(); }}>Mark all read</button>}</div>
          <div className="max-h-96 overflow-y-auto">{data?.items?.length ? data.items.map((n: Row) => <Link key={n.id} href={n.link || "/"} onClick={() => setShow(false)} className={`block border-b border-line px-3 py-2 last:border-0 hover:bg-page ${n.read_at ? "text-mute" : ""}`}>{n.title}<span className="block text-[12px] text-mute">{when(n.created_at)}</span></Link>) : <div className="p-4 text-center text-mute">No notifications.</div>}</div>
        </div>
      )}
    </div>
  );
}
