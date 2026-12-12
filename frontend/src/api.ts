export type Role = "requester" | "pm" | "engineer" | "admin";

export const USERS: { id: string; name: string; role: Role; token: string }[] = [
  { id: "u_req", name: "Riya Sen", role: "requester", token: "requester-token" },
  { id: "u_pm", name: "Arun Mehta", role: "pm", token: "pm-token" },
  { id: "u_eng", name: "Dev Shah", role: "engineer", token: "engineer-token" },
  { id: "u_admin", name: "Noor Khan", role: "admin", token: "admin-token" },
];

export interface Whoami {
  id: string;
  name: string;
  role: Role;
}

export interface CaseSummary {
  id: string;
  title: string;
  status: string;
  updated_at: string;
  requester_id: string;
}

export interface Signals {
  priors?: Record<string, number>;
  entities?: {
    modules?: string[];
    times?: string[];
    numbers?: Array<string | number>;
    dates?: string[];
  };
  duplicate_candidates?: Array<{ id: string; score: number; title: string }>;
}

export interface CaseRecord extends CaseSummary {
  summary: string;
  step_count: number;
  questions_asked: number;
  asked_slots_json: string | string[];
  last_signals_json: string | Signals;
  assumptions_json: string | string[];
  resolution: string;
  created_at: string;
}

export interface ChatMessage {
  id: string;
  case_id: string;
  author_role: string;
  author_user_id: string;
  content: string;
  created_at: string;
}

export interface CaseFact {
  id: string;
  case_id: string;
  key: string;
  value: string;
  source: string;
  confidence: number;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface Classification {
  id: string;
  case_id: string;
  version: number;
  type: string;
  confidence: number;
  rationale: string;
  evidence_refs_json: string | string[];
  alternatives_json: string | Record<string, number>;
  evidence_refs?: string[];
  alternatives?: Record<string, number>;
  would_change_if: string;
  source: string;
  superseded_by: string;
  created_at: string;
}

export interface Ticket {
  id: string;
  case_id: string;
  title: string;
  description: string;
  acceptance_criteria: string;
  status: string;
  assignee_role: string;
  blocker: string;
  depends_on: string;
  validation_check: string;
  created_at: string;
  updated_at: string;
}

export interface Prd {
  id: string;
  case_id: string;
  title: string;
  current_version: number;
  status: string;
  created_at: string;
}

export interface PrdVersion {
  id: string;
  prd_id: string;
  version: number;
  content_json: string | Record<string, unknown>;
  content?: Record<string, unknown>;
  created_at: string;
}

export interface Decision {
  id: string;
  case_id: string;
  prd_id: string;
  key: string;
  statement: string;
  value: string;
  tag: string;
  locked: boolean;
  approver: string;
  approved_at: string | null;
  introduced_in_version: number;
  created_at: string;
}

export interface PrdBundle {
  prd: Prd;
  versions: PrdVersion[];
  decisions: Decision[];
}

export interface Conflict {
  id: string;
  case_id: string;
  topic: string;
  decision_id: string;
  position_a: string;
  stakeholder_a: string;
  position_b: string;
  stakeholder_b: string;
  status: string;
  resolution: string;
  created_at: string;
}

export interface Approval {
  id: string;
  case_id: string;
  kind: string;
  target_id: string;
  status: string;
  required_role: string;
  summary: string;
  requested_by?: string;
  decided_by?: string;
  comment?: string;
  created_at: string;
  decided_at?: string | null;
}

export interface Patch {
  id: string;
  case_id: string;
  attempt: number;
  hypothesis: string;
  relative_path: string;
  old_snippet?: string;
  new_snippet?: string;
  diff_text: string;
  test_output: string;
  test_passed: boolean;
  status: string;
  created_at: string;
}

export interface PrRecord {
  id: string;
  case_id: string;
  patch_id: string;
  summary: string;
  diff_text: string;
  test_output: string;
  test_passed: boolean;
  status: string;
  created_at: string;
}

export interface CaseBundle {
  case: CaseRecord;
  signals?: Signals;
  messages: ChatMessage[];
  facts: CaseFact[];
  classifications: Classification[];
  latest_classification: Classification | null;
  prds: PrdBundle[];
  conflicts: Conflict[];
  patches: Patch[];
  pr_records: PrRecord[];
  approvals: Approval[];
  tickets: Ticket[];
}

export interface AuditEvent {
  id: string;
  case_id: string;
  kind: string;
  actor: string;
  tool_name: string;
  input_json: string | unknown;
  output_json: string | unknown;
  tokens_in: number;
  tokens_out: number;
  latency_ms: number;
  cost_usd: number;
  created_at: string;
}

export interface NotificationItem {
  id: string;
  role: string;
  user_id: string;
  case_id: string;
  kind: string;
  message: string;
  read: boolean;
  created_at: string;
}

export interface FaultState {
  mode: string;
  tool_name: string;
  remaining: number;
}

export interface Metrics {
  cases_total: number;
  by_status: Record<string, number>;
  llm_calls: number;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  avg_latency_ms: number;
  tool_calls: number;
  approvals_pending: number;
}

export interface FollowupScan {
  notifications_created: number;
  reopened: number;
  confirmations: number;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function isStaff(role: string | undefined): boolean {
  return role === "pm" || role === "engineer" || role === "admin";
}

export function canDecide(role: string, kind: string): boolean {
  if (role === "admin") return true;
  if (kind === "patch") return role === "engineer";
  if (kind === "prd") return role === "pm";
  return false;
}

export function canPatchTicket(role: string): boolean {
  return isStaff(role);
}

export function canConfirmTicket(role: string): boolean {
  return role === "requester" || role === "admin";
}

export function canOverride(role: string): boolean {
  return role === "pm" || role === "admin";
}

export function parseJson<T>(raw: unknown, fallback: T): T {
  if (raw == null || raw === "") return fallback;
  if (typeof raw === "string") {
    try {
      return JSON.parse(raw) as T;
    } catch {
      return fallback;
    }
  }
  if (typeof raw === "object") return raw as T;
  return fallback;
}

export function prettyJson(raw: unknown): string {
  if (raw == null || raw === "") return "";
  if (typeof raw === "string") {
    try {
      return JSON.stringify(JSON.parse(raw), null, 2);
    } catch {
      return raw;
    }
  }
  try {
    return JSON.stringify(raw, null, 2);
  } catch {
    return String(raw);
  }
}

export function formatWhen(iso: string | null | undefined): string {
  if (!iso) return "";
  const normalized = /(?:Z|[+-]\d{2}:\d{2})$/.test(iso) ? iso : `${iso}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString();
}

export function formatUsd(value: number): string {
  if (!Number.isFinite(value)) return "$0.0000";
  return `$${value.toFixed(4)}`;
}

export function formatScore(value: number): string {
  if (!Number.isFinite(value)) return "0.00";
  return value.toFixed(2);
}

export function errorDetail(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  if (error instanceof Error) return error.message;
  return "request failed";
}

function detailFromBody(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") {
    if (typeof data === "string" && data.trim()) return data.trim();
    return fallback;
  }
  const detail = (data as { detail?: unknown }).detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const text = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "msg" in item) {
          return String((item as { msg: unknown }).msg);
        }
        return JSON.stringify(item);
      })
      .filter(Boolean)
      .join("; ");
    return text || fallback;
  }
  return fallback;
}

function expectArray<T>(value: unknown, label: string): T[] {
  if (Array.isArray(value)) return value as T[];
  throw new ApiError(500, `${label} was not a list.`);
}

async function request<T>(token: string | null, path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (token) headers.set("X-User-Token", token);
  if (init?.body != null && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the API.");
  }
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    throw new ApiError(response.status, detailFromBody(data, response.statusText || "request failed"));
  }
  return data as T;
}

function normalizeBundle(raw: CaseBundle | null): CaseBundle {
  if (!raw || !raw.case || !raw.case.id) {
    throw new ApiError(500, "Case bundle was missing the case.");
  }
  const latest = raw.latest_classification;
  const hasLatest =
    !!latest && typeof latest === "object" && typeof latest.type === "string" && latest.type.length > 0;
  return {
    case: raw.case,
    signals: raw.signals,
    messages: Array.isArray(raw.messages) ? raw.messages : [],
    facts: Array.isArray(raw.facts) ? raw.facts : [],
    classifications: Array.isArray(raw.classifications) ? raw.classifications : [],
    latest_classification: hasLatest ? latest : null,
    prds: Array.isArray(raw.prds) ? raw.prds : [],
    conflicts: Array.isArray(raw.conflicts) ? raw.conflicts : [],
    patches: Array.isArray(raw.patches) ? raw.patches : [],
    pr_records: Array.isArray(raw.pr_records) ? raw.pr_records : [],
    approvals: Array.isArray(raw.approvals) ? raw.approvals : [],
    tickets: Array.isArray(raw.tickets) ? raw.tickets : [],
  };
}

export const api = {
  whoami(token: string): Promise<Whoami> {
    return request(token, "/api/whoami");
  },
  listCases(token: string): Promise<CaseSummary[]> {
    return request<unknown>(token, "/api/cases").then((data) => expectArray<CaseSummary>(data, "Cases"));
  },
  getCase(token: string, id: string): Promise<CaseBundle> {
    return request<CaseBundle>(token, `/api/cases/${encodeURIComponent(id)}`).then(normalizeBundle);
  },
  createCase(token: string, message: string): Promise<CaseBundle> {
    return request<CaseBundle>(token, "/api/cases", {
      method: "POST",
      body: JSON.stringify({ message }),
    }).then(normalizeBundle);
  },
  postMessage(token: string, id: string, content: string): Promise<CaseBundle> {
    return request<CaseBundle>(token, `/api/cases/${encodeURIComponent(id)}/messages`, {
      method: "POST",
      body: JSON.stringify({ content }),
    }).then(normalizeBundle);
  },
  listApprovals(token: string, status = "pending"): Promise<Approval[]> {
    const query = new URLSearchParams({ status });
    return request<unknown>(token, `/api/approvals?${query.toString()}`).then((data) =>
      expectArray<Approval>(data, "Approvals"),
    );
  },
  decideApproval(
    token: string,
    id: string,
    decision: "approved" | "rejected",
    comment: string,
  ): Promise<unknown> {
    return request(token, `/api/approvals/${encodeURIComponent(id)}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, comment }),
    });
  },
  listTickets(token: string): Promise<Ticket[]> {
    return request<unknown>(token, "/api/tickets").then((data) => expectArray<Ticket>(data, "Tickets"));
  },
  patchTicket(token: string, id: string, status: string, blocker: string): Promise<unknown> {
    return request(token, `/api/tickets/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ status, blocker }),
    });
  },
  confirmTicket(token: string, id: string, accepted: boolean): Promise<unknown> {
    return request(token, `/api/tickets/${encodeURIComponent(id)}/confirm`, {
      method: "POST",
      body: JSON.stringify({ accepted }),
    });
  },
  audit(token: string, caseId: string): Promise<AuditEvent[]> {
    const query = new URLSearchParams({ case_id: caseId });
    return request<unknown>(token, `/api/audit?${query.toString()}`).then((data) =>
      expectArray<AuditEvent>(data, "Audit"),
    );
  },
  metrics(token: string): Promise<Metrics> {
    return request(token, "/api/metrics");
  },
  fault(token: string): Promise<FaultState> {
    return request(token, "/api/faults");
  },
  setFault(token: string, body: { mode: string; tool_name: string; remaining: number }): Promise<FaultState> {
    return request(token, "/api/faults", { method: "POST", body: JSON.stringify(body) });
  },
  feedback(
    token: string,
    caseId: string,
    body: { rating: number; comment: string; correction: string },
  ): Promise<unknown> {
    return request(token, `/api/cases/${encodeURIComponent(caseId)}/feedback`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  overrideClassification(
    token: string,
    caseId: string,
    body: { type: string; reason: string; pattern: string },
  ): Promise<unknown> {
    return request(token, `/api/cases/${encodeURIComponent(caseId)}/classifications`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },
  notifications(token: string): Promise<NotificationItem[]> {
    return request<unknown>(token, "/api/notifications").then((data) =>
      expectArray<NotificationItem>(data, "Notifications"),
    );
  },
  markNotificationRead(token: string, id: string): Promise<unknown> {
    return request(token, `/api/notifications/${encodeURIComponent(id)}/read`, {
      method: "POST",
    });
  },
  tickFollowups(token: string, staleAfterSeconds = 0): Promise<FollowupScan> {
    return request(token, "/api/followups/tick", {
      method: "POST",
      body: JSON.stringify({ stale_after_seconds: staleAfterSeconds }),
    });
  },
};
