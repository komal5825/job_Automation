"use client";

import { useState } from "react";
import type { Confidence, Draft, Extraction } from "@/lib/api";

type Key = keyof Draft;

const input = "w-full rounded border px-2 py-1.5 text-sm";

function Badge({ c }: { c?: Confidence }) {
  if (c === "low") return <span className="ml-2 rounded bg-amber-100 px-1.5 py-0.5 text-xs text-amber-800">Check this</span>;
  if (c === "missing") return <span className="ml-2 rounded bg-zinc-200 px-1.5 py-0.5 text-xs">Not found</span>;
  return null;
}

/** Editable list of objects, one row per item. */
function Rows<T extends Record<string, unknown>>({ items, cols, blank, onChange }: {
  items: T[]; cols: { key: keyof T & string; label: string; wide?: boolean }[]; blank: T; onChange: (v: T[]) => void;
}) {
  const set = (i: number, k: keyof T, v: string) =>
    onChange(items.map((it, j) => (j === i ? { ...it, [k]: v || null } : it)));
  return (
    <div className="space-y-2">
      {items.map((it, i) => (
        <div key={i} className="flex flex-wrap items-start gap-2 rounded border bg-zinc-50 p-2">
          {cols.map((c) => (
            <input key={c.key} className={`${input} ${c.wide ? "basis-full" : "flex-1 min-w-32"}`} placeholder={c.label}
              value={(it[c.key] as string | null) ?? ""} onChange={(e) => set(i, c.key, e.target.value)} />
          ))}
          <button type="button" className="text-xs text-red-600" onClick={() => onChange(items.filter((_, j) => j !== i))}>
            Remove
          </button>
        </div>
      ))}
      <button type="button" className="text-sm underline" onClick={() => onChange([...items, blank])}>+ Add</button>
    </div>
  );
}

export default function ReviewForm({ extraction, onSave, saving }: {
  extraction: Extraction;
  saving: boolean;
  onSave: (draft: Draft, edited: Key[]) => void;
}) {
  const [d, setD] = useState<Draft>(extraction.draft);
  const [edited, setEdited] = useState<Set<Key>>(new Set());
  const [skillsText, setSkillsText] = useState(extraction.draft.skills.join(", "));
  const conf = extraction.confidence;

  function update<K extends Key>(k: K, v: Draft[K]) {
    setD((prev) => ({ ...prev, [k]: v }));
    setEdited((prev) => new Set(prev).add(k));
  }

  const label = (k: Key, text: string) => (
    <span className="text-sm font-medium">{text}<Badge c={conf[k]} />{edited.has(k) && <span className="ml-2 text-xs text-zinc-500">edited</span>}</span>
  );

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const skills = skillsText.split(",").map((s) => s.trim()).filter(Boolean);
    const draft = { ...d, skills };
    const changed = new Set(edited);
    if (skills.join("|") !== extraction.draft.skills.join("|")) changed.add("skills");
    onSave(draft, [...changed]);
  }

  return (
    <form onSubmit={submit} className="space-y-5 rounded border bg-white p-6">
      {extraction.warnings.length > 0 && (
        <ul className="list-disc rounded bg-amber-50 p-3 pl-6 text-sm text-amber-900">
          {extraction.warnings.map((w) => <li key={w}>{w}</li>)}
        </ul>
      )}
      <p className="text-xs text-zinc-500">
        Extracted with {extraction.extractor}. Check every field: only what you approve is used for applications.
      </p>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block space-y-1">{label("full_name", "Full name")}
          <input className={input} value={d.full_name ?? ""} onChange={(e) => update("full_name", e.target.value || null)} /></label>
        <label className="block space-y-1">{label("location", "Current location")}
          <input className={input} value={d.location ?? ""} onChange={(e) => update("location", e.target.value || null)} /></label>
        <label className="block space-y-1">{label("contact_details", "Email")}
          <input className={input} value={d.contact_details.email ?? ""}
            onChange={(e) => update("contact_details", { ...d.contact_details, email: e.target.value || null })} /></label>
        <label className="block space-y-1">{label("contact_details", "Phone")}
          <input className={input} value={d.contact_details.phone ?? ""}
            onChange={(e) => update("contact_details", { ...d.contact_details, phone: e.target.value || null })} /></label>
      </div>

      <label className="block space-y-1">{label("experience_summary", "Summary")}
        <textarea className={input} rows={3} value={d.experience_summary ?? ""}
          onChange={(e) => update("experience_summary", e.target.value || null)} /></label>

      <label className="block space-y-1">{label("skills", "Skills (comma separated)")}
        <textarea className={input} rows={2} value={skillsText} onChange={(e) => setSkillsText(e.target.value)} /></label>

      <fieldset className="space-y-1">{label("education", "Education")}
        <Rows items={d.education} onChange={(v) => update("education", v)}
          blank={{ institution: "", degree: null, start_date: null, end_date: null, grade: null }}
          cols={[{ key: "institution", label: "Institution" }, { key: "degree", label: "Degree" },
            { key: "start_date", label: "Start" }, { key: "end_date", label: "End" }, { key: "grade", label: "Grade" }]} />
      </fieldset>

      <fieldset className="space-y-1">{label("experience", "Experience (incl. internships)")}
        <Rows items={d.experience} onChange={(v) => update("experience", v)}
          blank={{ title: "", company: "", start_date: null, end_date: null, description: null }}
          cols={[{ key: "title", label: "Title" }, { key: "company", label: "Company" },
            { key: "start_date", label: "Start" }, { key: "end_date", label: "End" },
            { key: "description", label: "What you did", wide: true }]} />
      </fieldset>

      <fieldset className="space-y-1">{label("projects", "Projects")}
        <Rows items={d.projects} onChange={(v) => update("projects", v)} blank={{ name: "", description: null }}
          cols={[{ key: "name", label: "Name" }, { key: "url", label: "Link" },
            { key: "description", label: "Description", wide: true }]} />
      </fieldset>

      <fieldset className="space-y-1">{label("certifications", "Certifications")}
        <Rows items={d.certifications} onChange={(v) => update("certifications", v)} blank={{ name: "", issuer: null }}
          cols={[{ key: "name", label: "Name" }, { key: "issuer", label: "Issuer" }, { key: "issued_date", label: "Date" }]} />
      </fieldset>

      <fieldset className="space-y-1">{label("links", "Links")}
        <Rows items={d.links} onChange={(v) => update("links", v)} blank={{ label: "", url: "" }}
          cols={[{ key: "label", label: "Label" }, { key: "url", label: "URL" }]} />
      </fieldset>

      <button disabled={saving} className="rounded bg-zinc-900 px-4 py-2 text-white disabled:opacity-50">
        {saving ? "Saving…" : "Approve and save profile"}
      </button>
    </form>
  );
}
