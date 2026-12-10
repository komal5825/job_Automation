"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import MatchPanel from "@/components/MatchPanel";
import TailoredPanel from "@/components/TailoredPanel";
import { api, type JobDetail, type JobPage, type JobStatus, type Run } from "@/lib/api";

const TABS: { key: string; label: string }[] = [
  { key: "eligible,resume_generated", label: "Eligible" },
  { key: "needs_review", label: "Needs review" },
  { key: "skipped", label: "Skipped" },
  { key: "discovered", label: "Not analyzed" },
  { key: "filtered", label: "Filtered out" },
  { key: "duplicate", label: "Duplicates" },
];

export default function JobsPage() {
  const [tab, setTab] = useState("eligible,resume_generated");
  const [q, setQ] = useState("");
  const [page, setPage] = useState<JobPage | null>(null);
  const [lastRun, setLastRun] = useState<Run | null>(null);
  const [open, setOpen] = useState<JobDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const params = new URLSearchParams({ status: tab, limit: "100" });
    if (q) params.set("q", q);
    return api<JobPage>(`/jobs?${params}`).then(setPage).catch((e) => setError(e.message));
  }, [tab, q]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { api<Run[]>("/discovery/runs?limit=1").then((r) => setLastRun(r[0] ?? null)).catch(() => {}); }, []);

  async function discover() {
    setBusy(true);
    setError(null);
    try {
      setLastRun(await api<Run>("/jobs/discover", { method: "POST" }));
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function analyzeAll() {
    setBusy(true);
    setError(null);
    try {
      await api("/jobs/analyze-pending", { method: "POST" });
      await load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-5">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold">Jobs</h1>
        <button onClick={discover} disabled={busy} className="ml-auto rounded bg-zinc-900 px-4 py-2 text-sm text-white disabled:opacity-50">
          {busy ? "Searching…" : "Find jobs now"}
        </button>
      </div>

      {lastRun && (
        <p className="text-sm text-zinc-600">
          Last search {new Date(lastRun.started_at).toLocaleString()} ({lastRun.trigger}):{" "}
          {lastRun.stats.fetched ?? 0} jobs checked, {lastRun.stats.new_matches ?? 0} new matches,{" "}
          {lastRun.stats.filtered ?? 0} filtered, {lastRun.stats.duplicates ?? 0} duplicates
          {lastRun.stats.eligible !== undefined && `, ${lastRun.stats.eligible} eligible`}.
          {lastRun.stats.awaiting_profile_approval ? <> <Link className="underline" href="/profile">Approve your profile</Link> to match jobs.</> : null}
          {lastRun.errors.length > 0 && (
            <span className="text-red-600"> Problems: {lastRun.errors.map((e) => `${e.source} (${e.error})`).join(", ")}</span>
          )}
        </p>
      )}
      {lastRun?.stats.sources === 0 && (
        <p className="rounded bg-amber-50 p-3 text-sm">No companies followed yet. <Link className="underline" href="/settings">Add some in Settings</Link>.</p>
      )}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {(page?.counts.discovered ?? 0) > 0 && (
        <p className="text-sm">{page?.counts.discovered} jobs not analyzed yet.{" "}
          <button className="underline" disabled={busy} onClick={analyzeAll}>Analyze them now</button></p>
      )}

      <div className="flex flex-wrap items-center gap-2 border-b">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t.key ? "border-zinc-900 font-medium" : "border-transparent text-zinc-500"}`}>
            {t.label} ({t.key.split(",").reduce((n, k) => n + (page?.counts[k as JobStatus] ?? 0), 0)})
          </button>
        ))}
        <input className="ml-auto rounded border px-2 py-1 text-sm" placeholder="Search title, company, location"
          value={q} onChange={(e) => setQ(e.target.value)} />
      </div>

      <ul className="divide-y rounded border bg-white">
        {page?.items.length === 0 && <li className="p-4 text-sm text-zinc-500">Nothing here yet.</li>}
        {page?.items.map((j) => (
          <li key={j.id} className="cursor-pointer p-4 hover:bg-zinc-50" onClick={() => api<JobDetail>(`/jobs/${j.id}`).then(setOpen)}>
            <div className="flex items-baseline gap-2">
              {j.match_score !== null && (
                <span className={`rounded px-1.5 text-sm font-semibold ${j.match_score >= 70 ? "bg-green-100 text-green-800" : "bg-zinc-100"}`}>{j.match_score}</span>
              )}
              <span className="font-medium">{j.job_title}</span>
              {j.status === "resume_generated" && <span className="rounded bg-sky-100 px-1.5 text-xs text-sky-800">resume ready</span>}
              <span className="text-sm text-zinc-600">· {j.company_name}</span>
              <span className="ml-auto text-xs text-zinc-500">{j.source}</span>
            </div>
            <div className="text-sm text-zinc-600">
              {[j.location, j.work_mode, j.employment_type, j.posted_at && `posted ${new Date(j.posted_at).toLocaleDateString()}`]
                .filter(Boolean).join(" · ")}
            </div>
            {j.filter_reasons.length > 0 && <div className="mt-1 text-xs text-amber-700">{j.filter_reasons.join("; ")}</div>}
          </li>
        ))}
      </ul>

      {open && (
        <div className="fixed inset-0 z-10 flex justify-end bg-black/30" onClick={() => setOpen(null)}>
          <aside className="h-full w-full max-w-2xl overflow-y-auto bg-white p-6" onClick={(e) => e.stopPropagation()}>
            <button className="float-right text-sm underline" onClick={() => setOpen(null)}>Close</button>
            <h2 className="text-xl font-semibold">{open.job_title}</h2>
            <p className="text-sm text-zinc-600">{open.company_name} · {open.location}</p>
            <a href={open.job_url} target="_blank" rel="noreferrer" className="mt-2 inline-block text-sm underline">View original posting</a>
            <div className="mt-4"><MatchPanel key={open.id} jobId={open.id} duplicate={open.status === "duplicate"} onChange={load} /></div>
            <div className="mt-4"><TailoredPanel key={`t-${open.id}`} jobId={open.id}
              canTailor={["eligible", "needs_review", "resume_generated"].includes(open.status)} onChange={load} /></div>
            <pre className="mt-4 whitespace-pre-wrap font-sans text-sm">{open.job_description}</pre>
          </aside>
        </div>
      )}
    </section>
  );
}
