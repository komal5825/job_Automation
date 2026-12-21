"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

export default function NavAuth() {
  const router = useRouter();
  const [email, setEmail] = useState<string | null | undefined>(undefined);

  useEffect(() => {
    const supabase = createClient();
    supabase.auth.getSession().then(({ data }) => setEmail(data.session?.user.email ?? null));
    const { data } = supabase.auth.onAuthStateChange((_e, session) => setEmail(session?.user.email ?? null));
    return () => data.subscription.unsubscribe();
  }, []);

  if (email === undefined) return <span className="ml-auto" />;
  if (!email) return <Link href="/login" className="ml-auto">Sign in</Link>;
  return (
    <span className="ml-auto flex items-center gap-3">
      <span className="text-zinc-700">{email}</span>
      <button className="underline" onClick={async () => { await createClient().auth.signOut(); router.push("/login"); router.refresh(); }}>
        Sign out
      </button>
    </span>
  );
}
