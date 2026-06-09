export interface Session {
  id: string;
  project_path: string;
  started_at: number;
  last_active_at: number;
  status: "active" | "ended";
  turn_count: number;
  tool_call_count: number;
}

export interface Turn {
  id: number;
  session_id: string;
  seq: number;
  user_message_summary: string;
  started_at: number;
  tool_call_count: number;
}

export interface ToolCall {
  id: number;
  session_id: string;
  turn_id: number;
  seq: number;
  tool_name: string;
  tool_type: "file_read" | "file_write" | "file_edit" | "file_search"
           | "shell" | "search" | "agent" | "interaction"
           | "memory" | "skill" | "llm" | "other";
  node_type: "tool" | "llm_call" | "thinking" | "planning";
  llm_meta: string | null;
  input_summary: string;
  input_raw: string;
  output_summary: string;
  output_raw: string;
  status: "pending" | "running" | "done" | "error";
  started_at: number;
  ended_at: number | null;
  duration_ms: number | null;
  parent_tool_call_id: number | null;
  parallel_group_id: string | null;
}
