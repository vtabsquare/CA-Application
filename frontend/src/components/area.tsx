"use client";
import { useState } from "react";
import { AiRun } from "./ai";
import { Obligations } from "./shared";
import { Note, Page, Tabs } from "./ui";
import { useCan } from "@/lib/api";

/** Income tax, TDS and ROC share this screen: the work list for one area, plus its agent. */
export function Area({ title, category, note, limits, agent }: { title: string; category: string; note: string; limits: string; agent: string }) {
  const [tab, setTab] = useState("Filings"), can = useCan();
  return <Page title={title} note={note}><Tabs tabs={can("ai.execute") ? ["Filings", "AI"] : ["Filings"]} value={tab} onChange={setTab} />{tab === "Filings" ? <><Note>{limits}</Note><Obligations category={category} title={title + " items"} /></> : <AiRun agent={agent} />}</Page>;
}
