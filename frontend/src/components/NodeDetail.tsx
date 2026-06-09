import type { ToolCall } from "../types";

const TOOL_TYPE_LABEL: Record<string, string> = {
  file: "File", shell: "Shell", search: "Search", agent: "Agent",
  interaction: "Interaction",
  thinking: "Thinking", planning: "Planning", other: "Other",
};

interface Props {
  toolCall: ToolCall;
  onClose: () => void;
}

function JsonBlock({ value }: { value: string }) {
  let pretty = value;
  try { pretty = JSON.stringify(JSON.parse(value), null, 2); } catch {}
  return (
    <pre className="json-block">{pretty}</pre>
  );
}

export function NodeDetail({ toolCall: tc, onClose }: Props) {
  return (
    <div className="node-detail">
      <div className="detail-header">
        <span className={`tool-badge type-${tc.node_type !== "tool" ? tc.node_type : tc.tool_type}`}>
          {TOOL_TYPE_LABEL[tc.node_type !== "tool" ? tc.node_type : tc.tool_type]}
        </span>
        <strong>{tc.tool_name}</strong>
        <span className={`status-badge status-${tc.status}`}>{tc.status}</span>
        {tc.duration_ms != null && (
          <span className="duration">{tc.duration_ms}ms</span>
        )}
        <button className="close-btn" onClick={onClose}>✕</button>
      </div>

      <div className="detail-section">
        <div className="detail-label">Input</div>
        <JsonBlock value={tc.input_raw} />
      </div>

      {(tc.node_type === "tool" || tc.output_raw) && (
        <div className="detail-section">
          <div className="detail-label">Output</div>
          {tc.output_raw
            ? <JsonBlock value={tc.output_raw} />
            : <pre className="json-block output-block">(empty)</pre>
          }
        </div>
      )}
    </div>
  );
}
