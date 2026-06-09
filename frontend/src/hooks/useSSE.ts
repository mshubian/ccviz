import { useEffect, useRef } from "react";
import type { ToolCall } from "../types";

export function useSSE(
  sessionId: string | null,
  onToolCall: (tc: ToolCall) => void
) {
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!sessionId) return;

    esRef.current?.close();
    const es = new EventSource(`/api/sessions/${sessionId}/stream`);
    esRef.current = es;

    es.addEventListener("tool_call", (e) => {
      try {
        onToolCall(JSON.parse(e.data));
      } catch {}
    });

    return () => {
      es.close();
      esRef.current = null;
    };
  }, [sessionId]);
}
