import { base } from "./api";
import type { Turn } from "./types";

type Update =
  | { type: "status" | "error"; message: string }
  | { type: "text"; text: string }
  | { type: "heartbeat" }
  | { type: "complete"; turn: Turn };

// A POST stream keeps the prompt and optional key out of URLs and avoids
// EventSource automatically resubmitting a billable question on disconnect.
export async function investigate(
  path: string,
  options: RequestInit,
  update: (event: Update) => void,
): Promise<Turn> {
  const response = await fetch(`${base}/api/${path}`, {
    ...options,
    credentials: "include",
    cache: "no-store",
    headers: { ...options.headers, Accept: "text/event-stream" },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw Error(
      typeof body?.detail === "string"
        ? body.detail
        : `Investigator returned HTTP ${response.status}.`,
    );
  }
  if (response.headers.get("content-type")?.includes("application/json"))
    return response.json();
  if (!response.body) throw Error("The server did not open an answer stream.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const lines = (buffer + value).split("\n");
      buffer = lines.pop()!;
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const event: Update = JSON.parse(line.slice(5));
        if (event.type === "complete") return event.turn;
        if (event.type === "error") throw Error(event.message);
        update(event);
      }
    }
    throw Error(
      "The stream closed early. Reopen this finding to check saved answers before retrying.",
    );
  } finally {
    await reader.cancel().catch(() => {});
  }
}
