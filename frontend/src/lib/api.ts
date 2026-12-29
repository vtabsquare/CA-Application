"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useMemo, useSyncExternalStore } from "react";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Row = Record<string, any>;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

let _reads = 0, _writes = 0;
let _snap = { reads: 0, writes: 0 };
const _listeners = new Set<() => void>();
const _emit = () => {
  _snap = { reads: _reads, writes: _writes };
  _listeners.forEach((fn) => fn());
};
export const useNetworkActivity = () =>
  useSyncExternalStore(
    (cb) => {
      _listeners.add(cb);
      return () => _listeners.delete(cb);
    },
    () => _snap,
    () => _snap,
  );

export async function api<T = Row>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  const isWrite = method.toUpperCase() !== "GET" && method.toUpperCase() !== "HEAD";
  if (isWrite) _writes++;
  else _reads++;
  _emit();
  let res: Response;
  try {
    res = await fetch("/api/v1" + path, {
      method,
      headers: { "X-CA360": "1", ...(body && !form ? { "Content-Type": "application/json" } : {}) },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(res.status, typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.");
    return data as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    throw new ApiError(0, "The server is not responding. Check that the app is still running.");
  } finally {
    if (isWrite) _writes = Math.max(0, _writes - 1);
    else _reads = Math.max(0, _reads - 1);
    _emit();
  }
}

export function useApi<T = Row>(path: string | null) {
  return useQuery<T, ApiError>({ queryKey: [path], queryFn: () => api<T>(path!), enabled: !!path });
}

/** Refreshes everything on screen after a change, so no figure is left stale. */
export function useRefresh() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries();
}

export const useMe = () => useQuery<Row, ApiError>({ queryKey: ["/auth/me"], queryFn: () => api("/auth/me"), staleTime: 300_000, refetchOnWindowFocus: false });
export function useCan() {
  const { data } = useMe();
  return (p: string) => !!data?.permissions?.includes(p);
}
export const useParam = (k: string) => useSearchParams().get(k) || "";

export function useLookups() {
  const can = useCan();
  const { data } = useApi<Row>(can("clients.read") ? "/lookups" : null);
  return useMemo(() => {
    const d = data || { users: [], clients: [], engagements: [] };
    const opt = (l: Row[]) => l.map((x) => ({ value: x.id as string, label: x.name as string }));
    const find = (l: Row[]) => {
      const mp = new Map(l.map((x) => [x.id, x.name]));
      return (id?: string | null) => (id && mp.get(id)) || "";
    };
    return {
      users: opt(d.users), clients: opt(d.clients.filter((c: Row) => c.status !== "Archived")), engagements: d.engagements as Row[], withBooks: (d.clients.find((c: Row) => c.books)?.id || "") as string,
      engagementOptions: (client?: string) => opt(d.engagements.filter((e: Row) => !client || e.client_id === client)),
      user: find(d.users), client: find(d.clients), engagement: find(d.engagements),
    };
  }, [data]);
}

export const inr = (v: unknown, dp = 0) => (v === null || v === undefined || v === "" ? "–" : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: dp, maximumFractionDigits: dp || 0 }).format(Number(v)));
export const inr2 = (v: unknown) => inr(v, 2);
export const short = (v: number) => {
  const a = Math.abs(v);
  return a >= 1e7 ? `₹${+(v / 1e7).toFixed(2)} Cr` : a >= 1e5 ? `₹${+(v / 1e5).toFixed(2)} L` : a >= 1e3 ? `₹${+(v / 1e3).toFixed(1)}K` : `₹${v}`;
};
export const day = (v?: string | null) => (v ? new Date(v.length === 10 ? v + "T00:00:00" : v).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }) : "–");
export const when = (v?: string | null) => (v ? new Date(v).toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "–");
export const monthName = (ym: string) => new Date(ym + "-01T00:00:00").toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
export const size = (b: number) => (b > 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
export const today = () => new Date().toLocaleDateString("en-CA");
export function fyList(n = 5) {
  const d = new Date(), y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  return Array.from({ length: n }, (_, i) => `${y + 1 - i}-${String(y + 2 - i).slice(2)}`);
}
export const thisFy = () => fyList(2)[1];

export async function download(id: string) {
  const { url } = await api<{ url: string }>(`/documents/${id}/link`, "POST");
  window.location.assign(url);
}
