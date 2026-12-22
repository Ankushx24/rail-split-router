const RAW_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, { status = 0, isOffline = false, detail = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.isOffline = isOffline;
    this.detail = detail;
  }
}

async function requestJson(path, params = null, signal = undefined) {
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

  let response;
  try {
    response = await fetch(url.toString(), {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    });
  } catch (err) {
    if (err && err.name === "AbortError") {
      throw err;
    }
    throw new ApiError(
      `Cannot reach the Rail Split Router API at ${API_BASE_URL}. Start FastAPI inside WSL with: uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`,
      { status: 0, isOffline: true }
    );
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
