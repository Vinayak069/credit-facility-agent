import type { Run, RunSummary } from "./types";

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetch("/api/health").then((r) => json<{ ok: boolean; agent_available: boolean }>(r)),
  samples: () => fetch("/api/samples").then((r) => json<{ agreements: string[]; tapes: string[] }>(r)),
  runs: () => fetch("/api/runs").then((r) => json<RunSummary[]>(r)),
  run: (id: string) => fetch(`/api/runs/${id}`).then((r) => json<Run>(r)),
  agreement: (id: string) => fetch(`/api/runs/${id}/agreement`).then((r) => r.text()),
  create: (form: FormData) => fetch("/api/runs", { method: "POST", body: form }).then((r) => json<Run>(r)),
  review: (id: string, overrides: Record<string, unknown>, outstanding_advances?: number) =>
    fetch(`/api/runs/${id}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ overrides, outstanding_advances }),
    }).then((r) => json<Run>(r)),
};
