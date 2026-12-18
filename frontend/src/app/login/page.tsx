"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    const supabase = createClient();
    const { data, error } =
      mode === "signin"
        ? await supabase.auth.signInWithPassword({ email, password })
        : await supabase.auth.signUp({ email, password });
    setBusy(false);
    if (error) return setMessage(error.message);
    if (mode === "signup" && !data.session) return setMessage("Check your email to confirm your account.");
    router.push("/dashboard");
    router.refresh();
  }

  return (
    <form onSubmit={submit} className="mx-auto max-w-sm space-y-4">
      <h1 className="text-xl font-semibold">{mode === "signin" ? "Sign in" : "Create account"}</h1>
      <input className="w-full rounded border px-3 py-2" type="email" placeholder="Email" required
        value={email} onChange={(e) => setEmail(e.target.value)} />
      <input className="w-full rounded border px-3 py-2" type="password" placeholder="Password" required minLength={8}
        value={password} onChange={(e) => setPassword(e.target.value)} />
      <button disabled={busy} className="w-full rounded bg-zinc-900 py-2 text-white disabled:opacity-50">
        {busy ? "…" : mode === "signin" ? "Sign in" : "Sign up"}
      </button>
      {message && <p className="text-sm text-red-600">{message}</p>}
      <button type="button" className="text-sm underline"
        onClick={() => setMode(mode === "signin" ? "signup" : "signin")}>
        {mode === "signin" ? "Need an account? Sign up" : "Have an account? Sign in"}
      </button>
    </form>
  );
}
