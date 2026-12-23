export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export function isAbortError(error) {
  return error?.name === "AbortError";
}

/**
 * Coordinates sequential async requests so starting a new run or cancelling
 * aborts any in-flight fetch and prevents stale responses from updating state.
 */
export function createLatestRequestController() {
  let latestRequestId = 0;
  let activeController = null;

  return {
    begin() {
      if (activeController) {
        activeController.abort();
      }
      latestRequestId += 1;
      const requestId = latestRequestId;
      const controller = new AbortController();
      activeController = controller;

      return {
        requestId,
        signal: controller.signal,
        isCurrent() {
          return requestId === latestRequestId && !controller.signal.aborted;
        },
        finish() {
          if (activeController === controller) {
            activeController = null;
          }
        },
      };
    },

    cancel() {
      latestRequestId += 1;
      if (activeController) {
        activeController.abort();
        activeController = null;
      }
    },

    get currentId() {
      return latestRequestId;
    },
  };
}

let authHandlers = { getToken: async () => null, onUnauthorized: () => {} };

/** Lets the auth layer supply the bearer token and react to a 401. */
export function setAuthHandlers(handlers) {
  authHandlers = { ...authHandlers, ...handlers };
}

async function authFetch(url, init = {}) {
  const token = await authHandlers.getToken();
  const headers = new Headers(init.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(url, { ...init, headers });
  if (response.status === 401) authHandlers.onUnauthorized();
  return response;
}

async function parseErrorDetail(response, fallbackMessage) {
  try {
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      const payload = await response.json();
      if (payload?.detail) return `${fallbackMessage}: ${payload.detail}`;
    }
  } catch {
    // Ignore parse errors and use fallback message
  }
  return fallbackMessage;
}

async function createHttpError(response, fallbackMessage) {
  const err = new Error(await parseErrorDetail(response, fallbackMessage));
  err.status = response.status;
  return err;
}

export async function verifyCertificate(file, docType = "sslc", { signal } = {}) {
  const formData = new FormData();
  formData.append("file", file);
  const endpoint = `${API_BASE_URL}/api/academic/${docType.toLowerCase()}`;
  const response = await authFetch(endpoint, {
    method: "POST",
    body: formData,
    signal,
  });
  if (!response.ok) {
    throw await createHttpError(response, `Failed (${response.status})`);
  }
  return response.json();
}

export async function downloadReport(results, { signal } = {}) {
  const endpoint = `${API_BASE_URL}/api/report`;
  const response = await authFetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(results),
    signal,
  });
  if (!response.ok) {
    throw await createHttpError(response, "Report generation failed");
  }
  return response.blob();
}

export async function fetchSystemHealth({ signal } = {}) {
  const endpoint = `${API_BASE_URL}/`;
  const mode = API_BASE_URL ? "direct" : "proxy";

  const response = await fetch(endpoint, {
    method: "GET",
    signal,
  });

  const contentType = response.headers.get("content-type") || "";
  if (!response.ok) {
    throw new Error(`Health check failed (${response.status})`);
  }
  if (!contentType.includes("application/json")) {
    return {
      online: false,
      mode,
      proxyHtmlDetected: true,
      data: null,
    };
  }

  const data = await response.json();
  return {
    online: data?.status === "ok",
    mode,
    proxyHtmlDetected: false,
    data,
  };
}

export async function createSimulationSession(docType = "sslc", { signal } = {}) {
  const response = await authFetch(`${API_BASE_URL}/api/simulation/scanner/sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ doc_type: docType.toLowerCase() }),
    signal,
  });
  if (!response.ok) {
    throw await createHttpError(
      response,
      `Simulation session failed (${response.status})`
    );
  }
  return response.json();
}

export async function runSimulationStep1(sessionId, { signal } = {}) {
  const response = await authFetch(
    `${API_BASE_URL}/api/simulation/scanner/sessions/${encodeURIComponent(sessionId)}/imaging/step-1`,
    { method: "POST", signal }
  );
  if (!response.ok) {
    throw await createHttpError(response, `Step 1 failed (${response.status})`);
  }
  return response.json();
}

export async function runSimulationStep2(sessionId, file, { signal } = {}) {
  const formData = new FormData();
  formData.append("file", file);
  const response = await authFetch(
    `${API_BASE_URL}/api/simulation/scanner/sessions/${encodeURIComponent(sessionId)}/imaging/step-2`,
    { method: "POST", body: formData, signal }
  );
  if (!response.ok) {
    throw await createHttpError(response, `Step 2 failed (${response.status})`);
  }
  return response.json();
}

export async function runSimulationStep3(sessionId, { signal } = {}) {
  const response = await authFetch(
    `${API_BASE_URL}/api/simulation/scanner/sessions/${encodeURIComponent(sessionId)}/imaging/step-3`,
    { method: "POST", signal }
  );
  if (!response.ok) {
    throw await createHttpError(response, `Step 3 failed (${response.status})`);
  }
  return response.json();
}

async function getJson(path, params, { signal } = {}) {
  const query = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") query.set(key, value);
  });
  const suffix = query.toString() ? `?${query}` : "";
  const response = await authFetch(`${API_BASE_URL}${path}${suffix}`, { signal });
  if (!response.ok) {
    throw await createHttpError(response, `Request failed (${response.status})`);
  }
  return response.json();
}

export const fetchMe = (options) => getJson("/api/me", null, options);
export const fetchMyHistory = (params, options) => getJson("/api/history", params, options);
export const fetchAdminHistory = (params, options) =>
  getJson("/api/admin/history", params, options);
export const fetchMySummary = (options) => getJson("/api/history/summary", null, options);
export const fetchAdminSummary = (options) => getJson("/api/admin/summary", null, options);
export const fetchAdminUsers = (options) => getJson("/api/admin/users", null, options);

export async function changeUserRole(userId, role, { signal } = {}) {
  const response = await authFetch(
    `${API_BASE_URL}/api/admin/users/${encodeURIComponent(userId)}/role`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role }),
      signal,
    }
  );
  if (!response.ok) {
    throw await createHttpError(response, `Role change failed (${response.status})`);
  }
  return response.json();
}

export async function deleteHistoryRecord(recordId, { signal } = {}) {
  const response = await authFetch(
    `${API_BASE_URL}/api/history/${encodeURIComponent(recordId)}`,
    {
      method: "DELETE",
      signal,
    }
  );
  if (!response.ok) {
    throw await createHttpError(response, `Delete failed (${response.status})`);
  }
  return response.json();
}

export async function clearMyHistory({ signal, allUsers, userId } = {}) {
  const query = new URLSearchParams();
  if (allUsers) query.set("all_users", "true");
  if (userId) query.set("user_id", userId);
  const suffix = query.toString() ? `?${query}` : "";
  const response = await authFetch(`${API_BASE_URL}/api/history${suffix}`, {
    method: "DELETE",
    signal,
  });
  if (!response.ok) {
    throw await createHttpError(response, `Clear history failed (${response.status})`);
  }
  return response.json();
}
