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

const TYPE_COLOR: Record<string, { bg: string; border: string; text: string }> = {
  file:        { bg: "#1c3a5e", border: "#3b82f6", text: "#93c5fd" },
  shell:       { bg: "#3a1c0e", border: "#f97316", text: "#fdba74" },
  search:      { bg: "#1a3a1c", border: "#22c55e", text: "#86efac" },
  agent:       { bg: "#2d1c4a", border: "#a855f7", text: "#d8b4fe" },
  interaction: { bg: "#3a1a1a", border: "#ef4444", text: "#fca5a5" },
  thinking:    { bg: "#1a1a2e", border: "#6366f1", text: "#a5b4fc" },
  planning:    { bg: "#2a1f0e", border: "#eab308", text: "#fde047" },
  other:       { bg: "#1e2330", border: "#6b7280", text: "#9ca3af" },
};

const STATUS_ICON: Record<string, string> = {
  running: "⟳", done: "✓", error: "✗", pending: "…",
};
const NODE_TYPE_ICON: Record<string, string> = {
  thinking: "💭", planning: "📝",
};
const TOOL_ICON: Record<string, string> = {
  AskUserQuestion: "❓",
  EnterPlanMode: "📐", ExitPlanMode: "📐",
  TodoWrite: "☑", TodoRead: "☑",
};

// ── Custom node ───────────────────────────────────────────────────────────────

function ToolNode({ data }: { data: Record<string, unknown> }) {
  const tc = data.toolCall as ToolCall;
  const dimmed = data.dimmed as boolean;
  const colorKey = tc.node_type !== "tool" ? tc.node_type : tc.tool_type;
  const colors = TYPE_COLOR[colorKey] ?? TYPE_COLOR.other;
  const isPulse = tc.status === "running";
  const icon = NODE_TYPE_ICON[tc.node_type] ?? TOOL_ICON[tc.tool_name] ?? STATUS_ICON[tc.status] ?? "•";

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
      title={`${tc.tool_name} · ${tc.duration_ms != null ? tc.duration_ms + "ms" : tc.status}`}
    >
      <Handle type="target" position={Position.Left} style={{ opacity: 0 }} />
      <div className="tool-node-header" style={{ color: colors.text }}>
        <span className="tool-node-icon">{icon}</span>
        <span className="tool-node-name">{tc.tool_name}</span>
      </div>
      <div className="tool-node-summary">{tc.input_summary}</div>
      {tc.duration_ms != null && (
        <div className="tool-node-duration" style={{ color: colors.text }}>
          {tc.duration_ms}ms
        </div>
      )}
      <Handle type="source" position={Position.Right} style={{ opacity: 0 }} />
    </div>
  );
}

const nodeTypes = { toolNode: ToolNode };

// ── Layout ────────────────────────────────────────────────────────────────────

const NODE_W = 180;
const NODE_H = 72;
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
  { key: "file",        label: "File" },
  { key: "shell",       label: "Shell" },
  { key: "search",      label: "Search" },
  { key: "agent",       label: "Agent" },
  { key: "interaction", label: "Interact" },
  { key: "thinking",    label: "Thinking" },
  { key: "planning",    label: "Planning" },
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
        const typeKey = tc.node_type !== "tool" ? tc.node_type : tc.tool_type;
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
