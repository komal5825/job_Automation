"use client";

import { useEffect, useState } from "react";
import { api, type Preferences, type Source } from "@/lib/api";

const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
const input = "w-full rounded border px-2 py-1.5 text-sm";
const MODES = ["remote", "hybrid", "onsite"] as const;

function Sources() {
  const [sources, setSources] = useState<Source[]>([]);
  const [form, setForm] = useState({ provider: "greenhouse", board_token: "", company_name: "", region: "us" });
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => api<Source[]>("/sources").then(setSources).catch((e) => setMsg(e.message));
  useEffect(() => { load(); }, []);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const s = await api<Source>("/sources", { method: "POST", body: JSON.stringify({ ...form, company_name: form.company_name || null }) });
      setMsg(`Added ${s.company_name}: ${s.open_jobs} open jobs.`);
      setForm({ ...form, board_token: "", company_name: "" });
      await load();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4 rounded border bg-white p-6">
      <h2 className="font-semibold">Companies you follow</h2>
      <p className="text-sm text-zinc-600">
        Use the board name from the company&apos;s careers URL: <code>boards.greenhouse.io/<b>name</b></code> or{" "}
        <code>jobs.lever.co/<b>name</b></code>.
      </p>
      <form onSubmit={add} className="flex flex-wrap gap-2">
        <select className="rounded border px-2 py-1.5 text-sm" value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>
          <option value="greenhouse">Greenhouse</option>
          <option value="lever">Lever</option>
        </select>
        <input className="flex-1 rounded border px-2 py-1.5 text-sm" placeholder="Board name, e.g. razorpay" required
          value={form.board_token} onChange={(e) => setForm({ ...form, board_token: e.target.value })} />
        <input className="flex-1 rounded border px-2 py-1.5 text-sm" placeholder="Company name (optional)"
          value={form.company_name} onChange={(e) => setForm({ ...form, company_name: e.target.value })} />
        {form.provider === "lever" && (
          <select className="rounded border px-2 py-1.5 text-sm" value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })}>
            <option value="us">Global</option>
            <option value="eu">EU</option>
          </select>
        )}
        <button disabled={busy} className="rounded bg-zinc-900 px-3 py-1.5 text-sm text-white disabled:opacity-50">{busy ? "Checking…" : "Add"}</button>
      </form>
      {msg && <p className="text-sm text-zinc-700">{msg}</p>}
      <ul className="divide-y text-sm">
        {sources.map((s) => (
          <li key={s.id} className="flex items-center gap-3 py-2">
            <span className="font-medium">{s.company_name}</span>
            <span className="text-zinc-500">{s.provider}/{s.board_token} · {s.open_jobs ?? 0} open</span>
            {s.last_error && <span className="text-red-600">{s.last_error}</span>}
            <label className="ml-auto flex items-center gap-1">
              <input type="checkbox" checked={s.enabled}
                onChange={async (e) => { await api(`/sources/${s.id}`, { method: "PATCH", body: JSON.stringify({ enabled: e.target.checked }) }); load(); }} />
              Active
            </label>
            <button className="text-red-600" onClick={async () => { await api(`/sources/${s.id}`, { method: "DELETE" }); load(); }}>Remove</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PreferencesForm() {
  const [p, setP] = useState<Preferences | null>(null);
  const [text, setText] = useState({ titles: "", locations: "", excluded: "", types: "", times: "" });
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api<Preferences>("/preferences").then((x) => {
      setP(x);
      setText({ titles: x.preferred_titles.join(", "), locations: x.locations.join(", "),
        excluded: x.excluded_companies.join(", "), types: x.employment_types.join(", "), times: x.discovery_times.join(", ") });
    }).catch((e) => setMsg(e.message));
  }, []);

  if (!p) return <p className="text-sm text-zinc-500">{msg ?? "Loading…"}</p>;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      const saved = await api<Preferences>("/preferences", { method: "PUT", body: JSON.stringify({
        ...p, preferred_titles: list(text.titles), locations: list(text.locations),
        excluded_companies: list(text.excluded), employment_types: list(text.types), discovery_times: list(text.times),
      }) });
      setP(saved);
      setMsg("Saved. New filters apply to jobs found from now on.");
    } catch (err) {
      setMsg((err as Error).message);
    }
  }

  const field = (k: keyof typeof text, label: string, ph: string) => (
    <label className="block space-y-1"><span className="text-sm font-medium">{label}</span>
      <input className={input} placeholder={ph} value={text[k]} onChange={(e) => setText({ ...text, [k]: e.target.value })} /></label>
  );

  return (
    <form onSubmit={save} className="space-y-4 rounded border bg-white p-6">
      <h2 className="font-semibold">Job preferences</h2>
      <p className="text-sm text-zinc-600">Leave a field empty to not filter on it. Jobs missing a detail are never filtered out for it.</p>
      {field("titles", "Job titles (a job matches if its title contains all words of any entry)", "Backend Engineer, Data Analyst, Intern")}
      {field("locations", "Locations (remote jobs always pass if you allow remote)", "Bengaluru, Pune, India")}
      <div className="space-y-1"><span className="text-sm font-medium">Work modes</span>
        <div className="flex gap-4 text-sm">
          {MODES.map((m) => (
            <label key={m} className="flex items-center gap-1">
              <input type="checkbox" checked={p.work_modes.includes(m)}
                onChange={(e) => setP({ ...p, work_modes: e.target.checked ? [...p.work_modes, m] : p.work_modes.filter((x) => x !== m) })} />
              {m}
            </label>
          ))}
        </div>
      </div>
      {field("types", "Employment types", "Full-time, Internship")}
      {field("excluded", "Excluded companies", "")}
      <label className="block space-y-1"><span className="text-sm font-medium">Only jobs posted in the last N days</span>
        <input type="number" min={1} max={365} className={input} value={p.max_age_days}
          onChange={(e) => setP({ ...p, max_age_days: Number(e.target.value) })} /></label>
      <label className="block space-y-1"><span className="text-sm font-medium">Match threshold (jobs scoring at least this are eligible)</span>
        <input type="number" min={0} max={100} className={input} value={p.match_threshold}
          onChange={(e) => setP({ ...p, match_threshold: Number(e.target.value) })} /></label>
      <div className="grid gap-4 sm:grid-cols-2">
        {field("times", "Automatic search times (24h)", "09:00, 13:00, 18:00")}
        <label className="block space-y-1"><span className="text-sm font-medium">Time zone</span>
          <input className={input} value={p.timezone} onChange={(e) => setP({ ...p, timezone: e.target.value })} /></label>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={p.discovery_enabled} onChange={(e) => setP({ ...p, discovery_enabled: e.target.checked })} />
        Search automatically at these times
      </label>
      <button className="rounded bg-zinc-900 px-4 py-2 text-white">Save preferences</button>
      {msg && <p className="text-sm text-zinc-700">{msg}</p>}
    </form>
  );
}

export default function SettingsPage() {
  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <Sources />
      <PreferencesForm />
    </section>
  );
}
