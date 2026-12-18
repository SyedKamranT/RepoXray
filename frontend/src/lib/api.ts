export const base = process.env.NEXT_PUBLIC_API_URL || "";
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(base + "/api/" + path, {
    cache: "no-store",
    credentials: "include",
    ...init,
  }).catch(() => {
    throw Error(
      "Cannot reach the audit server. Check your connection and try again.",
    );
  });
  const body = await response.json().catch(() => null);
  if (!response.ok || !body)
    throw Error(
      typeof body?.detail === "string"
        ? body.detail
        : `Audit service returned ${response.status}. Please retry.`,
    );
  return body;
}
export const number = (n: number) => n.toLocaleString("en-US");
export const compact = (n: number) =>
  Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(n);
export const money = (n: number) => `$${n.toFixed(n > 0 && n < 0.01 ? 5 : 2)}`;
export const pct = (n: number | null | undefined) =>
  n == null ? "—" : n + "%";
export const keyHeader = (key: string): Record<string, string> =>
  key.trim() ? { "X-SubQ-API-Key": key.trim() } : {};
let ephemeral = "";
export function memoryKey(value?: string) {
  if (value !== undefined) ephemeral = value;
  return ephemeral;
}
