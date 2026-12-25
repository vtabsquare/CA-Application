"use client";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button, Card, Empty } from "./ui";

// First two slots of a palette checked for colour-blind separation.
const COLORS = ["#245178", "#0d9488"];
export type Series = { key: string; label: string };

/** Bar chart with a table view of the same numbers. */
export function Bars({ title, data, x, series, format = String, horizontal, note }: { title: string; data: Record<string, string | number>[]; x: string; series: Series[]; format?: (n: number) => string; horizontal?: boolean; note?: string }) {
  const [table, setTable] = useState(false);
  const colors = title === "Open tasks by person" ? [COLORS[0], "#b45309"] : COLORS;
  const rows = data.map((d) => ({ ...d, ...Object.fromEntries(series.map((s) => [s.key, Number(d[s.key])])) })) as Record<string, string | number>[];
  const any = rows.some((r) => series.some((s) => r[s.key]));
  const axis = { stroke: "#dce4ed", tick: { fill: "#64748b", fontSize: 12 }, tickLine: false } as const;
  return (
    <Card title={title} right={any && <Button small kind="ghost" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</Button>}>
      {!any ? <Empty>No figures for this period.</Empty> : table ? (
        <div className="overflow-x-auto"><table className="w-full"><thead><tr className="border-b border-line text-left text-[13px] text-mute"><th className="py-1.5 font-medium">{title}</th>{series.map((s) => <th key={s.key} className="py-1.5 text-right font-medium">{s.label}</th>)}</tr></thead>
          <tbody>{rows.map((r) => <tr key={String(r[x])} className="border-b border-line last:border-0"><td className="py-1.5">{r[x]}</td>{series.map((s) => <td key={s.key} className="py-1.5 text-right">{format(Number(r[s.key]))}</td>)}</tr>)}</tbody></table></div>
      ) : (
        <>
          {series.length > 1 && <div className="mb-2 flex gap-4 text-[13px] text-mute">{series.map((s, i) => <span key={s.key} className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: colors[i] }} />{s.label}</span>)}</div>}
          <div style={{ height: horizontal ? Math.max(120, rows.length * 34 + 30) : 240 }} role="img" aria-label={`${title}. Use Show table for the figures.`}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={rows} layout={horizontal ? "vertical" : "horizontal"} barGap={4} margin={{ left: 0, right: 12, top: 6, bottom: 0 }}>
                <CartesianGrid stroke="#e9eef4" strokeDasharray="3 4" horizontal={!horizontal} vertical={!!horizontal} />
                {horizontal ? <><XAxis type="number" {...axis} axisLine={false} tickFormatter={(v) => format(Number(v))} allowDecimals={false} /><YAxis type="category" dataKey={x} {...axis} width={130} /></> : <><XAxis dataKey={x} {...axis} /><YAxis {...axis} axisLine={false} width={72} tickFormatter={(v) => format(Number(v))} allowDecimals={false} /></>}
                <Tooltip cursor={{ fill: "#0f27440d" }} formatter={(v, n) => [format(Number(v)), n]} contentStyle={{ borderRadius: 8, borderColor: "#e1e6eb", fontSize: 13 }} itemStyle={{ color: "#1c2733" }} />
                {series.map((s, i) => <Bar key={s.key} dataKey={s.key} name={s.label} fill={colors[i]} maxBarSize={22} radius={horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]} isAnimationActive={false} />)}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </>
      )}
      {note && <p className="mt-2 text-[13px] text-mute">{note}</p>}
    </Card>
  );
}
