import { useState, useEffect, useCallback } from "react";
import type { Session, Turn, ToolCall } from "./types";
import { SessionList } from "./components/SessionList";
import { TurnList } from "./components/TurnList";
import { WorkflowGraph } from "./components/WorkflowGraph";
import { NodeDetail } from "./components/NodeDetail";
import { useSSE } from "./hooks/useSSE";

const API = "/api";

async function fetchJSON<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
}

export default function App() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [selectedSession, setSelectedSession] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [selectedTurn, setSelectedTurn] = useState<number | null>(null);
  const [toolCalls, setToolCalls] = useState<ToolCall[]>([]);
  const [selectedTC, setSelectedTC] = useState<ToolCall | null>(null);

  // Poll sessions every 5s
  useEffect(() => {
    const load = () =>
      fetchJSON<Session[]>(`${API}/sessions`).then(setSessions).catch(() => {});
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  // Load turns when session changes
  useEffect(() => {
    if (!selectedSession) return;
    setTurns([]);
    setSelectedTurn(null);
    setToolCalls([]);
    fetchJSON<Turn[]>(`${API}/sessions/${selectedSession}/turns`).then(setTurns);
  }, [selectedSession]);

  // Load tool_calls when turn changes
  useEffect(() => {
    if (!selectedTurn) return;
    setToolCalls([]);
    fetchJSON<ToolCall[]>(`${API}/turns/${selectedTurn}/tool_calls`).then(setToolCalls);
  }, [selectedTurn]);

  // SSE: append new tool_calls for the active session
  const handleNewTC = useCallback((tc: ToolCall) => {
    setTurns((prev) => {
      if (prev.some((t) => t.id === tc.turn_id)) return prev;
      fetchJSON<Turn[]>(`${API}/sessions/${tc.session_id}/turns`).then(setTurns);
      return prev;
    });
    setSelectedTurn((curTurn) => {
      if (curTurn === tc.turn_id) {
        setToolCalls((prev) => {
          const exists = prev.findIndex((x) => x.id === tc.id);
          if (exists >= 0) {
            const next = [...prev];
            next[exists] = tc;
            return next;
          }
          return [...prev, tc];
        });
      }
      return curTurn;
    });
  }, []);

  useSSE(selectedSession, handleNewTC);

  // ── Turn navigation helpers ───────────────────────────────────────────────
  const currentTurnIndex = turns.findIndex((t) => t.id === selectedTurn);

  const selectTurnByIndex = useCallback((idx: number) => {
    if (idx < 0 || idx >= turns.length) return;
    setSelectedTurn(turns[idx].id);
    setSelectedTC(null);
  }, [turns]);

  // Keyboard: ← → to switch turns
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key === "ArrowLeft")  selectTurnByIndex(currentTurnIndex - 1);
      if (e.key === "ArrowRight") selectTurnByIndex(currentTurnIndex + 1);
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [currentTurnIndex, selectTurnByIndex]);

  return (
    <div className="app">
      <header className="topbar">
        <span className="logo">ccviz</span>
        <span className="subtitle">Claude Code workflow visualizer</span>
        {selectedTurn && turns.length > 1 && (
          <div className="turn-nav">
            <button
              className="nav-btn"
              disabled={currentTurnIndex <= 0}
              onClick={() => selectTurnByIndex(currentTurnIndex - 1)}
              title="Previous turn (←)"
            >←</button>
            <span className="turn-nav-label">
              Turn {currentTurnIndex + 1} / {turns.length}
            </span>
            <button
              className="nav-btn"
              disabled={currentTurnIndex >= turns.length - 1}
              onClick={() => selectTurnByIndex(currentTurnIndex + 1)}
              title="Next turn (→)"
            >→</button>
          </div>
        )}
      </header>

      <div className="main">
        <SessionList
          sessions={sessions}
          selected={selectedSession}
          onSelect={(id) => { setSelectedSession(id); setSelectedTC(null); }}
        />

        {selectedSession && (
          <TurnList
            turns={turns}
            selected={selectedTurn}
            onSelect={(id) => { setSelectedTurn(id); setSelectedTC(null); }}
          />
        )}

        <div className="graph-area">
          <WorkflowGraph toolCalls={toolCalls} onNodeClick={setSelectedTC} />
          {selectedTC && (
            <NodeDetail toolCall={selectedTC} onClose={() => setSelectedTC(null)} />
          )}
        </div>
      </div>
    </div>
  );
}
