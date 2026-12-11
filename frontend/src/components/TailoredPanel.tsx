"use client";

import { useEffect, useState } from "react";
import { api, download, type Tailored, type TailoredSummary } from "@/lib/api";

const fmt = (v: unknown) => (Array.isArray(v) ? v.join(" / ") : String(v ?? ""));

function Preview({ t }: { t: Tailored }) {
  const c = t.generated_content;
  const dates = (x: { start_date?: string | null; end_date?: string | null }) =>
    [x.start_date, x.end_date].filter(Boolean).join(" – ");
  return (
    <div className="space-y-3 rounded border bg-white p-5 text-sm shadow-sm">
      <div>
        <div className="text-lg font-semibold">{c.header.name}</div>
        <div className="text-xs text-zinc-600">
          {[c.header.email, c.header.phone, c.header.location, ...c.header.links.map((l) => l.url)].filter(Boolean).join(" | ")}
        </div>
      </div>
      {c.summary && <section><h4 className="font-semibold">Summary</h4><p>{c.summary}</p></section>}
      {c.skills.length > 0 && <section><h4 className="font-semibold">Skills</h4><p>{c.skills.join(", ")}</p></section>}
      {c.experience.length > 0 && (
        <section><h4 className="font-semibold">Experience</h4>
          {c.experience.map((e) => (
            <div key={e.source} className="mt-1">
              <div><b>{e.title}, {e.company}</b> <span className="text-zinc-500">{dates(e)}</span></div>
              <ul className="list-disc pl-5">{e.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
            </div>
          ))}
        </section>
      )}
      {c.projects.length > 0 && (
        <section><h4 className="font-semibold">Projects</h4>
          {c.projects.map((p) => (
            <div key={p.source} className="mt-1"><b>{p.name}</b>
              <ul className="list-disc pl-5">{p.bullets.map((b) => <li key={b}>{b}</li>)}</ul>
            </div>
          ))}
        </section>
      )}
      {c.education.length > 0 && (
        <section><h4 className="font-semibold">Education</h4>
          {c.education.map((e, i) => <p key={i}>{[e.degree, e.institution].filter(Boolean).join(", ")} {dates(e) && <span className="text-zinc-500">({dates(e)})</span>}</p>)}
        </section>
      )}
      {c.certifications.length > 0 && (
        <section><h4 className="font-semibold">Certifications</h4>
          <ul className="list-disc pl-5">{c.certifications.map((x, i) => <li key={i}>{x.name}</li>)}</ul>
        </section>
      )}
    </div>
  );
}

export default function TailoredPanel({ jobId, canTailor, onChange }: { jobId: string; canTailor: boolean; onChange: () => void }) {
  const [versions, setVersions] = useState<TailoredSummary[]>([]);
  const [t, setT] = useState<Tailored | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState({ section: "skills", note: "" });
  const [queued, setQueued] = useState<string | null>(null);

  async function queueApp() {
    setError(null);
    try {
      await api("/applications/queue", { method: "POST", body: JSON.stringify({ job_id: jobId }) });
      setQueued("Queued. The desktop agent will pick it up; track it on the Applications page.");
      onChange();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  useEffect(() => {
    api<TailoredSummary[]>(`/tailored-resumes?job_id=${jobId}`).then((v) => {
      setVersions(v);
      if (v[0]) api<Tailored>(`/tailored-resumes/${v[0].id}`).then(setT);
    }).catch((e) => setError(e.message));
  }, [jobId]);

  async function generate() {
    setBusy(true);
    setError(null);
    try {
      const n = await api<Tailored>(`/jobs/${jobId}/tailor-resume`, { method: "POST" });
      setT(n);
      setVersions(await api<TailoredSummary[]>(`/tailored-resumes?job_id=${jobId}`));
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function sendReport(e: React.FormEvent) {
    e.preventDefault();
    if (!t) return;
    setT(await api<Tailored>(`/tailored-resumes/${t.id}/report`, { method: "POST", body: JSON.stringify(report) }));
    setReport({ ...report, note: "" });
  }

  if (!t && !canTailor) return null;
  const name = `${t?.generated_content.header.name ?? "Resume"}_${t?.generated_content.target.company ?? ""}`.replace(/\W+/g, "_");

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <h3 className="font-semibold">Tailored resume</h3>
        {versions.length > 1 && (
          <select className="rounded border px-1 text-xs" value={t?.id}
            onChange={(e) => api<Tailored>(`/tailored-resumes/${e.target.value}`).then(setT)}>
            {versions.map((v, i) => <option key={v.id} value={v.id}>v{versions.length - i} · {new Date(v.created_at).toLocaleString()}</option>)}
          </select>
        )}
        {canTailor && (
          <button className="ml-auto rounded border px-2 py-1 text-sm" disabled={busy} onClick={generate}>
            {busy ? "Generating…" : t ? "Regenerate" : "Generate tailored resume"}
          </button>
        )}
      </div>
      {error && <p className="text-sm text-red-600">{error}</p>}
      {queued && <p className="text-sm text-green-700">{queued}</p>}
      {t && (
        <>
          <div className="flex gap-3 text-sm">
            <button className="rounded bg-zinc-900 px-2 py-1 text-white" onClick={queueApp}>Queue application</button>
            <button className="underline" onClick={() => download(`/tailored-resumes/${t.id}/download?format=pdf`, `${name}.pdf`)}>Download PDF</button>
            <button className="underline" onClick={() => download(`/tailored-resumes/${t.id}/download?format=docx`, `${name}.docx`)}>Download DOCX</button>
          </div>
          {t.warnings.length > 0 && <ul className="list-disc rounded bg-amber-50 p-2 pl-6 text-xs text-amber-900">{t.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
          <details className="text-sm" open>
            <summary className="cursor-pointer">What changed from your profile ({t.changes.length})</summary>
            <ul className="mt-1 list-disc pl-5 text-zinc-700">
              {t.changes.map((c, i) => (
                <li key={i}>{c.why} <span className="text-zinc-400">({c.source})</span>
                  {c.from !== undefined && <span className="block text-xs">“{fmt(c.from)}” → “{fmt(c.to)}”</span>}
                </li>
              ))}
              {t.changes.length === 0 && <li>Nothing: same as your profile.</li>}
            </ul>
          </details>
          <Preview t={t} />
          <form onSubmit={sendReport} className="flex flex-wrap gap-2 text-sm">
            <select className="rounded border px-1" value={report.section} onChange={(e) => setReport({ ...report, section: e.target.value })}>
              {["summary", "skills", "experience", "projects", "education", "certifications"].map((s) => <option key={s}>{s}</option>)}
            </select>
            <input className="flex-1 rounded border px-2 py-1" placeholder="Something wrong? Describe it" required
              value={report.note} onChange={(e) => setReport({ ...report, note: e.target.value })} />
            <button className="rounded border px-2 py-1">Report inaccuracy</button>
          </form>
          {t.reports.length > 0 && <p className="text-xs text-zinc-500">{t.reports.length} issue(s) reported on this version.</p>}
          <p className="text-xs text-zinc-400">{t.generation_version} · profile v{t.profile_version} · your master resume is unchanged</p>
        </>
      )}
    </div>
  );
}
