"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, ApiError, type FieldSource, type Profile } from "@/lib/api";

const SOURCE_LABEL: Record<FieldSource, string> = { resume: "From resume", manual: "Entered by you", ai: "AI generated" };

function SourceBadge({ source }: { source?: FieldSource }) {
  if (!source) return null;
  const color = source === "ai" ? "bg-amber-100 text-amber-800" : source === "resume" ? "bg-sky-100 text-sky-800" : "bg-zinc-100";
  return <span className={`ml-2 rounded px-1.5 py-0.5 text-xs ${color}`}>{SOURCE_LABEL[source]}</span>;
}

export default function ProfilePage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [form, setForm] = useState({ full_name: "", location: "", skills: "", experience_summary: "" });
  const [status, setStatus] = useState<string | null>(null);

  function load(p: Profile) {
    setProfile(p);
    setForm({
      full_name: p.full_name ?? "",
      location: p.location ?? "",
      skills: p.skills.join(", "),
      experience_summary: p.experience_summary ?? "",
    });
  }

  useEffect(() => {
    api<Profile>("/profile")
      .then(load)
      .catch((e) => setStatus(e instanceof ApiError && e.status === 404 ? "No profile yet. Fill it in below." : e.message));
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    try {
      load(await api<Profile>("/profile", {
        method: "PUT",
        body: JSON.stringify({
          full_name: form.full_name || null,
          location: form.location || null,
          experience_summary: form.experience_summary || null,
          skills: form.skills.split(",").map((s) => s.trim()).filter(Boolean),
        }),
      }));
      setStatus("Saved. Review and approve before automation uses it.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  async function approve() {
    try {
      load(await api<Profile>("/profile/approve", { method: "POST" }));
      setStatus("Profile approved.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  const src = profile?.field_sources ?? {};
  const field = (key: keyof typeof form, label: string, textarea = false) => (
    <label className="block space-y-1">
      <span className="text-sm font-medium">{label}<SourceBadge source={src[key]} /></span>
      {textarea ? (
        <textarea className="w-full rounded border px-3 py-2" rows={4} value={form[key]}
          onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
      ) : (
        <input className="w-full rounded border px-3 py-2" value={form[key]}
          onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
      )}
    </label>
  );

  return (
    <section className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Candidate profile</h1>
        {profile && (
          <span className={`rounded px-2 py-1 text-sm ${profile.is_approved ? "bg-green-100 text-green-800" : "bg-yellow-100 text-yellow-800"}`}>
            v{profile.profile_version} · {profile.is_approved ? "Approved" : "Needs review"}
          </span>
        )}
      </div>
      {status && <p className="text-sm text-zinc-600">{status}</p>}
      <form onSubmit={save} className="space-y-4 rounded border bg-white p-6">
        {field("full_name", "Full name")}
        {field("location", "Current location")}
        {field("skills", "Skills (comma separated)")}
        {field("experience_summary", "Summary", true)}
        <div className="flex gap-3">
          <button className="rounded bg-zinc-900 px-4 py-2 text-white">Save</button>
          {profile && !profile.is_approved && (
            <button type="button" onClick={approve} className="rounded border px-4 py-2">Approve profile</button>
          )}
        </div>
      </form>
      {profile && (
        <div className="space-y-3 rounded border bg-white p-6 text-sm">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">From your resume</h2>
            <Link href="/resume" className="underline">Re-import or edit in detail</Link>
          </div>
          <p><b>Education</b><SourceBadge source={src.education} />: {profile.education.map((e) => [e.degree, e.institution].filter(Boolean).join(", ")).join(" · ") || "None"}</p>
          <p><b>Experience</b><SourceBadge source={src.experience} />: {profile.experience.map((e) => `${e.title} at ${e.company}`).join(" · ") || "None"}</p>
          <p><b>Projects</b><SourceBadge source={src.projects} />: {profile.projects.map((p) => p.name).join(" · ") || "None"}</p>
          <p><b>Certifications</b><SourceBadge source={src.certifications} />: {profile.certifications.map((c) => c.name).join(" · ") || "None"}</p>
        </div>
      )}
      {!profile && <Link href="/resume" className="underline">Start by uploading your resume</Link>}
    </section>
  );
}
