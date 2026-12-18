const API_ROOT = `${import.meta.env.VITE_API_BASE_URL || ""}/api`;

export async function apiRequest(path, options = {}) {
  const { headers: extraHeaders, ...requestOptions } = options;
  const response = await fetch(`${API_ROOT}${path}`, {
    ...requestOptions,
    credentials: "include",
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(extraHeaders || {}),
    },
  });
  if (!response.ok) {
    let message = "The request could not be completed.";
    try {
      const body = await response.json();
      const detail = body.detail;
      message = typeof detail === "string" ? detail : detail?.message || message;
    } catch {
      // Keep non-JSON server responses out of the interface.
    }
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return null;
  return response.json();
}
