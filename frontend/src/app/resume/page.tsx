"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import ReviewForm from "@/components/ReviewForm";
import { api, download, type Draft, type Extraction, type Resume } from "@/lib/api";

export default function ResumePage() {
  const router = useRouter();
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [extraction, setExtraction] = useState<Extraction | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => api<Resume[]>("/resumes").then(setResumes).catch((e) => setError(e.message)), []);
  useEffect(() => { refresh(); }, [refresh]);

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label);
    setError(null);
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  }

  const upload = (file: File) => run("upload", async () => {
    const form = new FormData();
    form.append("file", file);
    const r = await api<Resume>("/resumes/upload", { method: "POST", body: form });
    await refresh();
    setExtraction(await api<Extraction>(`/resumes/${r.id}/parse`, { method: "POST" }));
  });

  const parse = (id: string) => run(id, async () => {
    setExtraction(await api<Extraction>(`/resumes/${id}/parse`, { method: "POST" }));
  });

  const remove = (id: string) => run(id, async () => {
    await api(`/resumes/${id}`, { method: "DELETE" });
    if (extraction?.resume_id === id) setExtraction(null);
    await refresh();
  });

  const save = (draft: Draft, edited: (keyof Draft)[]) => run("save", async () => {
    await api("/profile/review", {
      method: "PUT",
      body: JSON.stringify({ resume_id: extraction!.resume_id, draft, edited_fields: edited }),
    });
    router.push("/profile");
  });

  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold">Master resume</h1>
      <p className="text-sm text-zinc-600">
        Upload a PDF or DOCX (max 5 MB). We extract your details for you to review. Your original file is never changed.
      </p>

      <label className="inline-block cursor-pointer rounded bg-zinc-900 px-4 py-2 text-white">
        {busy === "upload" ? "Uploading…" : "Upload resume"}
        <input type="file" accept=".pdf,.docx" className="hidden" disabled={!!busy}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); e.target.value = ""; }} />
      </label>
      {error && <p className="text-sm text-red-600">{error}</p>}

      {resumes.length > 0 && (
        <ul className="divide-y rounded border bg-white">
          {resumes.map((r) => (
            <li key={r.id} className="flex items-center gap-3 px-4 py-3 text-sm">
              <span className="font-medium">{r.file_name}</span>
              {r.is_master && <span className="rounded bg-sky-100 px-1.5 py-0.5 text-xs text-sky-800">Master</span>}
              <span className="text-zinc-500">{(r.size_bytes / 1024).toFixed(0)} KB · {new Date(r.created_at).toLocaleDateString()}</span>
              <span className="ml-auto flex gap-3">
                <button className="underline" disabled={!!busy} onClick={() => parse(r.id)}>
                  {busy === r.id ? "…" : "Extract & review"}
                </button>
                <button className="underline" onClick={() => download(`/resumes/${r.id}/download`, r.file_name)}>Download</button>
                <button className="text-red-600" disabled={!!busy} onClick={() => remove(r.id)}>Delete</button>
              </span>
            </li>
          ))}
        </ul>
      )}

      {extraction && (
        <>
          <h2 className="text-lg font-semibold">Review extracted details</h2>
          <ReviewForm key={extraction.resume_id + extraction.extractor} extraction={extraction}
            saving={busy === "save"} onSave={save} />
        </>
      )}
    </section>
  );
}
