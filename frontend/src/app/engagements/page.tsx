"use client";
import { Engagements } from "@/components/shared";
import { Page } from "@/components/ui";
import { fyList } from "@/lib/api";

export default function P() {
  return <Page title="Engagements" note="Work agreed with each client, from draft to archive."><Engagements years={fyList()} /></Page>;
}
