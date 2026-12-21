"use client";

import { useEffect, useState } from "react";
import { api, download, type AgentInfo, type Preferences, type Source } from "@/lib/api";

const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
const input = "w-full rounded border px-2 py-1.5 text-sm";
const MODES = ["remote", "hybrid", "onsite"] as const;
const BOARDS = ["Naukri.com", "LinkedIn", "Indeed", "foundit", "Glassdoor"];

function Sources() {
  const [sources, setSources] = useState<Source[]>([]);
  const [form, setForm] = useState({ provider: "greenhouse", board_token: "", company_name: "", region: "us", country: "India" });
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
      setMsg(s.provider === "apify"
        ? `Added ${s.company_name}. It searches your preferred job titles on the next search, at most once a day.`
        : s.provider === "website" && !s.open_jobs
        ? `Added ${s.company_name}, but no readable jobs were found on that page. It will be checked again on each search.`
        : `Added ${s.company_name}: ${s.open_jobs} open jobs.`);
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
      <h2 className="font-semibold">Job sources</h2>
      <p className="text-sm text-zinc-600">
        Paste any company&apos;s careers page link, or type a Greenhouse or Lever board name. With a link, the
        dropdown is ignored. Other websites show jobs only if they publish job details for search engines.
      </p>
      {form.provider === "apify" && (
        <p className="text-sm text-amber-700">
          Searches your preferred job titles (first 3) through Apify. This is paid, about $0.11 per board per day.
          These boards don&apos;t permit automated collection, and you apply to their jobs yourself.
        </p>
      )}
      <form onSubmit={add} className="flex flex-wrap gap-2">
        <select className="rounded border px-2 py-1.5 text-sm" value={form.provider}
          onChange={(e) => setForm({ ...form, provider: e.target.value, board_token: e.target.value === "apify" ? BOARDS[0] : "" })}>
          <option value="greenhouse">Greenhouse</option>
          <option value="lever">Lever</option>
          <option value="apify">Job board search (paid)</option>
        </select>
        {form.provider === "apify" ? (
          <>
            <select className="rounded border px-2 py-1.5 text-sm" value={form.board_token} onChange={(e) => setForm({ ...form, board_token: e.target.value })}>
              {BOARDS.map((b) => <option key={b}>{b}</option>)}
            </select>
            <input className="flex-1 rounded border px-2 py-1.5 text-sm" placeholder="Country, e.g. India" required
              value={form.country} onChange={(e) => setForm({ ...form, country: e.target.value })} />
          </>
        ) : (
          <input className="flex-1 rounded border px-2 py-1.5 text-sm" placeholder="Careers link (https://…) or board name" required
            value={form.board_token} onChange={(e) => setForm({ ...form, board_token: e.target.value })} />
        )}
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
            <span className="text-zinc-500">{s.provider === "website" ? s.board_token : s.provider === "apify" ? "job board search" : `${s.provider}/${s.board_token}`} · {s.open_jobs ?? 0} open</span>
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

function Automation() {
  const [p, setP] = useState<Preferences | null>(null);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const [name, setName] = useState("My laptop");
  const [token, setToken] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const loadAgents = () => api<AgentInfo[]>("/agents").then(setAgents).catch(() => {});
  useEffect(() => { api<Preferences>("/preferences").then(setP).catch((e) => setMsg(e.message)); loadAgents(); }, []);
  if (!p) return null;

  async function save(next: Preferences) {
    try { setP(await api<Preferences>("/preferences", { method: "PUT", body: JSON.stringify(next) })); setMsg("Saved."); }
    catch (e) { setMsg((e as Error).message); }
  }
  async function pair(e: React.FormEvent) {
    e.preventDefault();
    const r = await api<{ token: string }>("/agent/register", { method: "POST", body: JSON.stringify({ agent_name: name }) });
    setToken(r.token);
    loadAgents();
  }
  const server = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

  return (
    <div className="space-y-4 rounded border bg-white p-6 text-sm">
      <div className="flex items-center gap-3">
        <h2 className="font-semibold">Application automation</h2>
        <button onClick={() => save({ ...p, automation_enabled: !p.automation_enabled })}
          className={`ml-auto rounded px-3 py-1.5 text-white ${p.automation_enabled ? "bg-red-700" : "bg-green-700"}`}>
          {p.automation_enabled ? "Pause automation" : "Turn on automation"}
        </button>
      </div>
      <p className="text-zinc-600">Status: <b>{p.automation_enabled ? "on" : "paused"}</b>. The desktop agent only works while this is on.</p>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={p.auto_queue} onChange={(e) => save({ ...p, auto_queue: e.target.checked })} />
        Queue eligible jobs automatically once their tailored resume is ready
      </label>
      <label className="flex items-center gap-2">Submitting:
        <select className="rounded border px-2 py-1" value={p.submit_mode} onChange={(e) => save({ ...p, submit_mode: e.target.value as Preferences["submit_mode"] })}>
          <option value="review">I review and click Submit (recommended)</option>
          <option value="auto">Agent submits when everything is filled from my profile</option>
        </select>
      </label>
      <label className="flex items-center gap-2">Daily limit (successful submissions):
        <input type="number" min={1} max={30} className="w-20 rounded border px-2 py-1" value={p.daily_limit}
          onChange={(e) => setP({ ...p, daily_limit: Number(e.target.value) })} onBlur={() => save(p)} />
      </label>
      {msg && <p className="text-zinc-600">{msg}</p>}

      <h3 className="pt-2 font-semibold">Desktop agent</h3>
      <ul className="divide-y">
        {agents.map((a) => (
          <li key={a.id} className="flex items-center gap-3 py-2">
            <span className="font-medium">{a.agent_name}</span>
            <span className="text-zinc-500">{a.agent_version ? `v${a.agent_version}` : "never connected"}
              {a.last_seen_at && ` · last seen ${new Date(a.last_seen_at).toLocaleString()}`}</span>
            <button className="ml-auto text-red-600" onClick={async () => { await api(`/agents/${a.id}`, { method: "DELETE" }); loadAgents(); }}>Revoke</button>
          </li>
        ))}
      </ul>
      <form onSubmit={pair} className="flex gap-2">
        <input className="flex-1 rounded border px-2 py-1.5" value={name} onChange={(e) => setName(e.target.value)} />
        <button className="rounded border px-3 py-1.5">Pair an agent</button>
      </form>
      {token && (
        <div className="space-y-1 rounded bg-zinc-900 p-3 font-mono text-xs text-zinc-100">
          <p className="font-sans text-amber-300">Copy this now; it won&apos;t be shown again.</p>
          <p className="break-all">cd agent &amp;&amp; pip install -r requirements.txt</p>
          <p className="break-all">python -m ats_agent login --server {server} --token {token}</p>
          <p>python -m ats_agent browser   # sign in to job sites</p>
          <p>python -m ats_agent run</p>
        </div>
      )}
    </div>
  );
}

function YourData() {
  const [email, setEmail] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  async function remove() {
    setMsg(null);
    try {
      await api("/account/delete", { method: "POST", body: JSON.stringify({ confirm_email: email }) });
      setMsg("All your data here was deleted. Your sign-in account still exists.");
      setEmail("");
    } catch (e) { setMsg((e as Error).message); }
  }
  return (
    <div className="space-y-3 rounded border bg-white p-4">
      <h2 className="font-semibold">Your data</h2>
      <p className="text-sm text-zinc-600">
        Export everything we hold (profile, jobs, applications, outcomes, resume files) as a zip.
        Agent tokens are never included.
      </p>
      <button className="rounded border px-3 py-1.5 text-sm" onClick={() => download("/account/export", "ats-export.zip").catch((e) => setMsg(e.message))}>
        Download my data
      </button>
      <div className="space-y-2 border-t pt-3">
        <p className="text-sm text-red-700">
          Delete everything: profile, resumes, jobs, applications, outcomes and files. This cannot be undone.
          Your sign-in account (Supabase) stays; remove it separately if you want.
        </p>
        <div className="flex gap-2">
          <input className={input} placeholder="Type your account email to confirm" value={email} onChange={(e) => setEmail(e.target.value)} />
          <button className="rounded border border-red-300 px-3 py-1.5 text-sm text-red-700" disabled={!email} onClick={remove}>Delete my data</button>
        </div>
      </div>
      {msg && <p className="text-sm">{msg}</p>}
    </div>
  );
}

export default function SettingsPage() {
  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <Sources />
      <PreferencesForm />
      <Automation />
      <YourData />
    </section>
  );
}
