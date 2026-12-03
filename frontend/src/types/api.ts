// Types mirroring the FastAPI response schemas (backend/app/schemas/api.py).

export type ProjectStatus =
  | "draft"
  | "starting"
  | "running"
  | "stopping"
  | "stopped"
  | "completed"
  | "paused"
  | "failed";

export type ResearchStatus = "pending" | "researched" | "partial" | "failed";
export type ApprovalStatus = "draft" | "approved" | "rejected";

export const SERVICE_NAMES = [
  "AI Voice Receptionist",
  "AI Website Chatbot",
  "Appointment Automation",
  "Website & SEO",
] as const;
export type ServiceName = (typeof SERVICE_NAMES)[number];

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface User {
  id: number;
  email: string;
}

export interface AgentSession {
  id: number;
  managed_agent_session_id: string;
  status: string;
  last_event_id: string | null;
  started_at: string;
  completed_at: string | null;
  error_message: string | null;
}

export interface Project {
  id: number;
  name: string;
  location: string;
  country: string;
  city: string;
  target_count: number;
  specialty: string | null;
  preferred_services: string[];
  status: ProjectStatus;
  agent_session_id: string | null;
  current_task: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  clinics_found: number;
  runner_attached: boolean;
}

export interface ProjectDetail extends Project {
  sessions: AgentSession[];
  console_url: string | null;
}

export interface ResearchEvent {
  id: number;
  project_id: number;
  event_type: string;
  summary: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ProjectStatusSnapshot {
  status: ProjectStatus;
  current_task: string | null;
  error_message: string | null;
  clinics_found: number;
  target_count: number;
  runner_attached: boolean;
}

export interface Finding {
  id: number;
  category: string;
  observation: string;
  why_it_matters: string | null;
  evidence: string;
  source_url: string | null;
  confidence: number;
  is_verified: boolean;
  recommended_service: string | null;
  created_at: string;
}

export interface RecommendedService {
  id: number;
  service_name: string;
  explanation: string;
  priority: number;
}

export interface Outreach {
  id: number;
  clinic_id: number;
  initial_subject: string;
  subject_options: string[];
  initial_email: string;
  followup_one: string;
  followup_two: string;
  linkedin_message: string;
  primary_service: string | null;
  service_rationale: string | null;
  approval_status: ApprovalStatus;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ScoreCategory {
  key: string;
  label: string;
  weight: number;
  proposed: number;
  score: number;
  reasons: string[];
  finding_indexes: number[];
  evidence_count: number;
  adjustments: string[];
}

export interface ScoreBreakdown {
  total?: number;
  categories?: ScoreCategory[];
}

export interface ClinicSummary {
  id: number;
  project_id: number | null;
  business_name: string;
  website: string | null;
  city: string | null;
  country: string | null;
  lead_score: number | null;
  research_confidence: number | null;
  research_status: ResearchStatus;
  primary_service: string | null;
  created_at: string;
}

export interface ClinicDetail extends ClinicSummary {
  address: string | null;
  phone: string | null;
  public_email: string | null;
  contact_url: string | null;
  business_description: string | null;
  opening_hours: string | null;
  services_offered: string[];
  source_urls: string[];
  score_breakdown: ScoreBreakdown;
  opportunity_summary: string | null;
  findings: Finding[];
  recommended_services: RecommendedService[];
  outreach_draft: Outreach | null;
  updated_at: string;
}

export interface DashboardStats {
  total_projects: number;
  active_projects: number;
  total_clinics: number;
  qualified_prospects: number;
  qualified_threshold: number;
  average_lead_score: number | null;
  voice_receptionist_opportunities: number;
  website_improvement_opportunities: number;
  chatbot_opportunities: number;
  appointment_automation_opportunities: number;
  drafts_awaiting_review: number;
  recent_activity: ResearchEvent[];
}
