"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type AppEvent, type Application, type ApplicationsPage, type AppStatus } from "@/lib/api";

const TABS: { key: string; label: string }[] = [
  { key: "awaiting_user_action", label: "Needs you" },
  { key: "queued,in_progress", label: "In progress" },
  { key: "submitted,acknowledged", label: "Submitted" },
  { key: "failed,expired", label: "Failed / expired" },
];
const STYLE: Record<AppStatus, string> = {
  queued: "bg-zinc-100", in_progress: "bg-sky-100 text-sky-800", awaiting_user_action: "bg-amber-100 text-amber-800",
  submitted: "bg-green-100 text-green-800", acknowledged: "bg-green-200 text-green-900",
  failed: "bg-red-100 text-red-800", expired: "bg-zinc-200",
};
const label = (s: string) => s.replace(/_/g, " ");

function Detail({ app, onChange }: { app: Application; onChange: () => void }) {
  const [events, setEvents] = useState<AppEvent[]>([]);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api<AppEvent[]>(`/applications/${app.id}/events`).then(setEvents).catch(() => {}); }, [app.id, app.status]);

  async function act(path: string, body?: object) {
    setError(null);
    try {
      await api(path, { method: body && "status" in body ? "PUT" : "POST", body: body ? JSON.stringify(body) : undefined });
      setNote("");
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const open = ["queued", "in_progress", "awaiting_user_action"].includes(app.status);
  return (
    <div className="space-y-3 border-t bg-zinc-50 p-4 text-sm">
      {app.submission_evidence?.confirmation_text && (
        <p><b>Evidence:</b> “{app.submission_evidence.confirmation_text}” at {app.submission_evidence.confirmation_url}</p>
      )}
      <ol className="space-y-1">
        {events.map((e) => (
          <li key={e.id} className="text-zinc-700">
            <span className="text-zinc-400">{new Date(e.event_timestamp).toLocaleString()}</span>{" "}
            {e.from_status ? `${label(e.from_status)} → ` : ""}<b>{label(e.to_status ?? e.event_type)}</b>
            {typeof e.event_details.reason === "string" && ` · ${e.event_details.reason}`}
            <span className="text-zinc-400"> ({e.actor.startsWith("agent") ? "agent" : e.actor})</span>
          </li>
        ))}
      </ol>
      <div className="flex flex-wrap items-center gap-2">
        <input className="min-w-64 flex-1 rounded border px-2 py-1" placeholder="Note (required to mark manually)"
          value={note} onChange={(e) => setNote(e.target.value)} />
        {app.status !== "submitted" && app.status !== "acknowledged" && (
          <button className="rounded border px-2 py-1" disabled={!note} onClick={() => act(`/applications/${app.id}/status`, { status: "submitted", note })}>I submitted it</button>
        )}
        {app.status === "submitted" && (
          <button className="rounded border px-2 py-1" disabled={!note} onClick={() => act(`/applications/${app.id}/status`, { status: "acknowledged", note })}>Company acknowledged</button>
        )}
        {open && <button className="rounded border px-2 py-1 text-red-700" onClick={() => act(`/applications/${app.id}/cancel`)}>Cancel</button>}
        {["failed", "expired"].includes(app.status) && <button className="rounded border px-2 py-1" onClick={() => act(`/applications/${app.id}/retry`)}>Retry</button>}
      </div>
      {error && <p className="text-red-600">{error}</p>}
    </div>
  );
}

export default function ApplicationsPage() {
  const [tab, setTab] = useState(TABS[0].key);
  const [page, setPage] = useState<ApplicationsPage | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => api<ApplicationsPage>(`/applications?status=${tab}`).then(setPage).catch((e) => setError(e.message)), [tab]);
  useEffect(() => { load(); }, [load]);

  const count = (key: string) => key.split(",").reduce((n, k) => n + (page?.counts[k as AppStatus] ?? 0), 0);
  return (
    <section className="space-y-5">
      <div className="flex items-baseline gap-3">
        <h1 className="text-2xl font-semibold">Applications</h1>
        {page && <span className="ml-auto text-sm text-zinc-600">Submitted today: {page.submitted_today} / {page.daily_limit}</span>}
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <div className="flex gap-2 border-b">
        {TABS.map((t) => (
          <button key={t.key} onClick={() => setTab(t.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t.key ? "border-zinc-900 font-medium" : "border-transparent text-zinc-500"}`}>
            {t.label} ({count(t.key)})
          </button>
        ))}
      </div>
      <ul className="divide-y rounded border bg-white">
        {page?.items.length === 0 && <li className="p-4 text-sm text-zinc-500">Nothing here.</li>}
        {page?.items.map((a) => (
          <li key={a.id}>
            <button className="w-full p-4 text-left hover:bg-zinc-50" onClick={() => setOpen(open === a.id ? null : a.id)}>
              <div className="flex items-baseline gap-2">
                <span className="font-medium">{a.job_title}</span>
                <span className="text-sm text-zinc-600">· {a.company_name}</span>
                <span className={`ml-auto rounded px-2 py-0.5 text-xs ${STYLE[a.status]}`}>{label(a.status)}</span>
              </div>
              {(a.status_reason || a.failure_reason) && <div className="mt-1 text-sm text-zinc-600">{a.status_reason ?? a.failure_reason}</div>}
              <div className="text-xs text-zinc-400">Updated {new Date(a.updated_at).toLocaleString()}</div>
            </button>
            {open === a.id && <Detail app={a} onChange={load} />}
          </li>
        ))}
      </ul>
    </section>
  );
}
