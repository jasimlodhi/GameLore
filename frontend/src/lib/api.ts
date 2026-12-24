// Single place for talking to the GameLore backend.
//
// In development VITE_API_BASE_URL is empty, so requests go to "/api/..." on
// the Vite dev server, which proxies them to FastAPI (see vite.config.ts).
// In production it will point at the deployed API on AWS.
//
// Only non-secret values may use the VITE_ prefix: everything with that
// prefix is bundled into JavaScript that anyone can read.

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });

  if (!response.ok) {
    throw new ApiError(response.status, `Request to ${path} failed (${response.status})`);
  }
  return (await response.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/api/health");
}
