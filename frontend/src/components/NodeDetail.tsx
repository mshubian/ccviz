import type { ToolCall } from "../types";

const TOOL_TYPE_LABEL: Record<string, string> = {
  // LLM
  llm: "LLM", llm_call: "LLM", thinking: "LLM", planning: "LLM",
  // Tool sub-types (badge shows specific name)
  file_read: "Tool", file_write: "Tool", file_edit: "Tool",
  file_search: "Tool", shell: "Tool", search: "Tool",
  memory: "Tool", other: "Tool",
  // Top-level categories
  agent: "Agent", skill: "Skill", interaction: "Interaction",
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
  const typeKey = tc.node_type === "llm_call" ? "llm_call"
    : tc.node_type !== "tool" ? tc.node_type
    : tc.tool_type;

  // Parse llm_meta if present
  let llmMeta: Record<string, unknown> | null = null;
  if (tc.llm_meta) {
    try { llmMeta = JSON.parse(tc.llm_meta); } catch {}
  }

  return (
    <div className="node-detail">
      <div className="detail-header">
        <span className={`tool-badge type-${typeKey}`}>
          {TOOL_TYPE_LABEL[typeKey] ?? typeKey}
        </span>
        <strong>{tc.tool_name}</strong>
        {llmMeta && (
          <span className="llm-model">{String(llmMeta.model ?? "").split(".").pop()}</span>
        )}
        <span className={`status-badge status-${tc.status}`}>{tc.status}</span>
        <button className="close-btn" onClick={onClose}>✕</button>
      </div>

      <div className="detail-time-row">
        <span>🕐 {tc.started_at ? new Date(tc.started_at).toLocaleTimeString() : "—"}</span>
        <span>🕑 {tc.ended_at ? new Date(tc.ended_at).toLocaleTimeString() : "—"}</span>
        <span>⏱ {tc.duration_ms != null ? `${tc.duration_ms}ms` : "—"}</span>
      </div>

      {llmMeta && (
        <div className="detail-section llm-tokens">
          <div className="detail-label">Tokens</div>
          <div className="token-row">
            <span>In <strong>{String(llmMeta.tokens_in ?? 0)}</strong></span>
            <span>Out <strong>{String(llmMeta.tokens_out ?? 0)}</strong></span>
            <span>Total <strong>{Number(llmMeta.tokens_in ?? 0) + Number(llmMeta.tokens_out ?? 0)}</strong></span>
          </div>
        </div>
      )}

      <div className="detail-section">
        <div className="detail-label">{tc.node_type === "llm_call" ? "Reasoning" : "Input"}</div>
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
