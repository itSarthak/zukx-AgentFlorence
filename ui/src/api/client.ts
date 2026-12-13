/** The same commands the Python client sends. Every change carries the required header. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly correlationId: string,
  ) {
    super(message);
  }
}

export async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const change = method !== "GET";
  const response = await fetch(path, {
    method,
    headers: change
      ? { "Content-Type": "application/json", "X-AgentFlorence-Client": "web" }
      : {},
    body: change ? JSON.stringify(body ?? {}) : undefined,
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      problem.code ?? "http_error",
      problem.message ?? response.statusText,
      problem.correlation_id ?? "",
    );
  }
  return (await response.json()) as T;
}
