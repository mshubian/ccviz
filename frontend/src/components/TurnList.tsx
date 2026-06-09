import type { Turn } from "../types";

const fmt = (ms: number) =>
  new Date(ms).toLocaleTimeString(undefined, {
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });

interface Props {
  turns: Turn[];
  selected: number | null;
  onSelect: (id: number) => void;
}

export function TurnList({ turns, selected, onSelect }: Props) {
  return (
    <aside className="sidebar turns-sidebar">
      <div className="sidebar-header">Turns</div>
      {turns.length === 0 && (
        <div className="empty-hint">No turns yet.</div>
      )}
      {turns.map((t) => (
        <div
          key={t.id}
          className={`turn-item ${selected === t.id ? "selected" : ""}`}
          onClick={() => onSelect(t.id)}
        >
          <div className="turn-summary">
            {t.user_message_summary || `Turn ${t.seq + 1}`}
          </div>
          <div className="turn-meta">
            {fmt(t.started_at)} · {t.tool_call_count} tools
          </div>
        </div>
      ))}
    </aside>
  );
}
