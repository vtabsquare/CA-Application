"use client";
import { useState } from "react";
import { Tasks } from "@/components/shared";
import { Page, Tabs } from "@/components/ui";
import { useParam } from "@/lib/api";

export default function P() {
  const [tab, setTab] = useState("All tasks"), id = useParam("id");
  return <Page title="Tasks"><Tabs tabs={["All tasks", "My tasks"]} value={tab} onChange={setTab} /><Tasks key={tab + id} mine={tab === "My tasks"} openId={id} /></Page>;
}
