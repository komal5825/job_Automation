"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import ChartCard from "@/components/charts/ChartCard";
import { AXIS_TEXT, GRID, MUTED_MARK, SERIES } from "@/components/charts/colors";
import { api, type CompanyRow, type DailyRow, type FailureRow, type MatchDistribution, type Overview, type PlatformRow, type Responses, type WeeklyRow } from "@/lib/api";

const axis = { stroke: GRID, tick: { fill: AXIS_TEXT, fontSize: 12 }, tickLine: false } as const;
const tooltipStyle = { contentStyle: { border: "1px solid #e5e5e5", borderRadius: 6, fontSize: 12, boxShadow: "none" } };
const short = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });

function Tile({ label, value, hint, href }: { label: string; value: number | string; hint?: string; href?: string }) {
  const body = (
    <div className="rounded border bg-white p-4">
      <div className="text-2xl font-semibold tabular-nums">{value}</div>
      <div className="text-sm text-zinc-600">{label}</div>
      {hint && <div className="text-xs text-zinc-400">{hint}</div>}
    </div>
  );
  return href ? <Link href={href} className="block hover:opacity-80">{body}</Link> : body;
}

function Empty({ text }: { text: string }) {
  return <p className="py-6 text-center text-sm text-zinc-500">{text}</p>;
}

type Data = {
  overview: Overview; daily: DailyRow[]; weekly: WeeklyRow[]; platforms: PlatformRow[]; companies: CompanyRow[];
  dist: MatchDistribution; failures: FailureRow[]; responses: Responses;
};

export default function DashboardPage() {
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api<Overview>("/analytics/overview"), api<DailyRow[]>("/analytics/daily?days=14"),
      api<WeeklyRow[]>("/analytics/weekly?weeks=8"), api<PlatformRow[]>("/analytics/platforms"),
      api<CompanyRow[]>("/analytics/companies"), api<MatchDistribution>("/analytics/match-distribution"),
      api<FailureRow[]>("/analytics/failures"), api<Responses>("/analytics/responses"),
    ]).then(([overview, daily, weekly, platforms, companies, dist, failures, responses]) =>
      setD({ overview, daily, weekly, platforms, companies, dist, failures, responses })).catch((e) => setError(e.message));
  }, []);

  if (error) return <p className="text-sm text-red-600">{error}</p>;
  if (!d) return <p className="text-sm text-zinc-500">Loading…</p>;
  const t = d.overview.today;
  const daily = d.daily.map((r) => ({ ...r, label: short(r.date) }));
  const weekly = d.weekly.map((r) => ({ ...r, label: short(r.week_start) }));
  const bins = d.dist.bins.map((b) => ({ ...b, label: `${b.from}–${b.to}` }));
  const nothingYet = d.overview.total_jobs === 0;

  return (
    <section className="space-y-6">
      <div className="flex items-baseline gap-3">
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <span className="ml-auto text-sm text-zinc-500">Today in {d.overview.timezone}</span>
      </div>

      {d.overview.needs_you > 0 && (
        <Link href="/applications" className="block rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
          {d.overview.needs_you} application{d.overview.needs_you > 1 ? "s" : ""} need{d.overview.needs_you > 1 ? "" : "s"} you. Open Applications →
        </Link>
      )}
      {nothingYet && (
        <p className="rounded border bg-white p-4 text-sm">No jobs yet. <Link className="underline" href="/settings">Add companies</Link> and run a search from <Link className="underline" href="/jobs">Jobs</Link>.</p>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Jobs discovered" value={t.discovered} href="/jobs" />
        <Tile label="Jobs analyzed" value={t.analyzed} />
        <Tile label="Eligible" value={t.eligible} />
        <Tile label="Resumes generated" value={t.resumes} />
        <Tile label="Submitted" value={t.submitted} hint="counts toward daily limit" href="/applications" />
        <Tile label="Pending" value={t.pending} href="/applications" />
        <Tile label="Failed" value={t.failed} href="/applications" />
        <Tile label="Skipped" value={t.skipped} hint="filtered or below threshold" />
      </div>

      <ChartCard title="Daily activity, last 14 days" note="How many jobs moved through each step each day."
        table={{ columns: ["Date", "Discovered", "Eligible", "Submitted"], rows: daily.map((r) => [r.label, r.discovered, r.eligible, r.submitted]) }}>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={daily} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
              <CartesianGrid stroke={GRID} vertical={false} />
              <XAxis dataKey="label" {...axis} interval="preserveStartEnd" minTickGap={24} />
              <YAxis {...axis} allowDecimals={false} axisLine={false} />
              <Tooltip {...tooltipStyle} />
              <Legend iconType="plainline" wrapperStyle={{ fontSize: 12, color: AXIS_TEXT }} />
              <Line type="linear" dataKey="discovered" name="Discovered" stroke={SERIES.blue} strokeWidth={2} dot={{ r: 3.5, strokeWidth: 2, stroke: "#fff", fill: SERIES.blue }} />
              <Line type="linear" dataKey="eligible" name="Eligible" stroke={SERIES.orange} strokeWidth={2} dot={{ r: 3.5, strokeWidth: 2, stroke: "#fff", fill: SERIES.orange }} />
              <Line type="linear" dataKey="submitted" name="Submitted" stroke={SERIES.aqua} strokeWidth={2} dot={{ r: 3.5, strokeWidth: 2, stroke: "#fff", fill: SERIES.aqua }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      <div className="grid gap-6 md:grid-cols-2">
        <ChartCard title="Submitted per week" note="Weeks start on Monday."
          table={{ columns: ["Week of", "Submitted", "Failed"], rows: weekly.map((r) => [r.label, r.submitted, r.failed]) }}>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={weekly} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
                <CartesianGrid stroke={GRID} vertical={false} />
                <XAxis dataKey="label" {...axis} />
                <YAxis {...axis} allowDecimals={false} axisLine={false} />
                <Tooltip {...tooltipStyle} cursor={{ fill: "#f4f4f5" }} />
                <Bar dataKey="submitted" name="Submitted" fill={SERIES.blue} radius={[4, 4, 0, 0]} maxBarSize={28} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Match scores"
          note={d.dist.analyzed ? `${d.dist.analyzed} jobs analyzed, average ${d.dist.average}. Blue = at or above your threshold (${d.dist.threshold}).` : undefined}
          table={{ columns: ["Score", "Jobs"], rows: bins.map((b) => [b.label, b.count]) }}>
          {d.dist.analyzed === 0 ? <Empty text="No jobs analyzed yet." /> : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={bins} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
                  <CartesianGrid stroke={GRID} vertical={false} />
                  <XAxis dataKey="label" {...axis} />
                  <YAxis {...axis} allowDecimals={false} axisLine={false} />
                  <Tooltip {...tooltipStyle} cursor={{ fill: "#f4f4f5" }} />
                  <Bar dataKey="count" name="Jobs" radius={[4, 4, 0, 0]} maxBarSize={28}>
                    {bins.map((b) => <Cell key={b.from} fill={b.from >= (d.dist.threshold ?? 70) ? SERIES.blue : MUTED_MARK} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>
      </div>

      <div className="grid gap-6 md:grid-cols-2">
        <ChartCard title="Applications by company" table={{ columns: ["Company", "Applications", "Submitted"], rows: d.companies.map((c) => [c.company, c.applications, c.submitted]) }}>
          {d.companies.length === 0 ? <Empty text="No applications yet." /> : (
            <div style={{ height: Math.max(120, d.companies.length * 32 + 24) }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={d.companies} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }}>
                  <CartesianGrid stroke={GRID} horizontal={false} />
                  <XAxis type="number" {...axis} allowDecimals={false} axisLine={false} />
                  <YAxis type="category" dataKey="company" {...axis} width={110} axisLine={false} />
                  <Tooltip {...tooltipStyle} cursor={{ fill: "#f4f4f5" }} />
                  <Bar dataKey="applications" name="Applications" fill={SERIES.blue} radius={[0, 4, 4, 0]} maxBarSize={16} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>

        <ChartCard title="Applications by platform" table={{ columns: ["Platform", "Applications", "Submitted", "Failed"], rows: d.platforms.map((p) => [p.platform, p.applications, p.submitted, p.failed]) }}>
          {d.platforms.length === 0 ? <Empty text="No applications yet." /> : (
            <div style={{ height: Math.max(120, d.platforms.length * 40 + 24) }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={d.platforms} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 8 }}>
                  <CartesianGrid stroke={GRID} horizontal={false} />
                  <XAxis type="number" {...axis} allowDecimals={false} axisLine={false} />
                  <YAxis type="category" dataKey="platform" {...axis} width={90} axisLine={false} />
                  <Tooltip {...tooltipStyle} cursor={{ fill: "#f4f4f5" }} />
                  <Bar dataKey="applications" name="Applications" fill={SERIES.blue} radius={[0, 4, 4, 0]} maxBarSize={16} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </ChartCard>
      </div>

      <ChartCard title="Why applications failed or expired"
        table={{ columns: ["Reason", "Outcome", "Count"], rows: d.failures.map((f) => [f.reason, f.status, f.count]) }}>
        {d.failures.length === 0 ? <Empty text="No failures. Nothing to fix." /> : (
          <ul className="space-y-2 text-sm">
            {d.failures.map((f) => (
              <li key={f.status + f.reason} className="flex items-center gap-3">
                <span className="min-w-0 flex-1 truncate" title={f.reason}>{f.reason}</span>
                <span className="text-xs text-zinc-500">{f.status}</span>
                <span className="w-8 text-right tabular-nums">{f.count}</span>
              </li>
            ))}
          </ul>
        )}
      </ChartCard>

      <section className="rounded border bg-white p-5">
        <h2 className="mb-3 font-semibold">Responses</h2>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <Tile label="Submitted, no response yet" value={d.responses.submitted_awaiting_response} />
          <Tile label="Acknowledged" value={d.responses.acknowledged} />
          {([["Interview invitations", d.responses.interview_invitations], ["Rejections", d.responses.rejections], ["Offers", d.responses.offers]] as const).map(
            ([label, v]) => <Tile key={label} label={label} value={v ?? "Unknown"} hint={v === null ? "not tracked yet" : undefined} />)}
        </div>
        <p className="mt-3 text-xs text-zinc-500">{d.responses.note} Unknown never means zero.</p>
      </section>
    </section>
  );
}
