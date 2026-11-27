import { useEffect, useState } from "react";

import { getHealth, type HealthResponse } from "./lib/api";

type Status =
  | { kind: "loading" }
  | { kind: "ok"; data: HealthResponse }
  | { kind: "error"; message: string };

export default function App() {
  const [status, setStatus] = useState<Status>({ kind: "loading" });

  useEffect(() => {
    getHealth()
      .then((data) => setStatus({ kind: "ok", data }))
      .catch((error: unknown) =>
        setStatus({
          kind: "error",
          message: error instanceof Error ? error.message : "Unknown error",
        }),
      );
  }, []);

  return (
    <main className="min-h-screen bg-stone-950 text-stone-100 flex items-center justify-center p-6">
      <div className="max-w-md w-full space-y-6 text-center">
        <h1 className="text-4xl font-serif tracking-wide text-amber-200">GameLore</h1>
        <p className="text-stone-400">An AI-powered Elden Ring knowledge base.</p>

        <div className="rounded-lg border border-stone-800 bg-stone-900 p-4 text-sm">
          {status.kind === "loading" && <p className="text-stone-400">Checking backend…</p>}
          {status.kind === "ok" && (
            <p className="text-emerald-400">
              Backend online: {status.data.service} v{status.data.version} (
              {status.data.environment})
            </p>
          )}
          {status.kind === "error" && (
            <p className="text-red-400">Backend unreachable: {status.message}</p>
          )}
        </div>
      </div>
    </main>
  );
}
