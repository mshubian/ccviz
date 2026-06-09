import type { Session } from "../types";

const fmt = (ms: number) =>
  new Date(ms).toLocaleString(undefined, {
    month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit",
  });

const shortPath = (p: string) => p.replace(/^.*\/([^/]+)$/, "$1") || p;

interface Props {
  sessions: Session[];
  selected: string | null;
  onSelect: (id: string) => void;
}

export function SessionList({ sessions, selected, onSelect }: Props) {
  return (
    <aside className="sidebar">
      <div className="sidebar-header">Sessions</div>
      {sessions.length === 0 && (
        <div className="empty-hint">No sessions yet.<br />Run Claude Code to get started.</div>
      )}
      {sessions.map((s) => (
        <div
          key={s.id}
          className={`session-item ${selected === s.id ? "selected" : ""}`}
          onClick={() => onSelect(s.id)}
        >
          <div className="session-name">
            {shortPath(s.project_path) || s.id.slice(0, 8)}
            {s.status === "active" && <span className="live-dot" />}
          </div>
          <div className="session-meta">
            {fmt(s.last_active_at)} · {s.tool_call_count} calls
          </div>
        </div>
      ))}
    </aside>
  );
}
