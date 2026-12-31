export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function readResponse<T>(response: Response): Promise<T> {
  const text = await response.text();
  let payload: unknown;

  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }

  if (!response.ok) {
    const body = payload as { detail?: unknown } | undefined;
    const detail = body && typeof body === "object" ? body.detail : undefined;
    const message =
      typeof detail === "string"
        ? detail
        : response.status === 503
          ? "The Togetha service is temporarily unavailable."
          : `The request could not be completed (${response.status}).`;
    throw new ApiError(message, response.status);
  }

  return payload as T;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`/api${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  return readResponse<T>(response);
}

export async function authorizedRequest<T>(
  path: string,
  accessToken: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${accessToken}`);
  return apiRequest<T>(path, { ...init, headers });
}
