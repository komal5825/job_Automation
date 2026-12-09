"use client";

import { useEffect, useState } from "react";
import { api, ApiError, type Match } from "@/lib/api";

const LABELS: Record<string, string> = {
  required_skills: "Required skills", experience: "Relevant experience", technical_skills: "Technical skills",
  responsibilities: "Job responsibilities", education: "Education",
};
const GATE_STYLE = { pass: "text-green-700", fail: "text-red-700", unknown: "text-amber-700" };
const GATE_ICON = { pass: "✓", fail: "✗", unknown: "?" };

export default function MatchPanel({ jobId, duplicate, onChange }: { jobId: string; duplicate: boolean; onChange: () => void }) {
  const [m, setM] = useState<Match | null>(null);
  const [state, setState] = useState<"loading" | "none" | "ready">("loading");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Match>(`/jobs/${jobId}/match`)
      .then((x) => { setM(x); setState("ready"); })
      .catch((e) => { setState("none"); if (!(e instanceof ApiError && e.status === 404)) setError(e.message); });
  }, [jobId]);

  async function call(path: string, body?: object) {
    setError(null);
    try {
      setM(await api<Match>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }));
      setState("ready");
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  if (state === "loading") return <p className="text-sm text-zinc-500">Loading match…</p>;
  if (duplicate) return <p className="text-sm text-zinc-500">Duplicate listing: see the original job.</p>;

  if (!m) {
    return (
      <div className="space-y-2">
        <button className="rounded bg-zinc-900 px-3 py-1.5 text-sm text-white" onClick={() => call(`/jobs/${jobId}/analyze`)}>Analyze fit</button>
        {error && <p className="text-sm text-red-600">{error}</p>}
      </div>
    );
  }

  const result = m.user_decision ?? m.eligibility_result;
  return (
    <div className="space-y-4 rounded border p-4">
      <div className="flex items-baseline gap-3">
        <span className="text-3xl font-semibold">{m.match_score}</span>
        <span className="text-sm text-zinc-600">/ 100 job-fit · threshold {m.threshold}</span>
        <span className={`ml-auto rounded px-2 py-0.5 text-sm ${result === "eligible" ? "bg-green-100 text-green-800" : result === "needs_review" ? "bg-amber-100 text-amber-800" : "bg-zinc-200"}`}>
          {result.replace("_", " ")}{m.user_decision && " (your decision)"}
        </span>
      </div>
      <p className="text-xs text-zinc-500">{m.disclaimer}</p>

      <ul className="space-y-2 text-sm">
        {Object.entries(m.score_breakdown).map(([k, b]) => (
          <li key={k}>
            <div className="flex justify-between"><span>{LABELS[k] ?? k} <span className="text-zinc-400">({b.weight}%)</span></span><span>{b.points} pts</span></div>
            <div className="h-1.5 rounded bg-zinc-200"><div className="h-1.5 rounded bg-zinc-800" style={{ width: `${b.score}%` }} /></div>
            <div className="text-xs text-zinc-500">{b.detail}</div>
          </li>
        ))}
      </ul>

      {m.gates.length > 0 && (
        <div className="text-sm"><b>Hard requirements</b>
          <ul>{m.gates.map((g, i) => <li key={i} className={GATE_STYLE[g.result]}>{GATE_ICON[g.result]} {g.detail}</li>)}</ul>
        </div>
      )}
      {m.matching_skills.length > 0 && <p className="text-sm"><b>You have:</b> {m.matching_skills.join(", ")}</p>}
      {m.missing_requirements.length > 0 && <p className="text-sm"><b>Missing:</b> {m.missing_requirements.join(", ")}</p>}
      <ul className="list-disc pl-5 text-sm text-zinc-700">{m.explanation.map((r) => <li key={r}>{r}</li>)}</ul>

      <div className="flex flex-wrap gap-2 text-sm">
        {result !== "eligible" && <button className="rounded border px-2 py-1" onClick={() => call(`/jobs/${jobId}/review`, { decision: "eligible" })}>Mark eligible</button>}
        {result !== "skipped" && <button className="rounded border px-2 py-1" onClick={() => call(`/jobs/${jobId}/review`, { decision: "skipped" })}>Skip</button>}
        <button className={`rounded border px-2 py-1 ${m.user_feedback === "good_match" ? "bg-green-100" : ""}`} onClick={() => call(`/jobs/${jobId}/review`, { feedback: "good_match" })}>👍 Good match</button>
        <button className={`rounded border px-2 py-1 ${m.user_feedback === "bad_match" ? "bg-red-100" : ""}`} onClick={() => call(`/jobs/${jobId}/review`, { feedback: "bad_match" })}>👎 Bad match</button>
        <button className="ml-auto underline" onClick={() => call(`/jobs/${jobId}/analyze`)}>Re-analyze</button>
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      <p className="text-xs text-zinc-400">{m.model_version} · profile v{m.profile_version}</p>
    </div>
  );
}
