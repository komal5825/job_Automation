import { createClient } from "@/lib/supabase/client";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** Calls the FastAPI backend with the current Supabase access token. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data } = await createClient().auth.getSession();
  const token = data.session?.access_token;
  const res = await fetch(`${API}/api${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, typeof body.detail === "string" ? body.detail : res.statusText);
  }
  return res.json();
}

export type FieldSource = "resume" | "manual" | "ai";

export type Profile = {
  id: string;
  full_name: string | null;
  contact_details: { email?: string; phone?: string };
  location: string | null;
  preferred_locations: string[];
  experience_summary: string | null;
  skills: string[];
  education: { institution: string; degree?: string }[];
  experience: { company: string; title: string }[];
  projects: { name: string; description?: string }[];
  certifications: { name: string }[];
  links: { label: string; url: string }[];
  work_authorization: Record<string, unknown>;
  field_sources: Record<string, FieldSource>;
  is_approved: boolean;
  profile_version: number;
  updated_at: string;
};
