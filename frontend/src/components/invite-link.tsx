"use client";
import { useState } from "react";
import { Button, Modal } from "./ui";

export function InviteLink({ path, email, onClose }: { path: string; email: string; onClose: () => void }) {
  const url = window.location.origin + path, [ok, setOk] = useState(false);
  return <Modal title="Invitation ready" onClose={onClose}><p className="mb-3">Send this link to {email} yourself. The app does not send email. It works once, for 7 days, and is not shown again.</p><p className="break-all rounded-md bg-page p-3 font-mono text-[13px]">{url}</p><div className="mt-4 flex justify-end gap-2"><Button onClick={() => navigator.clipboard.writeText(url).then(() => setOk(true))}>{ok ? "Copied" : "Copy link"}</Button><Button kind="primary" onClick={onClose}>Done</Button></div></Modal>;
}
