import { useState } from "react";

const USERS = [
  { name: "Riya Sen", role: "requester", token: "requester-token" },
  { name: "Arun Mehta", role: "pm", token: "pm-token" },
  { name: "Dev Shah", role: "engineer", token: "engineer-token" },
  { name: "Noor Khan", role: "admin", token: "admin-token" },
] as const;

type View = "cases" | "approvals" | "tickets" | "audit" | "notifications" | "metrics";

const VIEWS: { id: View; label: string }[] = [
  { id: "cases", label: "Cases" },
  { id: "approvals", label: "Approvals" },
  { id: "tickets", label: "Tickets" },
  { id: "audit", label: "Audit" },
  { id: "notifications", label: "Notifications" },
  { id: "metrics", label: "Metrics" },
];

export function App() {
  const [token, setToken] = useState<string>(USERS[0].token);
  const [view, setView] = useState<View>("cases");
  const user = USERS.find((item) => item.token === token) ?? USERS[0];

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <p className="wordmark">Casework</p>
          <p className="who">
            {user.name}
            <span className="role">{user.role}</span>
          </p>
        </div>
        <label className="role-switch">
          Role
          <select value={token} onChange={(event) => setToken(event.target.value)}>
            {USERS.map((item) => (
              <option key={item.token} value={item.token}>
                {item.name} ({item.role})
              </option>
            ))}
          </select>
        </label>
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
          </button>
        ))}
      </nav>
      <main className="stage">
        <p className="empty">The {view} view is not built yet.</p>
      </main>
    </div>
  );
}
