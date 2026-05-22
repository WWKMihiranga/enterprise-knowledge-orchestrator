import { fetchEventSource } from "@microsoft/fetch-event-source";
import type {
  ErrorEvent as AppErrorEvent,
  ProgressEvent,
  QueryResponse,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

/**
 * Fire-and-forget GET to /api/health. Used on page load to wake a sleeping
 * backend (Render free tier sleeps after 15 min idle).
 *
 * We give it a generous 30s timeout because a cold start can be that slow.
 * Returns true if the backend was reachable.
 */
export async function pingHealth(): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 30000);
  try {
    const resp = await fetch(`${API_BASE}/api/health`, { signal: ctrl.signal });
    return resp.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export interface StreamCallbacks {
  onProgress: (event: ProgressEvent) => void;
  onResult: (result: QueryResponse) => void;
  onError: (message: string) => void;
  onDone: () => void;
}

/**
 * Stream a query through the backend's SSE endpoint.
 * Uses @microsoft/fetch-event-source so we can send POST with a JSON body
 * (the native EventSource API only supports GET).
 *
 * Returns an AbortController so the caller can cancel mid-stream.
 */
export function streamQuery(
  query: string,
  callbacks: StreamCallbacks,
): AbortController {
  const ctrl = new AbortController();

  fetchEventSource(`${API_BASE}/api/query/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify({ query }),
    signal: ctrl.signal,

    // Don't refetch on visibility change - the stream is one-shot.
    openWhenHidden: true,

    onopen: async (response) => {
      if (response.ok) return;
      const text = await response.text().catch(() => "");
      throw new Error(
        `Backend returned ${response.status}: ${text || response.statusText}`,
      );
    },

    onmessage: (event) => {
      try {
        const data = event.data ? JSON.parse(event.data) : {};
        switch (event.event) {
          case "progress":
            callbacks.onProgress(data as ProgressEvent);
            break;
          case "result":
            callbacks.onResult(data as QueryResponse);
            break;
          case "error":
            callbacks.onError(
              (data as AppErrorEvent).message || "Unknown server error",
            );
            break;
          case "done":
            callbacks.onDone();
            ctrl.abort();
            break;
          default:
            // Unknown event type, ignore
            break;
        }
      } catch (e) {
        callbacks.onError(`Failed to parse event: ${e}`);
      }
    },

    onerror: (err) => {
      callbacks.onError(err instanceof Error ? err.message : String(err));
      // Throwing here stops fetchEventSource from auto-retrying
      throw err;
    },

    onclose: () => {
      // Server closed the stream. onDone may already have been called via the
      // "done" event; we call it again only if it wasn't.
      // (The component handles idempotency.)
    },
  }).catch((err) => {
    // fetchEventSource rejects when we throw from onerror. Already reported.
    if (!ctrl.signal.aborted) {
      callbacks.onError(err instanceof Error ? err.message : String(err));
    }
  });

  return ctrl;
}
