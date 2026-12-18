import Link from "next/link";

export default function Home() {
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">Your job search, organised</h1>
      <p className="text-zinc-600">
        Upload your resume, approve your profile, and track every application. Match scores are an
        internal job-fit estimate, not an employer&apos;s ATS score.
      </p>
      <div className="flex gap-3">
        <Link href="/login" className="rounded bg-zinc-900 px-4 py-2 text-white">Get started</Link>
        <Link href="/dashboard" className="rounded border px-4 py-2">Dashboard</Link>
      </div>
    </section>
  );
}
