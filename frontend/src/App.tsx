import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  USERS,
  api,
  canConfirmTicket,
  canDecide,
  canOverride,
  canPatchTicket,
  errorDetail,
  formatScore,
  formatUsd,
  formatWhen,
  isStaff,
  parseJson,
  prettyJson,
  type Approval,
  type AuditEvent,
  type CaseBundle,
  type CaseFact,
  type CaseSummary,
  type Classification,
  type Conflict,
  type Decision,
  type FaultState,
  type Metrics,
  type NotificationItem,
  type Patch,
  type PrdVersion,
  type Signals,
  type Ticket,
  type Whoami,
} from "./api";

type View = "cases" | "approvals" | "tickets" | "audit" | "notifications" | "metrics";

const VIEWS: { id: View; label: string }[] = [
  { id: "cases", label: "Cases" },
  { id: "approvals", label: "Approvals" },
  { id: "tickets", label: "Tickets" },
  { id: "audit", label: "Audit" },
  { id: "notifications", label: "Notifications" },
  { id: "metrics", label: "Metrics" },
];

const PROMPTS = [
  "The collection dashboard is showing incorrect numbers.",
  "We need AI to improve agent productivity.",
  "The system is not allowing agents to call customers after 7 PM. Please fix this.",
  "The business problem is that ops retypes dashboard totals every Monday. Affected users are ops analysts. Success metric is a weekly CSV used without rework. Please add a CSV download on the collection dashboard. It must show gross collections only, with reversals in a separate column. Ops confirmed this yesterday.",
  "Payments posted after 6:30 PM UTC are landing on the wrong business date in the settlement report. A payment at 2026-03-15 19:00 UTC showed as 15 March but India business date should be 16 March.",
];

const PRD_FIELDS: { key: string; label: string }[] = [
  { key: "problem", label: "Problem" },
  { key: "users", label: "Users" },
  { key: "baseline", label: "Baseline" },
  { key: "goals_metrics", label: "Goals and metrics" },
  { key: "proposed_solution", label: "Proposed solution" },
  { key: "alternatives", label: "Alternatives" },
  { key: "non_goals", label: "Non-goals" },
  { key: "edge_cases", label: "Edge cases" },
  { key: "open_questions", label: "Open questions" },
  { key: "dependencies", label: "Dependencies" },
  { key: "acceptance_criteria", label: "Acceptance criteria" },
];

const CLASS_TYPES = ["bug", "feature", "enhancement", "config_ops", "duplicate"];
const TICKET_COLUMNS: { status: string; label: string }[] = [
  { status: "open", label: "Open" },
  { status: "in_progress", label: "In progress" },
  { status: "blocked", label: "Blocked" },
  { status: "pending_confirmation", label: "Pending confirmation" },
  { status: "done", label: "Done" },
];
const PRIOR_ORDER = ["bug", "feature", "enhancement", "config_ops", "duplicate"];

function loadToken(): string {
  try {
    const saved = localStorage.getItem("casework.token");
    if (saved && USERS.some((user) => user.token === saved)) return saved;
  } catch {
    /* private mode can block storage */
  }
  return USERS[0].token;
}

function personName(id: string): string {
  if (!id) return "";
  return USERS.find((user) => user.id === id)?.name ?? id;
}

function messageClass(role: string): string {
  if (role === "user") return "msg msg-user";
  if (role === "system") return "msg msg-system";
  return "msg msg-assistant";
}

function messageLabel(role: string): string {
  if (role === "user") return "User";
  if (role === "system") return "System";
  return "Assistant";
}

function diffClass(line: string): string {
  if (line.startsWith("+++") || line.startsWith("---")) return "diff-meta";
  if (line.startsWith("@@")) return "diff-hunk";
  if (line.startsWith("+")) return "diff-add";
  if (line.startsWith("-")) return "diff-del";
  return "diff-ctx";
}

function patchDiff(patch: Patch): string {
  if (patch.diff_text.trim()) return patch.diff_text;
  if (!patch.old_snippet && !patch.new_snippet) return "";
  const lines = [`--- ${patch.relative_path}`, `+++ ${patch.relative_path}`];
  for (const line of (patch.old_snippet ?? "").split("\n")) {
    if (patch.old_snippet) lines.push(`-${line}`);
  }
  for (const line of (patch.new_snippet ?? "").split("\n")) {
    if (patch.new_snippet) lines.push(`+${line}`);
  }
  return lines.join("\n");
}

function stringList(raw: unknown): string[] {
  const parsed = parseJson<unknown>(raw, null);
  if (Array.isArray(parsed)) return parsed.map((item) => String(item));
  if (typeof raw === "string" && raw.trim() && raw.trim() !== "[]") return [raw];
  return [];
}

function scoreMap(raw: unknown): Array<[string, number]> {
  const parsed = parseJson<Record<string, unknown>>(raw, {});
  return Object.entries(parsed)
    .map(([key, value]) => [key, typeof value === "number" ? value : Number(value)] as [string, number])
    .filter((entry) => Number.isFinite(entry[1]))
    .sort((a, b) => b[1] - a[1]);
}

function sortedFacts(facts: CaseFact[]): CaseFact[] {
  const rank: Record<string, number> = { confirmed: 0, assumed: 1, contradicted: 2 };
  return [...facts].sort((a, b) => {
    const byStatus = (rank[a.status] ?? 9) - (rank[b.status] ?? 9);
    if (byStatus !== 0) return byStatus;
    return a.key.localeCompare(b.key);
  });
}

function fieldOf(content: Record<string, unknown>, key: string): { value: string; tag: string } {
  const raw = content[key];
  if (raw && typeof raw === "object" && !Array.isArray(raw)) {
    const record = raw as { value?: unknown; tag?: unknown };
    return {
      value: record.value == null ? "" : String(record.value),
      tag: record.tag == null ? "" : String(record.tag),
    };
  }
  if (typeof raw === "string" || typeof raw === "number") return { value: String(raw), tag: "" };
  return { value: "", tag: "" };
}

function StatusPill({ status }: { status: string }) {
  const tone =
    status === "assumed"
      ? "pill pill-assumed"
      : status === "contradicted" || status === "rejected" || status === "tests_failed" || status === "escalated"
        ? "pill pill-bad"
        : status === "confirmed" || status === "approved" || status === "resolved" || status === "tests_passed"
          ? "pill pill-ok"
          : "pill";
  const known = status === "assumed" || status === "contradicted" || status === "confirmed";
  const label = known ? status.charAt(0).toUpperCase() + status.slice(1) : status.replaceAll("_", " ");
  return <span className={tone}>{label}</span>;
}

function Tag({ tag }: { tag: string }) {
  if (!tag) return null;
  const tone = tag === "assumption" ? "tag tag-assumption" : "tag tag-confirmed";
  return <span className={tone}>{tag}</span>;
}

function LockTag({ locked }: { locked: boolean }) {
  return <span className={locked ? "tag tag-locked" : "tag"}>{locked ? "locked" : "unlocked"}</span>;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <h3>{title}</h3>
      {children}
    </section>
  );
}

function Empty({ children }: { children: string }) {
  return <p className="empty">{children}</p>;
}

function DiffView({ text }: { text: string }) {
  if (!text.trim()) return <Empty>No diff yet.</Empty>;
  return (
    <pre className="diff" aria-label="Patch diff">
      {text.split("\n").map((line, index) => (
        <div key={`${index}-${line}`} className={diffClass(line)}>
          {line.length ? line : " "}
        </div>
      ))}
    </pre>
  );
}

function Alternatives({ raw }: { raw: unknown }) {
  const rows = scoreMap(raw);
  if (!rows.length) return <Empty>No alternatives recorded.</Empty>;
  return (
    <ul className="alts">
      {rows.map(([name, score]) => (
        <li key={name}>
          <span>{name}</span>
          <span className="num">{formatScore(score)}</span>
        </li>
      ))}
    </ul>
  );
}

function DecideForm({
  approval,
  role,
  disabled,
  onDecide,
}: {
  approval: Approval;
  role: string;
  disabled: boolean;
  onDecide: (decision: "approved" | "rejected", comment: string) => void;
}) {
  const [comment, setComment] = useState("");
  if (approval.status !== "pending" || !canDecide(role, approval.kind)) {
    return approval.comment ? <p className="muted">Comment: {approval.comment}</p> : null;
  }
  const rejectBlocked = comment.trim().length === 0;
  return (
    <div className="decide">
      <label className="field">
        <span>Reason</span>
        <textarea
          rows={2}
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          placeholder="Required to reject. A patch rejection is stored as a correction."
        />
      </label>
      <div className="row-actions">
        <button type="button" disabled={disabled} onClick={() => onDecide("approved", comment.trim())}>
          Approve
        </button>
        <button
          type="button"
          className="danger"
          disabled={disabled || rejectBlocked}
          onClick={() => onDecide("rejected", comment.trim())}
        >
          Reject
        </button>
      </div>
      {rejectBlocked ? <p className="hint">A reason is required to reject.</p> : null}
    </div>
  );
}

function ClassificationCard({ row }: { row: Classification }) {
  const evidence = stringList(row.evidence_refs ?? row.evidence_refs_json);
  return (
    <article className="stack-card">
      <div className="card-head">
        <strong>{row.type}</strong>
        <span className="num">confidence {formatScore(row.confidence)}</span>
        <span className="muted">
          v{row.version} · {row.source}
        </span>
      </div>
      <p>{row.rationale || "No rationale recorded."}</p>
      <p className="muted">Would change if: {row.would_change_if || "not recorded"}</p>
      <h4>Alternatives</h4>
      <Alternatives raw={row.alternatives ?? row.alternatives_json} />
      <h4>Evidence</h4>
      {evidence.length ? (
        <ul className="plain">
          {evidence.map((item) => (
            <li key={item}>
              <code>{item}</code>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No evidence refs.</Empty>
      )}
    </article>
  );
}

function SignalsBlock({ raw }: { raw: unknown }) {
  const signals = parseJson<Signals>(raw, {});
  const priors = signals.priors ?? {};
  const priorKeys = [...PRIOR_ORDER.filter((key) => key in priors), ...Object.keys(priors).filter((key) => !PRIOR_ORDER.includes(key))];
  const entities = signals.entities ?? {};
  const groups = [
    ["modules", entities.modules ?? []],
    ["times", entities.times ?? []],
    ["numbers", entities.numbers ?? []],
    ["dates", entities.dates ?? []],
  ] as const;
  const hasEntity = groups.some(([, values]) => values.length > 0);
  const duplicates = signals.duplicate_candidates ?? [];
  if (!priorKeys.length && !hasEntity && !duplicates.length) return <Empty>No signals yet.</Empty>;
  return (
    <div className="stack">
      {priorKeys.length ? (
        <ul className="alts">
          {priorKeys.map((key) => (
            <li key={key}>
              <span>{key}</span>
              <span className="num">{formatScore(Number(priors[key]))}</span>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No priors.</Empty>
      )}
      {hasEntity ? (
        groups.map(([label, values]) =>
          values.length ? (
            <p key={label} className="chips">
              <span className="muted">{label}</span>
              {values.map((value) => (
                <span key={`${label}-${value}`} className="chip">
                  {String(value)}
                </span>
              ))}
            </p>
          ) : null,
        )
      ) : (
        <Empty>No entities.</Empty>
      )}
      {duplicates.length ? (
        <ul className="plain">
          {duplicates.map((item) => (
            <li key={item.id}>
              <code>{item.id}</code> {item.title} <span className="num">{formatScore(item.score)}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function versionContent(version: PrdVersion): Record<string, unknown> {
  if (version.content && typeof version.content === "object") return version.content;
  return parseJson<Record<string, unknown>>(version.content_json, {});
}

function signalsSource(bundle: CaseBundle): unknown {
  if (bundle.signals && Object.keys(bundle.signals).length > 0) return bundle.signals;
  return bundle.case.last_signals_json;
}

function PrdVersionBlock({ version }: { version: PrdVersion }) {
  const content = versionContent(version);
  const known = new Set(PRD_FIELDS.map((field) => field.key));
  const extras = Object.keys(content).filter((key) => key !== "decisions" && !known.has(key));
  return (
    <div className="stack-card">
      <div className="card-head">
        <strong>Version {version.version}</strong>
        <span className="muted">{formatWhen(version.created_at)}</span>
      </div>
      {PRD_FIELDS.map((field) => {
        const item = fieldOf(content, field.key);
        return (
          <div key={field.key} className="prd-field">
            <h4>
              {field.label} <Tag tag={item.tag} />
            </h4>
            <p>{item.value.trim() ? item.value : "Empty."}</p>
          </div>
        );
      })}
      {extras.map((key) => {
        const item = fieldOf(content, key);
        return (
          <div key={key} className="prd-field">
            <h4>
              {key} <Tag tag={item.tag} />
            </h4>
            <p>{item.value.trim() ? item.value : prettyValue(content[key])}</p>
          </div>
        );
      })}
    </div>
  );
}

function prettyValue(value: unknown): string {
  if (value == null) return "Empty.";
  if (typeof value === "string") return value || "Empty.";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function DecisionList({ decisions }: { decisions: Decision[] }) {
  if (!decisions.length) return <Empty>No locked or unlocked decisions.</Empty>;
  return (
    <div className="stack">
      {decisions.map((decision) => (
        <article key={decision.id} className="stack-card">
          <div className="card-head">
            <strong>{decision.key}</strong>
            <Tag tag={decision.tag} />
            <LockTag locked={decision.locked} />
          </div>
          <p>{decision.statement}</p>
          <p className="muted">
            Value <code>{decision.value}</code>
            {decision.approver ? ` · approver ${personName(decision.approver)}` : ""}
            {decision.approved_at ? ` · ${formatWhen(decision.approved_at)}` : ""}
            {` · introduced in v${decision.introduced_in_version}`}
          </p>
        </article>
      ))}
    </div>
  );
}

function FeedbackForm({
  disabled,
  onSubmit,
}: {
  disabled: boolean;
  onSubmit: (rating: number, comment: string, correction: string) => Promise<void>;
}) {
  const [rating, setRating] = useState("");
  const [comment, setComment] = useState("");
  const [correction, setCorrection] = useState("");
  const [note, setNote] = useState("");
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        const value = Number(rating);
        if (!value) return;
        void onSubmit(value, comment.trim(), correction.trim())
          .then(() => {
            setNote("Feedback recorded.");
            setComment("");
            setCorrection("");
          })
          .catch(() => undefined);
      }}
    >
      <label className="field">
        <span>Rating</span>
        <select value={rating} onChange={(event) => setRating(event.target.value)}>
          <option value="">Choose 1 to 5</option>
          {[1, 2, 3, 4, 5].map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>Comment</span>
        <textarea rows={2} value={comment} onChange={(event) => setComment(event.target.value)} />
      </label>
      <label className="field">
        <span>Correction</span>
        <textarea
          rows={2}
          value={correction}
          onChange={(event) => setCorrection(event.target.value)}
          placeholder="A non-empty correction is stored as knowledge."
        />
      </label>
      <button type="submit" disabled={disabled || !rating}>
        Send feedback
      </button>
      {note ? <p className="hint">{note}</p> : null}
    </form>
  );
}

function OverrideForm({
  disabled,
  onSubmit,
}: {
  disabled: boolean;
  onSubmit: (type: string, reason: string, pattern: string) => Promise<void>;
}) {
  const [type, setType] = useState(CLASS_TYPES[0]);
  const [reason, setReason] = useState("");
  const [pattern, setPattern] = useState("");
  return (
    <form
      className="stack"
      onSubmit={(event) => {
        event.preventDefault();
        if (!reason.trim()) return;
        void onSubmit(type, reason.trim(), pattern.trim())
          .then(() => {
            setReason("");
            setPattern("");
          })
          .catch(() => undefined);
      }}
    >
      <label className="field">
        <span>Type</span>
        <select value={type} onChange={(event) => setType(event.target.value)}>
          {CLASS_TYPES.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>Reason</span>
        <textarea rows={2} value={reason} onChange={(event) => setReason(event.target.value)} required />
      </label>
      <label className="field">
        <span>Pattern</span>
        <input value={pattern} onChange={(event) => setPattern(event.target.value)} placeholder="Optional overlap pattern" />
      </label>
      <button type="submit" disabled={disabled || !reason.trim()}>
        Override classification
      </button>
    </form>
  );
}

function CaseInspector({
  bundle,
  role,
  busy,
  onDecide,
  onFeedback,
  onOverride,
}: {
  bundle: CaseBundle;
  role: string;
  busy: boolean;
  onDecide: (id: string, decision: "approved" | "rejected", comment: string) => void;
  onFeedback: (rating: number, comment: string, correction: string) => Promise<void>;
  onOverride: (type: string, reason: string, pattern: string) => Promise<void>;
}) {
  const current = bundle.classifications.filter((row) => !row.superseded_by);
  const currentRows = current.length
    ? [...current].sort((a, b) => b.version - a.version)
    : bundle.latest_classification
      ? [bundle.latest_classification]
      : [];
  const currentIds = new Set(currentRows.map((row) => row.id));
  const earlier = bundle.classifications
    .filter((row) => !currentIds.has(row.id))
    .sort((a, b) => b.version - a.version);
  const assumptions = stringList(bundle.case.assumptions_json);
  const prByPatch = new Map(bundle.pr_records.map((record) => [record.patch_id, record]));
  const patches = [...bundle.patches].sort((a, b) => a.attempt - b.attempt);
  const approvals = [...bundle.approvals].sort((a, b) => a.created_at.localeCompare(b.created_at));

  return (
    <>
      <Section title="Case">
        <div className="card-head">
          <StatusPill status={bundle.case.status} />
          <code>{bundle.case.id}</code>
        </div>
        <p className="muted">
          Questions {bundle.case.questions_asked} · steps {bundle.case.step_count} · requester{" "}
          {personName(bundle.case.requester_id)}
        </p>
        {bundle.case.summary ? <p>{bundle.case.summary}</p> : <Empty>No summary yet.</Empty>}
        {assumptions.length ? (
          <p className="muted">Assumed at stop: {assumptions.join(", ")}</p>
        ) : null}
      </Section>

      <Section title="Resolution / escalation packet">
        {bundle.case.resolution ? (
          <pre className="mono">{bundle.case.resolution}</pre>
        ) : bundle.case.status === "escalated" ? (
          <Empty>This case is escalated, but the packet is empty.</Empty>
        ) : (
          <Empty>No resolution or escalation packet yet.</Empty>
        )}
      </Section>

      <Section title="Classification">
        {currentRows.length ? (
          currentRows.map((row) => <ClassificationCard key={row.id} row={row} />)
        ) : (
          <Empty>No classification yet.</Empty>
        )}
        {earlier.length ? (
          <details className="earlier">
            <summary>Earlier versions</summary>
            {earlier.map((row) => (
              <ClassificationCard key={row.id} row={row} />
            ))}
          </details>
        ) : null}
        {canOverride(role) ? (
          <div className="inset">
            <h4>Human override</h4>
            <OverrideForm disabled={busy} onSubmit={onOverride} />
          </div>
        ) : null}
      </Section>

      <Section title="Signals">
        <SignalsBlock raw={signalsSource(bundle)} />
      </Section>

      <Section title="Facts">
        {bundle.facts.length ? (
          <div className="stack">
            {sortedFacts(bundle.facts).map((fact) => (
              <article key={fact.id} className="stack-card">
                <div className="card-head">
                  <strong>{fact.key}</strong>
                  <StatusPill status={fact.status} />
                  <span className="num">{formatScore(fact.confidence)}</span>
                </div>
                <p>{fact.value}</p>
                <p className="muted">Source {fact.source || "unknown"}</p>
              </article>
            ))}
          </div>
        ) : (
          <Empty>No facts recorded yet.</Empty>
        )}
      </Section>

      <Section title="PRD">
        {bundle.prds.length ? (
          bundle.prds.map((item) =>
            item.prd ? (
              <div key={item.prd.id} className="stack">
                <div className="card-head">
                  <strong>{item.prd.title || "Untitled PRD"}</strong>
                  <StatusPill status={item.prd.status} />
                  <span className="muted">current v{item.prd.current_version}</span>
                </div>
                {[...(item.versions ?? [])]
                  .sort((a, b) => b.version - a.version)
                  .map((version) => (
                    <PrdVersionBlock key={version.id} version={version} />
                  ))}
                <h4>Decisions</h4>
                <DecisionList decisions={item.decisions ?? []} />
              </div>
            ) : null,
          )
        ) : (
          <Empty>No PRD yet.</Empty>
        )}
      </Section>

      <Section title="Conflicts">
        {bundle.conflicts.length ? (
          bundle.conflicts.map((conflict: Conflict) => (
            <article key={conflict.id} className="stack-card">
              <div className="card-head">
                <strong>{conflict.topic || "Conflict"}</strong>
                <StatusPill status={conflict.status} />
              </div>
              <p>
                <span className="muted">{conflict.stakeholder_a || "Stakeholder A"}: </span>
                {conflict.position_a}
              </p>
              <p>
                <span className="muted">{conflict.stakeholder_b || "Stakeholder B"}: </span>
                {conflict.position_b}
              </p>
              {conflict.resolution ? <p>Resolution: {conflict.resolution}</p> : null}
            </article>
          ))
        ) : (
          <Empty>No conflicts.</Empty>
        )}
      </Section>

      <Section title="Patch">
        {patches.length ? (
          patches.map((patch) => {
            const record = prByPatch.get(patch.id);
            return (
              <article key={patch.id} className="stack-card">
                <div className="card-head">
                  <strong>Attempt {patch.attempt}</strong>
                  <StatusPill status={patch.status} />
                  <span className={patch.test_passed ? "pill pill-ok" : "pill pill-bad"}>
                    {patch.test_passed ? "passed" : "failed"}
                  </span>
                </div>
                <p>{patch.hypothesis}</p>
                <p className="muted">
                  <code>{patch.relative_path}</code>
                  {record ? ` · PR ${record.id} ${record.status}` : " · no PR record"}
                </p>
                {record?.summary ? <p>{record.summary}</p> : null}
                <DiffView text={patchDiff(patch)} />
                <h4>Test output</h4>
                <pre className="mono">{patch.test_output.trim() ? patch.test_output : "No test output."}</pre>
              </article>
            );
          })
        ) : (
          <Empty>No patches yet.</Empty>
        )}
      </Section>

      <Section title="Approvals">
        {approvals.length ? (
          approvals.map((approval) => (
            <article key={approval.id} className="stack-card">
              <div className="card-head">
                <strong>{approval.kind}</strong>
                <StatusPill status={approval.status} />
                <span className="muted">requires {approval.required_role}</span>
              </div>
              <p>{approval.summary || "No summary."}</p>
              <p className="muted">
                <code>{approval.id}</code>
                {approval.decided_by ? ` · decided by ${personName(approval.decided_by)}` : ""}
              </p>
              <DecideForm approval={approval} role={role} disabled={busy} onDecide={(decision, comment) => onDecide(approval.id, decision, comment)} />
            </article>
          ))
        ) : (
          <Empty>No approvals on this case.</Empty>
        )}
      </Section>

      <Section title="Feedback">
        <FeedbackForm disabled={busy} onSubmit={onFeedback} />
      </Section>

      <Section title="Tickets">
        {bundle.tickets.length ? (
          <ul className="plain">
            {bundle.tickets.map((ticket) => (
              <li key={ticket.id}>
                {ticket.title} <StatusPill status={ticket.status} />
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No tickets on this case.</Empty>
        )}
      </Section>
    </>
  );
}

function CasesView({
  token,
  role,
  caseId,
  onSelect,
  onError,
  onClearError,
  onActivity,
}: {
  token: string;
  role: string;
  caseId: string | null;
  onSelect: (id: string | null) => void;
  onError: (error: unknown) => void;
  onClearError: () => void;
  onActivity: () => void;
}) {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [bundle, setBundle] = useState<CaseBundle | null>(null);
  const [loadingList, setLoadingList] = useState(true);
  const [loadingCase, setLoadingCase] = useState(false);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    setLoadingList(true);
    api
      .listCases(token)
      .then((rows) => {
        if (!cancelled) setCases(rows);
      })
      .catch((error: unknown) => {
        if (!cancelled) onError(error);
      })
      .finally(() => {
        if (!cancelled) setLoadingList(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, onError]);

  useEffect(() => {
    if (!caseId) {
      setBundle(null);
      return;
    }
    let cancelled = false;
    setBundle((current) => (current?.case.id === caseId ? current : null));
    setLoadingCase(true);
    api
      .getCase(token, caseId)
      .then((next) => {
        if (!cancelled) setBundle(next);
      })
      .catch((error: unknown) => {
        if (!cancelled) onError(error);
      })
      .finally(() => {
        if (!cancelled) setLoadingCase(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, caseId, onError]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [bundle?.messages.length, bundle?.case.id, busy]);

  async function reloadCases() {
    setCases(await api.listCases(token));
  }

  async function send(text: string, forceNew: boolean) {
    const content = text.trim();
    if (!content || busy) return;
    setDraft(text);
    setBusy(true);
    onClearError();
    try {
      const next =
        forceNew || !caseId ? await api.createCase(token, content) : await api.postMessage(token, caseId, content);
      setDraft("");
      setBundle(next);
      onSelect(next.case.id);
      await reloadCases();
      onActivity();
    } catch (error) {
      onError(error);
    } finally {
      setBusy(false);
    }
  }

  async function decide(id: string, decision: "approved" | "rejected", comment: string) {
    if (busy) return;
    setBusy(true);
    onClearError();
    try {
      await api.decideApproval(token, id, decision, comment);
      if (caseId) setBundle(await api.getCase(token, caseId));
      await reloadCases();
      onActivity();
    } catch (error) {
      onError(error);
    } finally {
      setBusy(false);
    }
  }

  async function feedback(rating: number, comment: string, correction: string) {
    if (!caseId) return;
    onClearError();
    try {
      await api.feedback(token, caseId, { rating, comment, correction });
    } catch (error) {
      onError(error);
      throw error;
    }
  }

  async function override(type: string, reason: string, pattern: string) {
    if (!caseId) return;
    onClearError();
    try {
      await api.overrideClassification(token, caseId, { type, reason, pattern });
      setBundle(await api.getCase(token, caseId));
      await reloadCases();
    } catch (error) {
      onError(error);
      throw error;
    }
  }

  const messages = bundle ? [...bundle.messages].sort((a, b) => a.created_at.localeCompare(b.created_at)) : [];

  return (
    <div className="cases">
      <aside className="case-list">
        <div className="list-head">
          <button
            type="button"
            className="primary"
            onClick={() => {
              onSelect(null);
              setBundle(null);
              composerRef.current?.focus();
            }}
          >
            New request
          </button>
        </div>
        <div className="case-scroll">
          {loadingList ? <Empty>Loading cases.</Empty> : null}
          {!loadingList && cases.length === 0 ? <Empty>No cases yet. Send a request to open one.</Empty> : null}
          {cases.map((item) => (
            <button
              key={item.id}
              type="button"
              className="case-item"
              aria-current={item.id === caseId ? "true" : undefined}
              onClick={() => onSelect(item.id)}
            >
              <span className="case-title">{item.title || "Untitled case"}</span>
              <span className="case-meta">
                <StatusPill status={item.status} />
                <span>{formatWhen(item.updated_at)}</span>
              </span>
            </button>
          ))}
        </div>
        <div className="prompts">
          <h2>Examples</h2>
          {PROMPTS.map((prompt) => (
            <button key={prompt} type="button" disabled={busy} onClick={() => void send(prompt, true)}>
              {prompt}
            </button>
          ))}
        </div>
      </aside>

      <section className="thread">
        <header className="thread-head">
          {bundle ? (
            <>
              <h2>{bundle.case.title}</h2>
              <StatusPill status={bundle.case.status} />
            </>
          ) : (
            <h2>New request</h2>
          )}
        </header>
        <div className="busy-bar" data-active={busy ? "true" : "false"} aria-hidden="true" />
        <div className="messages">
          {loadingCase && !bundle ? <Empty>Loading this case.</Empty> : null}
          {!loadingCase && !bundle && messages.length === 0 ? (
            <div className="thread-empty">
              <strong>Describe a request</strong>
              Pick an example on the left, or type a bug, feature, or ops issue. Casework gathers context,
              classifies it, and drives investigation or a PRD.
            </div>
          ) : null}
          {bundle && messages.length === 0 ? <Empty>This case has no messages yet.</Empty> : null}
          {messages.map((message) => (
            <article key={message.id} className={messageClass(message.author_role)}>
              <span className="msg-meta">
                {messageLabel(message.author_role)} · {formatWhen(message.created_at)}
              </span>
              {message.content}
            </article>
          ))}
          {busy ? <p className="msg msg-system">Working on this request…</p> : null}
          <div ref={endRef} />
        </div>
        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault();
            void send(draft, false);
          }}
        >
          <label className="field">
            <span className="sr">Message</span>
            <textarea
              ref={composerRef}
              rows={3}
              value={draft}
              disabled={busy}
              placeholder="Describe the request. Enter sends. Shift+Enter adds a line."
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void send(draft, false);
                }
              }}
            />
          </label>
          <button type="submit" className="primary" disabled={busy || !draft.trim()}>
            {busy ? "Working" : "Send"}
          </button>
        </form>
      </section>

      <aside className="inspector">
        {!caseId && !bundle ? (
          <div className="thread-empty">
            <strong>Inspector</strong>
            Classification, facts, PRD versions, patches, and approvals appear here once a case is open.
          </div>
        ) : null}
        {caseId && loadingCase && !bundle ? <Empty>Loading this case.</Empty> : null}
        {bundle ? (
          <CaseInspector
            bundle={bundle}
            role={role}
            busy={busy}
            onDecide={(id, decision, comment) => void decide(id, decision, comment)}
            onFeedback={feedback}
            onOverride={override}
          />
        ) : null}
      </aside>
    </div>
  );
}

function ApprovalsView({
  token,
  role,
  onError,
  onClearError,
  onActivity,
  onOpenCase,
}: {
  token: string;
  role: string;
  onError: (error: unknown) => void;
  onClearError: () => void;
  onActivity: () => void;
  onOpenCase: (id: string) => void;
}) {
  const [rows, setRows] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setFailed(false);
    api
      .listApprovals(token)
      .then((next) => {
        if (!cancelled) setRows(next);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFailed(true);
          setRows([]);
          onError(error);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, reload, onError]);

  async function decide(id: string, decision: "approved" | "rejected", comment: string) {
    setBusyId(id);
    onClearError();
    try {
      await api.decideApproval(token, id, decision, comment);
      setReload((value) => value + 1);
      onActivity();
    } catch (error) {
      onError(error);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="page">
      <h2>Pending approvals</h2>
      {loading && rows.length === 0 ? <Empty>Loading approvals.</Empty> : null}
      {!loading && !failed && rows.length === 0 ? <Empty>No pending approvals.</Empty> : null}
      <div className="list-stack">
        {rows.map((approval) => (
          <article key={approval.id} className="stack-card">
            <div className="card-head">
              <strong>{approval.kind}</strong>
              <StatusPill status={approval.status} />
              <span className="muted">requires {approval.required_role}</span>
            </div>
            <p>{approval.summary || "No summary."}</p>
            <p className="muted">
              Case{" "}
              <button type="button" className="link" onClick={() => onOpenCase(approval.case_id)}>
                <code>{approval.case_id}</code>
              </button>
              {approval.target_id ? (
                <>
                  {" "}
                  · target <code>{approval.target_id}</code>
                </>
              ) : null}
            </p>
            <DecideForm
              approval={approval}
              role={role}
              disabled={busyId === approval.id}
              onDecide={(decision, comment) => void decide(approval.id, decision, comment)}
            />
          </article>
        ))}
      </div>
    </div>
  );
}

function TicketCard({
  ticket,
  role,
  busy,
  onUpdate,
  onConfirm,
  onOpenCase,
}: {
  ticket: Ticket;
  role: string;
  busy: boolean;
  onUpdate: (status: string, blocker: string) => void;
  onConfirm: (accepted: boolean) => void;
  onOpenCase: (id: string) => void;
}) {
  const [status, setStatus] = useState(ticket.status);
  const [blocker, setBlocker] = useState(ticket.blocker ?? "");

  useEffect(() => {
    setStatus(ticket.status);
    setBlocker(ticket.blocker ?? "");
  }, [ticket.id, ticket.status, ticket.blocker]);

  return (
    <article className="ticket-card">
      <strong>{ticket.title}</strong>
      <p className="muted">
        <button type="button" className="link" onClick={() => onOpenCase(ticket.case_id)}>
          <code>{ticket.case_id}</code>
        </button>
      </p>
      {ticket.description ? <p>{ticket.description}</p> : null}
      <p>
        <span className="muted">Acceptance: </span>
        {ticket.acceptance_criteria}
      </p>
      <p className="muted">
        Assignee {ticket.assignee_role || "unassigned"} · check {ticket.validation_check || "manual"}
        {ticket.depends_on ? ` · depends on ${ticket.depends_on}` : ""}
      </p>
      {ticket.blocker ? <p>Blocker: {ticket.blocker}</p> : null}
      {canPatchTicket(role) ? (
        <div className="stack">
          <label className="field">
            <span>Status</span>
            <select value={status} onChange={(event) => setStatus(event.target.value)}>
              {TICKET_COLUMNS.map((column) => (
                <option key={column.status} value={column.status}>
                  {column.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Blocker</span>
            <input value={blocker} onChange={(event) => setBlocker(event.target.value)} />
          </label>
          <button type="button" disabled={busy} onClick={() => onUpdate(status, blocker.trim())}>
            Update
          </button>
        </div>
      ) : null}
      {ticket.status === "pending_confirmation" && canConfirmTicket(role) ? (
        <div className="row-actions">
          <button type="button" disabled={busy} onClick={() => onConfirm(true)}>
            Accept
          </button>
          <button type="button" className="danger" disabled={busy} onClick={() => onConfirm(false)}>
            Reject
          </button>
        </div>
      ) : null}
    </article>
  );
}

function TicketsView({
  token,
  role,
  onError,
  onClearError,
  onActivity,
  onOpenCase,
}: {
  token: string;
  role: string;
  onError: (error: unknown) => void;
  onClearError: () => void;
  onActivity: () => void;
  onOpenCase: (id: string) => void;
}) {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setFailed(false);
    api
      .listTickets(token)
      .then((next) => {
        if (!cancelled) setTickets(next);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFailed(true);
          setTickets([]);
          onError(error);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, reload, onError]);

  async function refreshCase(ticketId: string, caseId: string, attemptedDone: boolean) {
    const rows = await api.listTickets(token);
    setTickets(rows);
    const bundle = await api.getCase(token, caseId);
    const updated = rows.find((item) => item.id === ticketId);
    const bounced = attemptedDone && updated != null && updated.status !== "done";
    setNotice(
      bounced
        ? `Refreshed case ${bundle.case.id}. Status is ${bundle.case.status}. The done check did not hold, so the ticket is ${updated.status.replaceAll("_", " ")}.`
        : `Refreshed case ${bundle.case.id}. Status is ${bundle.case.status}.`,
    );
  }

  async function update(ticket: Ticket, status: string, blocker: string) {
    setBusyId(ticket.id);
    onClearError();
    setNotice("");
    try {
      await api.patchTicket(token, ticket.id, status, blocker);
      if (status === "done") await refreshCase(ticket.id, ticket.case_id, true);
      else setReload((value) => value + 1);
      onActivity();
    } catch (error) {
      onError(error);
    } finally {
      setBusyId(null);
    }
  }

  async function confirm(ticket: Ticket, accepted: boolean) {
    setBusyId(ticket.id);
    onClearError();
    setNotice("");
    try {
      await api.confirmTicket(token, ticket.id, accepted);
      await refreshCase(ticket.id, ticket.case_id, false);
      onActivity();
    } catch (error) {
      onError(error);
    } finally {
      setBusyId(null);
    }
  }

  const known = new Set(TICKET_COLUMNS.map((column) => column.status));
  const other = tickets.filter((ticket) => !known.has(ticket.status));

  return (
    <div className="page">
      <h2>Tickets</h2>
      {loading && tickets.length === 0 ? <Empty>Loading tickets.</Empty> : null}
      {!loading && !failed && tickets.length === 0 ? <Empty>No tickets yet.</Empty> : null}
      {notice ? <p className="note">{notice}</p> : null}
      <div className="board">
        {TICKET_COLUMNS.map((column) => {
          const items = tickets.filter((ticket) => ticket.status === column.status);
          return (
            <section key={column.status} className="column">
              <h3>
                {column.label} <span className="num">{items.length}</span>
              </h3>
              {items.length === 0 && tickets.length > 0 ? <Empty>No tickets in this column.</Empty> : null}
              {items.map((ticket) => (
                <TicketCard
                  key={ticket.id}
                  ticket={ticket}
                  role={role}
                  busy={busyId === ticket.id}
                  onOpenCase={onOpenCase}
                  onUpdate={(status, blocker) => void update(ticket, status, blocker)}
                  onConfirm={(accepted) => void confirm(ticket, accepted)}
                />
              ))}
            </section>
          );
        })}
        {other.length ? (
          <section className="column">
            <h3>Other</h3>
            {other.map((ticket) => (
              <TicketCard
                key={ticket.id}
                ticket={ticket}
                role={role}
                busy={busyId === ticket.id}
                onOpenCase={onOpenCase}
                onUpdate={(status, blocker) => void update(ticket, status, blocker)}
                onConfirm={(accepted) => void confirm(ticket, accepted)}
              />
            ))}
          </section>
        ) : null}
      </div>
    </div>
  );
}

function AuditView({
  token,
  initialCaseId,
  onError,
}: {
  token: string;
  initialCaseId: string | null;
  onError: (error: unknown) => void;
}) {
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [caseId, setCaseId] = useState(initialCaseId ?? "");
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [loadingCases, setLoadingCases] = useState(true);
  const [loadingEvents, setLoadingEvents] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoadingCases(true);
    api
      .listCases(token)
      .then((rows) => {
        if (!cancelled) setCases(rows);
      })
      .catch((error: unknown) => {
        if (!cancelled) onError(error);
      })
      .finally(() => {
        if (!cancelled) setLoadingCases(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, onError]);

  useEffect(() => {
    if (!caseId) {
      setEvents([]);
      setFailed(false);
      return;
    }
    let cancelled = false;
    setLoadingEvents(true);
    setFailed(false);
    api
      .audit(token, caseId)
      .then((rows) => {
        if (!cancelled) {
          setEvents([...rows].sort((a, b) => a.created_at.localeCompare(b.created_at)));
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFailed(true);
          setEvents([]);
          onError(error);
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingEvents(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, caseId, onError]);

  return (
    <div className="page">
      <h2>Audit</h2>
      <label className="field audit-picker">
        <span>Case</span>
        <select value={caseId} onChange={(event) => setCaseId(event.target.value)}>
          <option value="">Select a case</option>
          {cases.map((item) => (
            <option key={item.id} value={item.id}>
              {item.title || item.id}
            </option>
          ))}
        </select>
      </label>
      {loadingCases ? <Empty>Loading cases.</Empty> : null}
      {!caseId ? <Empty>Select a case to see its audit timeline.</Empty> : null}
      {caseId && loadingEvents ? <Empty>Loading the audit timeline.</Empty> : null}
      {caseId && !loadingEvents && !failed && events.length === 0 ? (
        <Empty>This case has no audit events.</Empty>
      ) : null}
      <ol className="timeline">
        {events.map((event) => (
          <li key={event.id} className="audit-row">
            <div className="audit-meta">
              <time dateTime={event.created_at}>{formatWhen(event.created_at)}</time>
              <span className="pill">{event.kind}</span>
              <span>{event.tool_name || "no tool"}</span>
              <span className="num">
                in {event.tokens_in} · out {event.tokens_out}
              </span>
              <span className="num">{event.latency_ms} ms</span>
              <span className="num">{formatUsd(event.cost_usd)}</span>
              <span className="muted">{event.actor}</span>
            </div>
            <details>
              <summary>Input and output</summary>
              <h4>Input</h4>
              <pre className="mono">{prettyJson(event.input_json) || "Empty."}</pre>
              <h4>Output</h4>
              <pre className="mono">{prettyJson(event.output_json) || "Empty."}</pre>
            </details>
          </li>
        ))}
      </ol>
    </div>
  );
}

function NotificationsView({
  token,
  onError,
  onOpenCase,
  onChanged,
}: {
  token: string;
  onError: (error: unknown) => void;
  onOpenCase: (id: string) => void;
  onChanged: () => void;
}) {
  const [rows, setRows] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setFailed(false);
    api
      .notifications(token)
      .then((next) => {
        if (!cancelled) setRows(next);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFailed(true);
          setRows([]);
          onError(error);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, onError]);

  async function open(item: NotificationItem) {
    setBusyId(item.id);
    try {
      if (!item.read) await api.markNotificationRead(token, item.id);
      onChanged();
      if (item.case_id) onOpenCase(item.case_id);
      else setRows((current) => current.map((row) => (row.id === item.id ? { ...row, read: true } : row)));
    } catch (error) {
      onError(error);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="page">
      <h2>Notifications</h2>
      {loading ? <Empty>Loading notifications.</Empty> : null}
      {!loading && !failed && rows.length === 0 ? <Empty>No notifications.</Empty> : null}
      <ul className="note-list">
        {rows.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={item.read ? "note-item read" : "note-item"}
              disabled={busyId === item.id}
              onClick={() => void open(item)}
            >
              <span className="pill">{item.kind}</span>
              <span>{item.message}</span>
              <span className="muted">
                {formatWhen(item.created_at)} · {item.read ? "read" : "unread"}
                {item.case_id ? ` · ${item.case_id}` : ""}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function MetricsView({
  token,
  role,
  onError,
}: {
  token: string;
  role: string;
  onError: (error: unknown) => void;
}) {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [faultMode, setFaultMode] = useState("off");
  const [toolName, setToolName] = useState("run_tests");
  const [remaining, setRemaining] = useState(1);
  const [faultNote, setFaultNote] = useState("");

  useEffect(() => {
    if (role !== "admin") return;
    let cancelled = false;
    api
      .fault(token)
      .then((state: FaultState) => {
        if (cancelled) return;
        setFaultMode(state.mode || "off");
        if (state.tool_name) setToolName(state.tool_name);
        if (state.remaining) setRemaining(state.remaining);
      })
      .catch((error: unknown) => {
        if (!cancelled) onError(error);
      });
    return () => {
      cancelled = true;
    };
  }, [token, role, onError]);

  async function applyFault(mode: string) {
    setFaultNote("");
    try {
      const next = await api.setFault(token, { mode, tool_name: toolName, remaining });
      setFaultMode(next.mode);
      setFaultNote(next.mode === "off" ? "Faults are off." : `Fault mode is ${next.mode}.`);
    } catch (error) {
      onError(error);
    }
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setFailed(false);
    api
      .metrics(token)
      .then((next) => {
        if (!cancelled) setMetrics(next);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFailed(true);
          setMetrics(null);
          onError(error);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, onError]);

  const statusRows = metrics ? Object.entries(metrics.by_status) : [];

  return (
    <div className="page">
      <h2>Metrics</h2>
      {loading ? <Empty>Loading metrics.</Empty> : null}
      {metrics && !failed ? (
        <div className="metrics-grid">
          <article className="metric">
            <span>Cases</span>
            <strong>{metrics.cases_total}</strong>
          </article>
          <article className="metric">
            <span>LLM calls</span>
            <strong>{metrics.llm_calls}</strong>
          </article>
          <article className="metric">
            <span>Tokens in</span>
            <strong>{metrics.tokens_in.toLocaleString()}</strong>
          </article>
          <article className="metric">
            <span>Tokens out</span>
            <strong>{metrics.tokens_out.toLocaleString()}</strong>
          </article>
          <article className="metric">
            <span>Projected cost</span>
            <strong>{formatUsd(metrics.cost_usd)}</strong>
          </article>
          <article className="metric">
            <span>Average latency</span>
            <strong>{metrics.avg_latency_ms} ms</strong>
          </article>
          <article className="metric">
            <span>Tool calls</span>
            <strong>{metrics.tool_calls}</strong>
          </article>
          <article className="metric">
            <span>Approvals pending</span>
            <strong>{metrics.approvals_pending}</strong>
          </article>
          <article className="metric metric-wide">
            <span>Cases by status</span>
            {statusRows.length ? (
              <ul className="alts">
                {statusRows.map(([status, count]) => (
                  <li key={status}>
                    <span>{status.replaceAll("_", " ")}</span>
                    <span className="num">{count}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>No cases by status.</Empty>
            )}
          </article>
        </div>
      ) : null}
      {role === "admin" ? (
        <form
          className="fault-box stack"
          onSubmit={(event) => {
            event.preventDefault();
            void applyFault(faultMode);
          }}
        >
          <h3>Fault injection</h3>
          <p className="muted">
            Admin only. A fired fault is written to the case audit timeline and as a system message. Turn it off when the demo beat is done.
          </p>
          <label className="field">
            <span>Mode</span>
            <select value={faultMode} onChange={(event) => setFaultMode(event.target.value)}>
              <option value="off">off</option>
              <option value="force_test_failure">force_test_failure</option>
              <option value="llm_malformed">llm_malformed</option>
              <option value="tool_error">tool_error</option>
              <option value="provider_down">provider_down</option>
            </select>
          </label>
          {faultMode === "tool_error" ? (
            <label className="field">
              <span>Tool name</span>
              <input value={toolName} onChange={(event) => setToolName(event.target.value)} />
            </label>
          ) : null}
          {faultMode === "llm_malformed" ? (
            <label className="field">
              <span>Next N responses</span>
              <input
                type="number"
                min={1}
                max={5}
                value={remaining}
                onChange={(event) => setRemaining(Number(event.target.value))}
              />
            </label>
          ) : null}
          <div className="row">
            <button type="submit">Apply fault</button>
            <button type="button" onClick={() => void applyFault("off")}>
              Turn off
            </button>
          </div>
          {faultNote ? <p>{faultNote}</p> : null}
        </form>
      ) : null}
    </div>
  );
}

export function App() {
  const [token, setToken] = useState(loadToken);
  const [view, setView] = useState<View>("cases");
  const [caseId, setCaseId] = useState<string | null>(null);
  const [whoami, setWhoami] = useState<Whoami | null>(null);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [tickNote, setTickNote] = useState("");
  const [ticking, setTicking] = useState(false);
  const [unread, setUnread] = useState(0);
  const [notesReload, setNotesReload] = useState(0);
  const seeded = USERS.find((user) => user.token === token) ?? USERS[0];
  const role = whoami?.role ?? seeded.role;
  const name = whoami?.name ?? seeded.name;

  const onError = useCallback((error: unknown) => {
    setBanner(errorDetail(error));
  }, []);
  const onClearError = useCallback(() => setBanner(null), []);
  const onSelect = useCallback((id: string | null) => setCaseId(id), []);
  const openCase = useCallback((id: string) => {
    setCaseId(id);
    setView("cases");
    setBanner(null);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem("casework.token", token);
    } catch {
      /* ignore */
    }
    setCaseId(null);
    setBanner(null);
    setTickNote("");
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    setWhoami(null);
    api
      .whoami(token)
      .then((user) => {
        if (!cancelled) setWhoami(user);
      })
      .catch((error: unknown) => {
        if (!cancelled) setBanner(errorDetail(error));
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const refreshMetrics = useCallback(() => {
    if (!whoami || !isStaff(whoami.role)) {
      setMetrics(null);
      return;
    }
    api
      .metrics(token)
      .then((next) => setMetrics(next))
      .catch(() => setMetrics(null));
  }, [token, whoami]);

  useEffect(() => {
    refreshMetrics();
  }, [refreshMetrics]);

  useEffect(() => {
    let cancelled = false;
    api
      .notifications(token)
      .then((rows) => {
        if (!cancelled) setUnread(rows.filter((row) => !row.read).length);
      })
      .catch(() => {
        if (!cancelled) setUnread(0);
      });
    return () => {
      cancelled = true;
    };
  }, [token, notesReload]);

  async function tickFollowups() {
    setTicking(true);
    setBanner(null);
    try {
      const result = await api.tickFollowups(token, 0);
      setTickNote(
        `Follow-up scan: ${result.notifications_created} notifications, ${result.reopened} reopened, ${result.confirmations} confirmations.`,
      );
      setNotesReload((value) => value + 1);
    } catch (error) {
      setBanner(errorDetail(error));
    } finally {
      setTicking(false);
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <p className="wordmark">Casework</p>
          <p className="brand-tag">Autonomous product and engineering intake</p>
          <p className="who">
            {name}
            <span className="role">{role}</span>
          </p>
        </div>
        <div className="top-tools">
          {metrics ? (
            <p className="metrics-chip">
              {(metrics.tokens_in + metrics.tokens_out).toLocaleString()} tokens
              <span>{formatUsd(metrics.cost_usd)}</span>
            </p>
          ) : null}
          {whoami && isStaff(whoami.role) ? (
            <button type="button" className="ghost" disabled={ticking} onClick={() => void tickFollowups()}>
              {ticking ? "Scanning" : "Run follow-ups"}
            </button>
          ) : null}
          <label className="role-switch">
            Role
            <select value={token} onChange={(event) => setToken(event.target.value)}>
              {USERS.map((user) => (
                <option key={user.token} value={user.token}>
                  {user.name} ({user.role})
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>
      <nav className="views" aria-label="Views">
        {VIEWS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="view-btn"
            aria-current={view === item.id ? "page" : undefined}
            onClick={() => setView(item.id)}
          >
            {item.label}
            {item.id === "notifications" && unread > 0 ? <span className="badge">{unread}</span> : null}
          </button>
        ))}
      </nav>
      <div className="busy-bar" data-active={ticking ? "true" : "false"} aria-hidden="true" />
      {banner ? (
        <p className="banner" role="alert">
          {banner}
          <button type="button" className="text-btn" onClick={() => setBanner(null)}>
            Dismiss
          </button>
        </p>
      ) : null}
      {tickNote ? <p className="note">{tickNote}</p> : null}
      {view === "cases" ? (
        <CasesView
          key={token}
          token={token}
          role={role}
          caseId={caseId}
          onSelect={onSelect}
          onError={onError}
          onClearError={onClearError}
          onActivity={refreshMetrics}
        />
      ) : view === "approvals" ? (
        <ApprovalsView
          key={token}
          token={token}
          role={role}
          onError={onError}
          onClearError={onClearError}
          onActivity={refreshMetrics}
          onOpenCase={openCase}
        />
      ) : view === "tickets" ? (
        <TicketsView
          key={token}
          token={token}
          role={role}
          onError={onError}
          onClearError={onClearError}
          onActivity={refreshMetrics}
          onOpenCase={openCase}
        />
      ) : view === "audit" ? (
        <AuditView key={token} token={token} initialCaseId={caseId} onError={onError} />
      ) : view === "notifications" ? (
        <NotificationsView
          key={`${token}-${notesReload}`}
          token={token}
          onError={onError}
          onOpenCase={openCase}
          onChanged={() => setNotesReload((value) => value + 1)}
        />
      ) : (
        <MetricsView key={token} token={token} role={role} onError={onError} />
      )}
    </div>
  );
}
