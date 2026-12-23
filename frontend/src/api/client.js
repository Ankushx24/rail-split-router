const RAW_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

export const COLD_START_HINT_MS = 3000;
export const REQUEST_TIMEOUT_MS = 45000;

const slowRequestListeners = new Set();
let activeSlowCount = 0;

function markSlowDelta(delta) {
  const prev = activeSlowCount > 0;
  activeSlowCount = Math.max(0, activeSlowCount + delta);
  const next = activeSlowCount > 0;
  if (prev !== next) {
    slowRequestListeners.forEach((listener) => listener(next));
  }
}

export function subscribeSlowRequests(listener) {
  slowRequestListeners.add(listener);
  listener(activeSlowCount > 0);
  return () => {
    slowRequestListeners.delete(listener);
  };
}

export class ApiError extends Error {
  constructor(message, { status = 0, isOffline = false, isTimeout = false, detail = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.isOffline = isOffline;
    this.isTimeout = isTimeout;
    this.detail = detail;
  }
}

async function requestJson(path, params = null, signal = undefined, options = {}) {
  const { slowAfterMs = COLD_START_HINT_MS, timeoutMs = REQUEST_TIMEOUT_MS } = options;
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const fullPath = `${API_BASE_URL}${normalizedPath}`;
  const url = /^https?:\/\//i.test(fullPath)
    ? new URL(fullPath)
    : new URL(fullPath, window.location.origin);
  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    });
  }

  const controller = new AbortController();
  let timedOut = false;
  let markedSlow = false;

  const onCallerAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }
    signal.addEventListener("abort", onCallerAbort, { once: true });
  }

  const slowTimer = setTimeout(() => {
    markedSlow = true;
    markSlowDelta(1);
  }, slowAfterMs);

  const timeoutTimer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  let response;
  try {
    response = await fetch(url.toString(), {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
  } catch (err) {
    if (timedOut) {
      throw new ApiError(
        `API request timed out after ${Math.round(timeoutMs / 1000)}s while waiting for ${API_BASE_URL}. If the backend is waking up from a free-tier sleep, please retry in a moment.`,
        { status: 0, isOffline: true, isTimeout: true }
      );
    }
    if (err && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError(
      `Cannot reach the Rail Split Router API at ${API_BASE_URL}. On a free-tier host the service may still be starting up; if running locally, start FastAPI inside WSL with: uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`,
      { status: 0, isOffline: true }
    );
  } finally {
    clearTimeout(slowTimer);
    clearTimeout(timeoutTimer);
    if (markedSlow) {
      markSlowDelta(-1);
    }
    if (signal) {
      signal.removeEventListener("abort", onCallerAbort);
    }
  }

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const detail =
      (payload && (payload.detail || payload.message)) ||
      `Request failed with status ${response.status}`;
    throw new ApiError(typeof detail === "string" ? detail : JSON.stringify(detail), {
      status: response.status,
      isOffline: false,
      detail,
    });
  }

  return payload;
}

export function getHealth(signal) {
  return requestJson("/health", null, signal);
}

export function getCorridorOverview(signal) {
  return requestJson("/corridor/overview", null, signal);
}

export function getStations(q = "", signal) {
  return requestJson("/stations", q ? { q } : null, signal);
}

export function searchRoutes(params, signal) {
  return requestJson(
    "/routes/search",
    {
      source: params.source,
      dest: params.dest,
      date: params.date,
      travel_class: params.travelClass,
      season: params.season,
      min_layover_min: params.minLayoverMin,
      max_layover_min: params.maxLayoverMin,
      avoid_night_switch: params.avoidNightSwitch,
      senior_friendly: params.seniorFriendly,
      confirmed_only: params.confirmedOnly,
      sort_by: params.sortBy,
      limit: params.limit ?? 25,
    },
    signal
  );
}

export function simulateDelay(params, signal) {
  return requestJson(
    "/routes/simulate",
    {
      train_no: params.trainNo,
      season: params.season,
      layover_min: params.layoverMin,
      trials: params.trials ?? 2000,
      seed: params.seed ?? 42,
    },
    signal
  );
}
