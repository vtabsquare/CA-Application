"use client";
import { Row, when } from "@/lib/api";

export function Thread({ list, staff }: { list: Row[]; staff?: boolean }) {
  return list.length ? <div className="space-y-2">{list.map((m) => <div key={m.id} className={`max-w-[80%] rounded-lg px-3 py-2 ${m.from_client !== staff ? "ml-auto bg-teal-soft" : "bg-page"}`}><div className="text-[13px] text-mute">{m.user}, {when(m.created_at)}</div><div className="whitespace-pre-wrap">{m.body}</div></div>)}</div> : <p className="text-mute">No messages yet.</p>;
}
