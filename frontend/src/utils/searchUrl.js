export const VALID_CLASSES = ["SL", "3A", "2A", "CC"];
export const VALID_SEASONS = ["normal", "fog"];
export const VALID_SORTS = ["recommended", "fastest", "cheapest", "safest"];

export const DEFAULT_SEARCH_PARAMS = {
  source: "NDLS",
  dest: "BGP",
  date: "2026-12-25",
  travelClass: "3A",
  season: "fog",
  sortBy: "recommended",
  avoidNightSwitch: false,
  seniorFriendly: false,
  confirmedOnly: false,
  minLayoverMin: 30,
  maxLayoverMin: 360,
};

const STATION_CODE_RE = /^[A-Z0-9]{2,6}$/;
const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

function isValidIsoDate(value) {
  if (typeof value !== "string") return false;
  const trimmed = value.trim();
  const match = ISO_DATE_RE.exec(trimmed);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}

function parseStationCode(raw, fallback) {
  if (typeof raw !== "string") return fallback;
  const cleaned = raw.trim().toUpperCase();
  return STATION_CODE_RE.test(cleaned) ? cleaned : fallback;
}

function parseEnum(raw, validValues, fallback, transform = (v) => v.toLowerCase()) {
  if (typeof raw !== "string") return fallback;
  const normalized = transform(raw.trim());
  return validValues.includes(normalized) ? normalized : fallback;
}

function parseBooleanFlag(raw, fallback) {
  if (typeof raw !== "string") return fallback;
  const normalized = raw.trim().toLowerCase();
  if (normalized === "1" || normalized === "true" || normalized === "yes") return true;
  if (normalized === "0" || normalized === "false" || normalized === "no") return false;
  return fallback;
}

function parseBoundedInt(raw, min, max, fallback) {
  if (typeof raw !== "string" || !/^-?\d+$/.test(raw.trim())) return fallback;
  const parsed = Number.parseInt(raw.trim(), 10);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) return fallback;
  return parsed;
}

/**
 * Parse shareable query parameters into validated frontend search state.
 * Unrecognized, malformed, or out-of-range parameters safely fall back to `defaults`.
 */
export function parseSearchFromQuery(searchString = "", defaults = DEFAULT_SEARCH_PARAMS) {
  const base = { ...DEFAULT_SEARCH_PARAMS, ...defaults };
  const raw = typeof searchString === "string" ? searchString.replace(/^\?/, "") : "";
  if (!raw) return base;

  const qs = new URLSearchParams(raw);

  let source = parseStationCode(qs.get("src"), base.source);
  let dest = parseStationCode(qs.get("dst"), base.dest);
  if (source === dest) {
    source = base.source;
    dest = base.dest;
  }

  const rawDate = qs.get("date");
  const date = rawDate && isValidIsoDate(rawDate) ? rawDate.trim() : base.date;

  const travelClass = parseEnum(qs.get("cls"), VALID_CLASSES, base.travelClass, (v) =>
    v.toUpperCase()
  );
  const season = parseEnum(qs.get("season"), VALID_SEASONS, base.season);
  const sortBy = parseEnum(qs.get("sort"), VALID_SORTS, base.sortBy);

  const avoidNightSwitch = parseBooleanFlag(
    qs.get("avoid_night_switch"),
    Boolean(base.avoidNightSwitch)
  );
  const seniorFriendly = parseBooleanFlag(
    qs.get("senior_friendly"),
    Boolean(base.seniorFriendly)
  );
  const confirmedOnly = parseBooleanFlag(
    qs.get("confirmed_only"),
    Boolean(base.confirmedOnly)
  );

  let minLayoverMin = parseBoundedInt(qs.get("min_layover"), 10, 240, base.minLayoverMin);
  let maxLayoverMin = parseBoundedInt(qs.get("max_layover"), 60, 1440, base.maxLayoverMin);
  if (minLayoverMin > maxLayoverMin) {
    minLayoverMin = base.minLayoverMin;
    maxLayoverMin = base.maxLayoverMin;
  }

  return {
    source,
    dest,
    date,
    travelClass,
    season,
    sortBy,
    avoidNightSwitch,
    seniorFriendly,
    confirmedOnly,
    minLayoverMin,
    maxLayoverMin,
  };
}

/**
 * Serialize search state into a clean query string (with leading "?" when non-empty),
 * omitting empty values and entries that match `defaults`.
 */
export function buildSearchQuery(params = {}, defaults = DEFAULT_SEARCH_PARAMS) {
  const base = { ...DEFAULT_SEARCH_PARAMS, ...defaults };
  const qs = new URLSearchParams();

  const src = typeof params.source === "string" ? params.source.trim().toUpperCase() : "";
  if (src && src !== base.source) qs.set("src", src);

  const dst = typeof params.dest === "string" ? params.dest.trim().toUpperCase() : "";
  if (dst && dst !== base.dest) qs.set("dst", dst);

  const date = typeof params.date === "string" ? params.date.trim() : "";
  if (date && isValidIsoDate(date) && date !== base.date) qs.set("date", date);

  const cls =
    typeof params.travelClass === "string" ? params.travelClass.trim().toUpperCase() : "";
  if (cls && VALID_CLASSES.includes(cls) && cls !== base.travelClass) qs.set("cls", cls);

  const season = typeof params.season === "string" ? params.season.trim().toLowerCase() : "";
  if (season && VALID_SEASONS.includes(season) && season !== base.season) {
    qs.set("season", season);
  }

  const sortBy = typeof params.sortBy === "string" ? params.sortBy.trim().toLowerCase() : "";
  if (sortBy && VALID_SORTS.includes(sortBy) && sortBy !== base.sortBy) qs.set("sort", sortBy);

  if (Boolean(params.avoidNightSwitch) && !base.avoidNightSwitch) {
    qs.set("avoid_night_switch", "1");
  }
  if (Boolean(params.seniorFriendly) && !base.seniorFriendly) {
    qs.set("senior_friendly", "1");
  }
  if (Boolean(params.confirmedOnly) && !base.confirmedOnly) {
    qs.set("confirmed_only", "1");
  }

  const minLayover = Number(params.minLayoverMin);
  if (
    Number.isInteger(minLayover) &&
    minLayover >= 10 &&
    minLayover <= 240 &&
    minLayover !== base.minLayoverMin
  ) {
    qs.set("min_layover", String(minLayover));
  }

  const maxLayover = Number(params.maxLayoverMin);
  if (
    Number.isInteger(maxLayover) &&
    maxLayover >= 60 &&
    maxLayover <= 1440 &&
    maxLayover !== base.maxLayoverMin
  ) {
    qs.set("max_layover", String(maxLayover));
  }

  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}
