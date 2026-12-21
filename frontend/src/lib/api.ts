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
      ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, typeof body.detail === "string" ? body.detail : res.statusText);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

/** Downloads a protected file and opens the browser's save dialog. */
export async function download(path: string, fileName: string) {
  const { data } = await createClient().auth.getSession();
  const res = await fetch(`${API}/api${path}`, {
    headers: { Authorization: `Bearer ${data.session?.access_token ?? ""}` },
  });
  if (!res.ok) throw new ApiError(res.status, res.statusText);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: fileName });
  a.click();
  URL.revokeObjectURL(url);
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
  education: Education[];
  experience: Experience[];
  projects: Project[];
  certifications: Certification[];
  links: Link[];
  work_authorization: Record<string, unknown>;
  field_sources: Record<string, FieldSource>;
  is_approved: boolean;
  profile_version: number;
  updated_at: string;
};

export type Education = { institution: string; degree?: string | null; field_of_study?: string | null;
  start_date?: string | null; end_date?: string | null; grade?: string | null };
export type Experience = { company: string; title: string; start_date?: string | null; end_date?: string | null;
  is_internship?: boolean; description?: string | null };
export type Project = { name: string; description?: string | null; skills?: string[]; url?: string | null };
export type Certification = { name: string; issuer?: string | null; issued_date?: string | null };
export type Link = { label: string; url: string };

export type Draft = {
  full_name: string | null;
  contact_details: { email?: string | null; phone?: string | null };
  location: string | null;
  experience_summary: string | null;
  education: Education[];
  experience: Experience[];
  skills: string[];
  projects: Project[];
  certifications: Certification[];
  links: Link[];
};

export type Confidence = "high" | "low" | "missing";

export type Extraction = {
  resume_id: string;
  extractor: string;
  draft: Draft;
  confidence: Partial<Record<keyof Draft, Confidence>>;
  warnings: string[];
};

export type Resume = {
  id: string;
  file_name: string;
  file_type: "pdf" | "docx";
  size_bytes: number;
  is_master: boolean;
  has_text: boolean;
  created_at: string;
};

export type JobStatus = "discovered" | "filtered" | "duplicate" | "eligible" | "needs_review" | "skipped" | "resume_generated";

export type Job = {
  id: string;
  source: "greenhouse" | "lever" | "website" | "apify";
  company_name: string;
  job_title: string;
  job_url: string;
  apply_url: string | null;
  location: string | null;
  work_mode: string | null;
  employment_type: string | null;
  department: string | null;
  posted_at: string | null;
  is_active: boolean;
  status: JobStatus;
  filter_reasons: string[];
  duplicate_of_job_id: string | null;
  discovered_at: string;
  match_score: number | null;
};

export type JobDetail = Job & { job_description: string };
export type JobPage = { items: Job[]; total: number; counts: Partial<Record<JobStatus, number>> };

export type Run = {
  id: string;
  trigger: "manual" | "schedule";
  slot: string | null;
  status: "running" | "succeeded" | "partial" | "failed";
  stats: Record<string, number>;
  errors: { source: string; error: string }[];
  started_at: string;
  finished_at: string | null;
};

export type Source = {
  id: string;
  provider: "greenhouse" | "lever" | "website" | "apify";
  board_token: string;
  company_name: string;
  region: "us" | "eu";
  enabled: boolean;
  last_fetched_at: string | null;
  last_error: string | null;
  open_jobs: number | null;
};

export type Preferences = {
  preferred_titles: string[];
  locations: string[];
  work_modes: ("remote" | "hybrid" | "onsite")[];
  employment_types: string[];
  excluded_companies: string[];
  included_companies: string[];
  required_skills: string[];
  max_age_days: number;
  match_threshold: number;
  automation_enabled: boolean;
  auto_queue: boolean;
  submit_mode: "review" | "auto";
  daily_limit: number;
  discovery_enabled: boolean;
  discovery_times: string[];
  timezone: string;
};

export type Gate = { name: string; result: "pass" | "fail" | "unknown"; detail: string };

export type Match = {
  id: string;
  job_id: string;
  profile_version: number;
  match_score: number;
  threshold: number;
  score_breakdown: Record<string, { score: number; weight: number; points: number; detail: string }>;
  eligibility_result: "eligible" | "skipped" | "needs_review";
  gates: Gate[];
  matching_skills: string[];
  missing_requirements: string[];
  explanation: string[];
  model_version: string;
  user_decision: "eligible" | "skipped" | null;
  user_feedback: "good_match" | "bad_match" | null;
  created_at: string;
  disclaimer: string;
};

export type TailoredItem = { name?: string; title?: string; company?: string; start_date?: string | null;
  end_date?: string | null; url?: string | null; bullets: string[]; source: string };

export type Tailored = {
  id: string;
  job_id: string;
  source_resume_id: string | null;
  profile_version: number;
  generated_content: {
    header: { name: string | null; email?: string | null; phone?: string | null; location?: string | null; links: Link[] };
    target: { job_title: string; company: string };
    summary: string | null;
    skills: string[];
    experience: TailoredItem[];
    projects: TailoredItem[];
    education: Education[];
    certifications: Certification[];
  };
  changes: { type: string; source: string; why: string; from?: unknown; to?: unknown }[];
  warnings: string[];
  generation_version: string;
  reports: { section: string; note: string; reported_at: string }[];
  created_at: string;
};

export type TailoredSummary = { id: string; job_id: string; job_title: string; company_name: string;
  profile_version: number; generation_version: string; n_changes: number; n_reports: number; created_at: string };

export type AppStatus = "queued" | "in_progress" | "awaiting_user_action" | "submitted" | "acknowledged" | "failed" | "expired";

export type Application = {
  id: string;
  job_id: string;
  tailored_resume_id: string | null;
  status: AppStatus;
  status_reason: string | null;
  submission_timestamp: string | null;
  submission_evidence: Record<string, string>;
  platform_reference: string | null;
  failure_reason: string | null;
  created_at: string;
  updated_at: string;
  job_title: string | null;
  company_name: string | null;
  job_url: string | null;
};

export type AppEvent = { id: string; event_type: string; from_status: string | null; to_status: string | null;
  actor: string; event_details: Record<string, unknown>; event_timestamp: string };

export type ApplicationsPage = { items: Application[]; counts: Partial<Record<AppStatus, number>>;
  submitted_today: number; daily_limit: number };

export type AgentInfo = { id: string; agent_name: string; agent_version: string | null; status: string;
  last_seen_at: string | null; created_at: string };

export type DayCounts = { discovered: number; analyzed: number; eligible: number; resumes: number;
  submitted: number; failed: number; skipped: number };
export type Overview = { date: string; timezone: string; today: DayCounts & { pending: number };
  needs_you: number; application_totals: Record<string, number>; total_jobs: number };
export type DailyRow = DayCounts & { date: string };
export type WeeklyRow = DayCounts & { week_start: string };
export type PlatformRow = { platform: string; applications: number; submitted: number; failed: number };
export type CompanyRow = { company: string; applications: number; submitted: number };
export type MatchDistribution = { bins: { from: number; to: number; count: number }[]; analyzed: number;
  average: number | null; threshold: number | null };
export type FailureRow = { status: string; reason: string; count: number };
export type Responses = { submitted_awaiting_response: number; acknowledged: number;
  interview_invitations: number | null; rejections: number | null; offers: number | null; note: string };

export const OUTCOME_KINDS = [
  ["recruiter_contact", "Recruiter contact"], ["assessment", "Assessment"], ["interview_invited", "Interview invited"],
  ["interview_completed", "Interview done"], ["rejected", "Rejected"], ["offer", "Offer"],
  ["offer_accepted", "Offer accepted"], ["offer_declined", "Offer declined"], ["withdrawn", "Withdrawn"],
] as const;
export type OutcomeKind = (typeof OUTCOME_KINDS)[number][0];
export type Outcome = { id: string; application_id: string; kind: OutcomeKind; occurred_at: string; note: string | null; source: string };
