import { useCallback, useEffect, useRef, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  useReactFlow,
  ReactFlowProvider,
  type Node,
  type Edge,
  Position,
  Handle,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { ToolCall } from "../types";

// ── Colors & icons ────────────────────────────────────────────────────────────

// ── 5 node categories ────────────────────────────────────────────────────────
// LLM · Tool · Agent · Skill · Interaction
// (thinking/planning are internal LLM sub-types, shown via LLM Call node)

const C = {
  llm:         { bg: "#0e2a2a", border: "#06b6d4", text: "#67e8f9" }, // cyan
  tool:        { bg: "#1c3452", border: "#3b82f6", text: "#93c5fd" }, // blue
  agent:       { bg: "#2d1c4a", border: "#a855f7", text: "#d8b4fe" }, // purple
  skill:       { bg: "#1a2e1a", border: "#4ade80", text: "#bbf7d0" }, // green
  interaction: { bg: "#3a1a1a", border: "#ef4444", text: "#fca5a5" }, // red
  meta:        { bg: "#1a1a2e", border: "#6366f1", text: "#a5b4fc" }, // indigo (thinking/planning)
};

const TYPE_COLOR: Record<string, { bg: string; border: string; text: string }> = {
  // LLM
  llm: C.llm, llm_call: C.llm, thinking: C.meta, planning: C.meta,
  // Tool (all tool sub-types share one color, icon differentiates)
  file_read: C.tool, file_write: C.tool, file_edit: C.tool, file_search: C.tool,
  shell: C.tool, search: C.tool, memory: C.tool, other: C.tool,
  // Agent
  agent: C.agent,
  // Skill
  skill: C.skill,
  // Interaction
  interaction: C.interaction,
};

const STATUS_ICON: Record<string, string> = {
  running: "⟳", done: "✓", error: "✗", pending: "…",
};
const NODE_TYPE_ICON: Record<string, string> = {
  thinking: "💭", planning: "📝",
};
// Per-tool icons (tool_name → icon)
const TOOL_ICON: Record<string, string> = {
  "LLM Call":       "🤖",
  Read:             "📖",
  Write:            "💾",
  Edit:             "🔄",
  NotebookEdit:     "🔄",
  Bash:             "🖥️",
  Glob:             "🔎",
  Grep:             "🔍",
  Ls:               "🗂️",
  WebSearch:        "🌐",
  WebFetch:         "🌐",
  Agent:            "🤖",
  Task:             "🤖",
  AskUserQuestion:  "❓",
  EnterPlanMode:    "📐",
  ExitPlanMode:     "📐",
  TodoWrite:        "📋",
  TodoRead:         "📋",
  MemoryWrite:      "💾",
  MemoryRead:       "💾",
  Skill:            "🏷️",
};

// ── Custom node ───────────────────────────────────────────────────────────────

function fmtTime(ms: number) {
  return new Date(ms).toLocaleTimeString(undefined, {
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

function ToolNode({ data }: { data: Record<string, unknown> }) {
  const tc = data.toolCall as ToolCall;
  const dimmed = data.dimmed as boolean;
  const colorKey = tc.node_type === "llm_call" ? "llm_call"
    : tc.node_type !== "tool" ? tc.node_type
    : tc.tool_type;
  const colors = TYPE_COLOR[colorKey] ?? TYPE_COLOR.other;
  const isPulse = tc.status === "running";
  const icon = NODE_TYPE_ICON[tc.node_type] ?? TOOL_ICON[tc.tool_name] ?? STATUS_ICON[tc.status] ?? "•";

  const timeLabel = tc.started_at
    ? tc.duration_ms != null
      ? `${fmtTime(tc.started_at)} · ${tc.duration_ms}ms`
      : fmtTime(tc.started_at)
    : "";

  return (
    <div
      className={`tool-node ${isPulse ? "pulse" : ""}`}
      style={{
        background: colors.bg,
        borderColor: colors.border,
        opacity: dimmed ? 0.25 : 1,
        transition: "opacity 0.15s",
      }}
      onClick={data.onClick as () => void}
      title={`${tc.tool_name}\nStart: ${tc.started_at ? fmtTime(tc.started_at) : "—"}${tc.ended_at ? `\nEnd: ${fmtTime(tc.ended_at)}` : ""}${tc.duration_ms != null ? `\nDuration: ${tc.duration_ms}ms` : ""}`}
    >
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      <div className="tool-node-header" style={{ color: colors.text }}>
        <span className="tool-node-icon">{icon}</span>
        <span className="tool-node-name">{tc.tool_name}</span>
      </div>
      <div className="tool-node-summary">{tc.input_summary}</div>
      {timeLabel && (
        <div className="tool-node-time" style={{ color: colors.text }}>
          {timeLabel}
        </div>
      )}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
}

const nodeTypes = { toolNode: ToolNode };

// ── Layout ────────────────────────────────────────────────────────────────────

const NODE_W = 190;
const NODE_H = 82;
const V_GAP = 20;
const COL_GAP = 60;

function buildLayout(toolCalls: ToolCall[]): { nodes: Node[]; edges: Edge[] } {
  const nodes: Node[] = [];
  const edges: Edge[] = [];

  const topLevel = toolCalls.filter((tc) => !tc.parent_tool_call_id);
  const byParent = new Map<number, ToolCall[]>();
  for (const tc of toolCalls) {
    if (tc.parent_tool_call_id) {
      const arr = byParent.get(tc.parent_tool_call_id) ?? [];
      arr.push(tc);
      byParent.set(tc.parent_tool_call_id, arr);
    }
  }

  type Column = { groupId: string | null; items: ToolCall[] };
  const columns: Column[] = [];
  for (const tc of topLevel) {
    const gid = tc.parallel_group_id ?? null;
    const last = columns[columns.length - 1];
    if (gid && last && last.groupId === gid) {
      last.items.push(tc);
    } else {
      columns.push({ groupId: gid, items: [tc] });
    }
  }

  let curX = 0;
  const colNodeIds: string[][] = [];

  for (const col of columns) {
    const ids: string[] = [];
    const colHeight = col.items.length * NODE_H + (col.items.length - 1) * V_GAP;
    // vertically center parallel columns
    let y = col.items.length > 1 ? -colHeight / 2 + NODE_H / 2 : 0;

    for (const tc of col.items) {
      const id = String(tc.id);
      ids.push(id);
      nodes.push({
        id,
        type: "toolNode",
        position: { x: curX, y },
        data: { toolCall: tc },
        style: { width: NODE_W, height: NODE_H },
      });
      y += NODE_H + V_GAP;

      const children = byParent.get(tc.id);
      if (children?.length) {
        let cy = NODE_H + COL_GAP;
        for (const child of children) {
          const cid = String(child.id);
          nodes.push({
            id: cid,
            type: "toolNode",
            position: { x: curX, y: cy },
            data: { toolCall: child },
            style: { width: NODE_W, height: NODE_H },
          });
          edges.push({
            id: `e-${id}-${cid}`,
            source: id, target: cid,
            style: { stroke: "#4b5563", strokeDasharray: "4 2" },
          });
          cy += NODE_H + V_GAP;
        }
      }
    }

    colNodeIds.push(ids);
    curX += NODE_W + COL_GAP;
  }

  for (let i = 0; i < colNodeIds.length - 1; i++) {
    for (const src of colNodeIds[i]) {
      for (const dst of colNodeIds[i + 1]) {
        edges.push({
          id: `e-${src}-${dst}`,
          source: src, target: dst,
          style: { stroke: "#374151" },
        });
      }
    }
  }

  return { nodes, edges };
}

// ── Filter bar ────────────────────────────────────────────────────────────────

const FILTER_TYPES = [
  { key: "all",         label: "All" },
  { key: "llm",         label: "🤖 LLM" },
  { key: "tool",        label: "🔧 Tool" },
  { key: "agent",       label: "🤖 Agent" },
  { key: "skill",       label: "🏷️ Skill" },
  { key: "interaction", label: "❓ Interaction" },
];

interface FilterBarProps {
  filter: string;
  search: string;
  onFilter: (f: string) => void;
  onSearch: (s: string) => void;
}

function FilterBar({ filter, search, onFilter, onSearch }: FilterBarProps) {
  return (
    <div className="filter-bar">
      <input
        className="search-input"
        placeholder="Search nodes…"
        value={search}
        onChange={(e) => onSearch(e.target.value)}
      />
      <div className="filter-chips">
        {FILTER_TYPES.map((ft) => (
          <button
            key={ft.key}
            className={`chip ${filter === ft.key ? "active" : ""}`}
            onClick={() => onFilter(ft.key)}
          >
            {ft.label}
          </button>
        ))}
      </div>
    </div>
  );
}

// ── Inner graph (needs ReactFlow context) ─────────────────────────────────────

interface InnerProps {
  toolCalls: ToolCall[];
  filter: string;
  search: string;
  onNodeClick: (tc: ToolCall) => void;
}

function InnerGraph({ toolCalls, filter, search, onNodeClick }: InnerProps) {
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const { fitView } = useReactFlow();
  const prevLen = useRef(0);

  // Compute which node ids match the filter/search
  const matchedIds = new Set<string>(
    toolCalls
      .filter((tc) => {
        const rawKey = tc.node_type === "llm_call" ? "llm"
          : tc.node_type !== "tool" ? tc.node_type
          : tc.tool_type;
        // collapse all tool sub-types → "tool" for filter
        const TOOL_TYPES = new Set(["file_read","file_write","file_edit","file_search","shell","search","memory","other"]);
        const typeKey = TOOL_TYPES.has(rawKey) ? "tool" : rawKey;
        const typeOk = filter === "all" || typeKey === filter;
        const searchOk =
          !search ||
          tc.tool_name.toLowerCase().includes(search.toLowerCase()) ||
          tc.input_summary.toLowerCase().includes(search.toLowerCase());
        return typeOk && searchOk;
      })
      .map((tc) => String(tc.id))
  );

  useEffect(() => {
    const { nodes: n, edges: e } = buildLayout(toolCalls);
    const withData = n.map((node) => {
      const tc = (node.data as { toolCall: ToolCall }).toolCall;
      return {
        ...node,
        data: {
          ...node.data,
          dimmed: (filter !== "all" || search) ? !matchedIds.has(node.id) : false,
          onClick: () => onNodeClick(tc),
        },
      };
    });
    setNodes(withData);
    setEdges(e);

    // fitView on first load or when new nodes arrive
    if (toolCalls.length !== prevLen.current) {
      prevLen.current = toolCalls.length;
      setTimeout(() => fitView({ padding: 0.15, duration: 300 }), 50);
    }
  }, [toolCalls, filter, search]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={nodeTypes}
      fitView
      fitViewOptions={{ padding: 0.15 }}
      proOptions={{ hideAttribution: true }}
    >
      <Background color="#1f2937" gap={20} />
      <Controls />
      <MiniMap
        nodeColor={(n) => {
          const tc = (n.data as { toolCall: ToolCall }).toolCall;
          const key = tc?.node_type !== "tool" ? tc?.node_type : tc?.tool_type;
          return TYPE_COLOR[key]?.border ?? "#6b7280";
        }}
        style={{ background: "#111827" }}
      />
    </ReactFlow>
  );
}

// ── Public component (wraps provider) ─────────────────────────────────────────

interface Props {
  toolCalls: ToolCall[];
  onNodeClick: (tc: ToolCall) => void;
}

export function WorkflowGraph({ toolCalls, onNodeClick }: Props) {
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");

  if (toolCalls.length === 0) {
    return <div className="graph-empty">Select a turn to see the workflow.</div>;
  }

  return (
    <div className="graph-container">
      <FilterBar
        filter={filter}
        search={search}
        onFilter={setFilter}
        onSearch={setSearch}
      />
      <div className="graph-canvas">
        <ReactFlowProvider>
          <InnerGraph
            toolCalls={toolCalls}
            filter={filter}
            search={search}
            onNodeClick={onNodeClick}
          />
        </ReactFlowProvider>
      </div>
    </div>
  );
}
