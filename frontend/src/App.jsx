import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowLeftRight,
  Calendar,
  Check,
  CheckCircle2,
  CloudFog,
  Filter,
  Info,
  Link2,
  Moon,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  TrainFront,
  Users,
  WifiOff,
} from "lucide-react";
import {
  API_BASE_URL,
  getCorridorOverview,
  getHealth,
  getStations,
  searchRoutes,
  subscribeSlowRequests,
} from "./api/client";
import CompareDrawer from "./components/CompareDrawer";
import DelaySimulationModal from "./components/DelaySimulationModal";
import JourneyCard from "./components/JourneyCard";
import StationSelect from "./components/StationSelect";
import {
  DEFAULT_SEARCH_PARAMS,
  buildSearchQuery,
  parseSearchFromQuery,
} from "./utils/searchUrl";

const TRAVEL_CLASSES = ["SL", "3A", "2A", "CC"];
const SORT_OPTIONS = [
  { value: "recommended", label: "Recommended" },
  { value: "fastest", label: "Fastest" },
  { value: "cheapest", label: "Cheapest" },
  { value: "safest", label: "Safest" },
];

const DEFAULT_FILTERS = DEFAULT_SEARCH_PARAMS;

async function copyTextWithFallback(text) {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall through to legacy textarea copy when clipboard API is blocked.
    }
  }
  if (typeof document === "undefined") return false;
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.top = "-9999px";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

function JourneySkeleton() {
  return (
    <div className="animate-pulse rounded-2xl border border-slate-200 bg-white p-5">
      <div className="flex items-center justify-between">
        <div className="flex gap-2">
          <div className="h-6 w-24 rounded-lg bg-slate-200" />
          <div className="h-6 w-32 rounded-lg bg-slate-100" />
        </div>
        <div className="flex items-center gap-3">
          <div className="h-7 w-20 rounded bg-slate-200" />
          <div className="h-11 w-11 rounded-xl bg-slate-100" />
        </div>
      </div>
      <div className="mt-4 h-20 rounded-xl bg-slate-100" />
      <div className="mt-3 space-y-2">
        <div className="h-9 rounded-lg bg-slate-50" />
        <div className="h-9 rounded-lg bg-slate-50" />
      </div>
    </div>
  );
}

export default function App() {
  const [healthStatus, setHealthStatus] = useState("checking"); // checking | online | offline
  const [overview, setOverview] = useState(null);
  const [stations, setStations] = useState([]);
  const [offlineMessage, setOfflineMessage] = useState(null);

  const [form, setForm] = useState(() =>
    typeof window !== "undefined"
      ? parseSearchFromQuery(window.location.search, DEFAULT_FILTERS)
      : DEFAULT_FILTERS
  );
  const [searchResult, setSearchResult] = useState(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState(null);
  const [simContext, setSimContext] = useState(null);
  const [hasSearchedOnce, setHasSearchedOnce] = useState(false);
  const [isColdStartSlow, setIsColdStartSlow] = useState(false);
  const [shareState, setShareState] = useState("idle"); // idle | copied | error
  const [pinnedIds, setPinnedIds] = useState([]);
  const [compareOpen, setCompareOpen] = useState(false);

  const searchAbortRef = useRef(null);
  const initialFormRef = useRef(form);
  const shareTimerRef = useRef(null);

  useEffect(() => {
    return subscribeSlowRequests(setIsColdStartSlow);
  }, []);

  useEffect(() => {
    return () => {
      if (shareTimerRef.current) clearTimeout(shareTimerRef.current);
    };
  }, []);

  const syncUrlWithParams = useCallback((params) => {
    if (typeof window === "undefined" || !window.history?.replaceState) return;
    const query = buildSearchQuery(params, DEFAULT_FILTERS);
    const nextUrl = `${window.location.pathname}${query}${window.location.hash}`;
    const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextUrl !== currentUrl) {
      window.history.replaceState(null, "", nextUrl);
    }
  }, []);

  const runSearch = useCallback(
    async (params) => {
      if (!params.source || !params.dest || params.source === params.dest) {
        setSearchError("Source and destination stations must be different.");
        return;
      }
      if (params.minLayoverMin > params.maxLayoverMin) {
        setSearchError("Minimum layover cannot exceed maximum layover.");
        return;
      }

      if (searchAbortRef.current) {
        searchAbortRef.current.abort();
      }
      const controller = new AbortController();
      searchAbortRef.current = controller;

      setSearching(true);
      setSearchError(null);
      try {
        const res = await searchRoutes(params, controller.signal);
        setSearchResult(res);
        setPinnedIds([]);
        setCompareOpen(false);
        setHealthStatus("online");
        setOfflineMessage(null);
        setHasSearchedOnce(true);
        syncUrlWithParams(params);
      } catch (err) {
        if (err && err.name === "AbortError") return;
        if (err && err.isOffline) {
          setHealthStatus("offline");
          setOfflineMessage(err.message);
        } else {
          setSearchError(err?.message || "Failed to fetch routes.");
        }
        setHasSearchedOnce(true);
      } finally {
        if (!controller.signal.aborted) {
          setSearching(false);
        }
      }
    },
    [syncUrlWithParams]
  );

  const bootstrap = useCallback(async () => {
    setHealthStatus("checking");
    setOfflineMessage(null);
    setSearchError(null);
    try {
      const [, overviewData, stationList] = await Promise.all([
        getHealth(),
        getCorridorOverview(),
        getStations(),
      ]);
      setOverview(overviewData);
      setStations(stationList);
      setHealthStatus("online");
      runSearch(initialFormRef.current);
    } catch (err) {
      setHealthStatus("offline");
      setOfflineMessage(
        err?.message || `Unable to connect to backend API at ${API_BASE_URL}.`
      );
    }
  }, [runSearch]);

  useEffect(() => {
    bootstrap();
    return () => {
      if (searchAbortRef.current) searchAbortRef.current.abort();
    };
  }, [bootstrap]);

  function handleSubmit(e) {
    e.preventDefault();
    runSearch(form);
  }

  function handleSwapStations() {
    setForm((prev) => ({
      ...prev,
      source: prev.dest,
      dest: prev.source,
    }));
  }

  function applyCorridorPreset(corridor) {
    const next = {
      ...form,
      source: corridor.source,
      dest: corridor.dest,
      travelClass: corridor.default_class || form.travelClass,
      season: corridor.default_season || form.season,
    };
    setForm(next);
    runSearch(next);
  }

  function updateAndSearch(patch) {
    setForm((prev) => {
      const next = { ...prev, ...patch };
      if (healthStatus === "online") {
        runSearch(next);
      }
      return next;
    });
  }

  function handleRelaxFilters() {
    const next = {
      ...form,
      avoidNightSwitch: false,
      seniorFriendly: false,
      confirmedOnly: false,
      minLayoverMin: 30,
      maxLayoverMin: 360,
    };
    setForm(next);
    runSearch(next);
  }

  async function handleCopyShareLink() {
    if (typeof window === "undefined") return;
    const query = buildSearchQuery(form, DEFAULT_FILTERS);
    const shareUrl = `${window.location.origin}${window.location.pathname}${query}`;
    syncUrlWithParams(form);
    const copied = await copyTextWithFallback(shareUrl);
    setShareState(copied ? "copied" : "error");
    if (shareTimerRef.current) clearTimeout(shareTimerRef.current);
    shareTimerRef.current = setTimeout(() => setShareState("idle"), 2200);
  }

  function handleToggleCompare(journeyId) {
    setPinnedIds((prev) => {
      if (prev.includes(journeyId)) {
        const next = prev.filter((id) => id !== journeyId);
        if (next.length < 2) setCompareOpen(false);
        return next;
      }
      if (prev.length >= 2) return prev;
      return [...prev, journeyId];
    });
  }

  function handleClearCompare() {
    setPinnedIds([]);
    setCompareOpen(false);
  }

  const pinnedJourneys = useMemo(() => {
    if (!searchResult?.results || pinnedIds.length === 0) return [];
    const byId = new Map(searchResult.results.map((j) => [j.journey_id, j]));
    return pinnedIds.map((id) => byId.get(id)).filter(Boolean);
  }, [searchResult, pinnedIds]);

  const filteredOutSummary = useMemo(() => {
    if (!searchResult?.filtered_out_counts) return [];
    const c = searchResult.filtered_out_counts;
    const items = [];
    if (c.avoid_night_switch > 0) {
      items.push(
        `${c.avoid_night_switch} night transfer${c.avoid_night_switch === 1 ? "" : "s"} hidden`
      );
    }
    if (c.senior_friendly > 0) {
      items.push(`${c.senior_friendly} senior-unfriendly hidden`);
    }
    if (c.confirmed_only > 0) {
      items.push(`${c.confirmed_only} non-CNF hidden`);
    }
    return items;
  }, [searchResult]);

  const anyStrictFilterActive =
    form.avoidNightSwitch ||
    form.seniorFriendly ||
    form.confirmedOnly ||
    form.minLayoverMin > 30 ||
    form.maxLayoverMin < 360;

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col">
      {/* Compact dark-slate header */}
      <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-900 text-white shadow-sm">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30">
              <TrainFront className="h-5 w-5" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-base font-extrabold tracking-tight sm:text-lg">
                  Rail Split Router
                </h1>
                <span className="inline-flex items-center gap-1 rounded-full border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 text-[10px] font-semibold tracking-wide text-amber-200">
                  Simulated Corridor · Adapter Ready
                </span>
              </div>
              <p className="hidden text-[11px] text-slate-400 sm:block">
                {overview
                  ? `${overview.station_count} stations · ${overview.train_count} trains · Split-Quota & Delay-Aware Routing`
                  : "Split-Quota Stitching & Monte Carlo Delay-Aware Routing"}
              </p>
            </div>
          </div>

          {/* Backend Health Indicator */}
          <div className="flex items-center gap-2">
            <div
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                healthStatus === "online"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : healthStatus === "offline"
                  ? "border-rose-500/30 bg-rose-500/10 text-rose-300"
                  : "border-slate-700 bg-slate-800 text-slate-300"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  healthStatus === "online"
                    ? "bg-emerald-400"
                    : healthStatus === "offline"
                    ? "bg-rose-400"
                    : "animate-pulse bg-amber-300"
                }`}
              />
              {healthStatus === "online"
                ? "API Connected"
                : healthStatus === "offline"
                ? "API Offline"
                : "Checking API"}
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-5 sm:px-6 sm:py-6 space-y-5">
        {/* Offline Banner */}
        {healthStatus === "offline" && (
          <div className="flex flex-col gap-3 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-900 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-3">
              <WifiOff className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
              <div className="space-y-1 text-sm">
                <div className="font-bold">FastAPI backend is unreachable</div>
                <p className="text-xs text-rose-800">{offlineMessage}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={bootstrap}
              className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl bg-rose-700 px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-rose-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry Connection
            </button>
          </div>
        )}

        {/* Cold-start notice for requests taking > 3s */}
        {isColdStartSlow && healthStatus !== "offline" && (
          <div
            role="status"
            aria-live="polite"
            className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600 shadow-xs"
          >
            <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-amber-400" />
            <span>
              API is starting up (free-tier cold start can take a few seconds)...
            </span>
          </div>
        )}

        {/* Search Panel */}
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
          {/* Preset corridor chips */}
          {overview?.demo_corridors && overview.demo_corridors.length > 0 && (
            <div className="mb-4 flex flex-wrap items-center gap-2 border-b border-slate-100 pb-3.5">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Demo Corridors:
              </span>
              {overview.demo_corridors.map((corridor) => {
                const isActive =
                  form.source === corridor.source && form.dest === corridor.dest;
                return (
                  <button
                    key={corridor.label}
                    type="button"
                    onClick={() => applyCorridorPreset(corridor)}
                    title={corridor.description}
                    className={`rounded-full border px-3 py-1 font-mono text-xs font-semibold transition ${
                      isActive
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:border-slate-300 hover:bg-slate-100"
                    }`}
                  >
                    {corridor.label}
                  </button>
                );
              })}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {/* Row 1: From / Swap / To / Date / Search */}
            <div className="grid grid-cols-1 gap-3 md:grid-cols-12 md:items-end">
              <div className="md:col-span-4">
                <StationSelect
                  id="source-station"
                  label="From Station"
                  stations={stations}
                  value={form.source}
                  excludeCode={form.dest}
                  onChange={(code) => setForm((prev) => ({ ...prev, source: code }))}
                />
              </div>

              <div className="flex justify-center md:col-span-1 md:pb-1">
                <button
                  type="button"
                  onClick={handleSwapStations}
                  className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-slate-200 bg-slate-50 text-slate-600 transition hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900"
                  title="Swap origin and destination"
                  aria-label="Swap origin and destination"
                >
                  <ArrowLeftRight className="h-4 w-4" />
                </button>
              </div>

              <div className="md:col-span-4">
                <StationSelect
                  id="dest-station"
                  label="To Station"
                  stations={stations}
                  value={form.dest}
                  excludeCode={form.source}
                  onChange={(code) => setForm((prev) => ({ ...prev, dest: code }))}
                />
              </div>

              <div className="md:col-span-3">
                <label
                  htmlFor="travel-date"
                  className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500"
                >
                  Travel Date
                </label>
                <div className="relative">
                  <Calendar className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="travel-date"
                    type="date"
                    value={form.date}
                    onChange={(e) => setForm((prev) => ({ ...prev, date: e.target.value }))}
                    className="w-full rounded-xl border border-slate-200 bg-white py-2.5 pl-9 pr-3 font-mono text-sm font-medium text-slate-900 shadow-xs focus:border-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-900/10"
                  />
                </div>
              </div>
            </div>

            {/* Row 2: Class pills, Season toggle, Sort, Search CTA */}
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-12 lg:items-end">
              {/* Travel Class */}
              <div className="lg:col-span-3">
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Class
                </div>
                <div className="grid grid-cols-4 gap-1 rounded-xl border border-slate-200 bg-slate-50 p-1">
                  {TRAVEL_CLASSES.map((cls) => (
                    <button
                      key={cls}
                      type="button"
                      onClick={() => updateAndSearch({ travelClass: cls })}
                      className={`rounded-lg py-1.5 font-mono text-xs font-bold transition ${
                        form.travelClass === cls
                          ? "bg-slate-900 text-white shadow-xs"
                          : "text-slate-600 hover:bg-white hover:text-slate-900"
                      }`}
                    >
                      {cls}
                    </button>
                  ))}
                </div>
              </div>

              {/* Season Toggle */}
              <div className="lg:col-span-4">
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Delay Season Profile
                </div>
                <div className="grid grid-cols-2 gap-1 rounded-xl border border-slate-200 bg-slate-50 p-1">
                  <button
                    type="button"
                    onClick={() => updateAndSearch({ season: "normal" })}
                    className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition ${
                      form.season === "normal"
                        ? "bg-white text-slate-900 shadow-xs ring-1 ring-slate-200"
                        : "text-slate-500 hover:text-slate-800"
                    }`}
                  >
                    <Sun className="h-3.5 w-3.5" />
                    Normal
                  </button>
                  <button
                    type="button"
                    onClick={() => updateAndSearch({ season: "fog" })}
                    className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-bold transition ${
                      form.season === "fog"
                        ? "bg-amber-500 text-white shadow-xs ring-1 ring-amber-600/30"
                        : "text-slate-500 hover:text-slate-800"
                    }`}
                  >
                    <CloudFog className="h-3.5 w-3.5" />
                    Fog Season
                  </button>
                </div>
              </div>

              {/* Sort selector */}
              <div className="lg:col-span-3">
                <label
                  htmlFor="sort-by"
                  className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500"
                >
                  Sort By
                </label>
                <select
                  id="sort-by"
                  value={form.sortBy}
                  onChange={(e) => updateAndSearch({ sortBy: e.target.value })}
                  className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm font-semibold text-slate-800 shadow-xs focus:border-slate-800 focus:outline-none focus:ring-2 focus:ring-slate-900/10"
                >
                  {SORT_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              {/* Search Button */}
              <div className="lg:col-span-2">
                <button
                  type="submit"
                  disabled={searching || healthStatus === "offline"}
                  className="flex w-full items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Search className="h-4 w-4" />
                  {searching ? "Routing..." : "Search"}
                </button>
              </div>
            </div>

            {/* Row 3: Constraint Toggles & Layover Bounds */}
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <Filter className="h-3 w-3" />
                  Constraints
                </span>

                <button
                  type="button"
                  onClick={() => updateAndSearch({ avoidNightSwitch: !form.avoidNightSwitch })}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                    form.avoidNightSwitch
                      ? "border-indigo-600 bg-indigo-50 text-indigo-800"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <Moon className="h-3.5 w-3.5" />
                  Avoid Night Switch (23:00–05:00)
                </button>

                <button
                  type="button"
                  onClick={() => updateAndSearch({ seniorFriendly: !form.seniorFriendly })}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                    form.seniorFriendly
                      ? "border-teal-600 bg-teal-50 text-teal-800"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <Users className="h-3.5 w-3.5" />
                  Senior Friendly (≥60m, low risk)
                </button>

                <button
                  type="button"
                  onClick={() => updateAndSearch({ confirmedOnly: !form.confirmedOnly })}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                    form.confirmedOnly
                      ? "border-emerald-600 bg-emerald-50 text-emerald-800"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Confirmed Only (CNF)
                </button>
              </div>

              {/* Compact layover bounds */}
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                <SlidersHorizontal className="h-3.5 w-3.5 text-slate-400" />
                <label className="inline-flex items-center gap-1.5">
                  <span className="text-[11px] font-medium text-slate-500">Min layover</span>
                  <input
                    type="number"
                    min={10}
                    max={240}
                    step={5}
                    value={form.minLayoverMin}
                    onChange={(e) =>
                      setForm((prev) => ({
                        ...prev,
                        minLayoverMin: Number(e.target.value) || 10,
                      }))
                    }
                    className="w-16 rounded-lg border border-slate-200 bg-white px-2 py-1 font-mono text-xs font-semibold text-slate-900 focus:border-slate-700 focus:outline-none"
                  />
                  <span className="text-[11px] text-slate-400">m</span>
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <span className="text-[11px] font-medium text-slate-500">Max</span>
                  <input
                    type="number"
                    min={60}
                    max={1440}
                    step={30}
                    value={form.maxLayoverMin}
                    onChange={(e) =>
                      setForm((prev) => ({
                        ...prev,
                        maxLayoverMin: Number(e.target.value) || 360,
                      }))
                    }
                    className="w-18 rounded-lg border border-slate-200 bg-white px-2 py-1 font-mono text-xs font-semibold text-slate-900 focus:border-slate-700 focus:outline-none"
                  />
                  <span className="text-[11px] text-slate-400">m</span>
                </label>
              </div>
            </div>
          </form>
        </section>

        {/* Inline error */}
        {searchError && (
          <div className="flex items-center gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-600" />
            <span>{searchError}</span>
          </div>
        )}

        {/* Fog Season callout */}
        {form.season === "fog" && searchResult && (
          <div className="flex items-center gap-2.5 rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-2.5 text-xs text-amber-900">
            <CloudFog className="h-4 w-4 shrink-0 text-amber-600" />
            <span>
              <strong>Fog Season active:</strong> North-East corridor arrival delays are widened,
              increasing missed-connection risk on tight 1-hop transfers. Same-train split-quota
              journeys stay immune to missed connections.
            </span>
          </div>
        )}

        {/* Results Summary Bar */}
        {searchResult && !searching && (
          <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
            <div className="flex flex-wrap items-center gap-2.5">
              <div className="text-sm font-bold text-slate-900">
                {searchResult.count} option{searchResult.count === 1 ? "" : "s"}
                <span className="ml-1.5 font-mono text-xs font-medium text-slate-500">
                  {searchResult.source} → {searchResult.dest}
                </span>
              </div>

              <div className="h-4 w-px bg-slate-200 hidden sm:block" />

              <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-semibold">
                <span className="rounded-md bg-blue-50 px-2 py-0.5 text-blue-800">
                  Direct: {searchResult.strategy_counts.DIRECT || 0}
                </span>
                <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-emerald-800">
                  Split-Quota: {searchResult.strategy_counts.SPLIT_QUOTA_SAME_TRAIN || 0}
                </span>
                <span className="rounded-md bg-violet-50 px-2 py-0.5 text-violet-800">
                  1-Hop: {searchResult.strategy_counts.TRANSFER_1HOP || 0}
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {filteredOutSummary.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  {filteredOutSummary.map((txt) => (
                    <span
                      key={txt}
                      className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600"
                    >
                      <Info className="h-3 w-3 text-slate-400" />
                      {txt}
                    </span>
                  ))}
                </div>
              )}

              <button
                type="button"
                onClick={handleCopyShareLink}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                  shareState === "copied"
                    ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                    : shareState === "error"
                    ? "border-rose-300 bg-rose-50 text-rose-700"
                    : "border-slate-200 bg-slate-50 text-slate-700 hover:border-slate-300 hover:bg-slate-100"
                }`}
                aria-live="polite"
              >
                {shareState === "copied" ? (
                  <>
                    <Check className="h-3.5 w-3.5 text-emerald-600" />
                    Link copied
                  </>
                ) : shareState === "error" ? (
                  <>
                    <AlertCircle className="h-3.5 w-3.5 text-rose-600" />
                    Copy failed
                  </>
                ) : (
                  <>
                    <Link2 className="h-3.5 w-3.5" />
                    Copy Share Link
                  </>
                )}
              </button>
            </div>
          </section>
        )}

        {/* Response-level warnings (e.g., same-train night pivot retained) */}
        {searchResult?.warnings && searchResult.warnings.length > 0 && !searching && (
          <div className="space-y-1.5">
            {searchResult.warnings.map((w, idx) => (
              <div
                key={idx}
                className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3.5 py-2 text-xs text-emerald-900"
              >
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                <span>{w}</span>
              </div>
            ))}
          </div>
        )}

        {/* Results List */}
        <section className="space-y-3.5">
          {searching ? (
            <>
              <JourneySkeleton />
              <JourneySkeleton />
              <JourneySkeleton />
            </>
          ) : searchResult && searchResult.results.length > 0 ? (
            searchResult.results.map((journey, idx) => (
              <JourneyCard
                key={journey.journey_id}
                journey={journey}
                isTopPick={idx === 0}
                isCompared={pinnedIds.includes(journey.journey_id)}
                compareDisabled={pinnedIds.length >= 2}
                onToggleCompare={handleToggleCompare}
                onSimulate={(ctx) => setSimContext(ctx)}
              />
            ))
          ) : hasSearchedOnce && healthStatus === "online" ? (
            <div className="rounded-2xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-500">
                <Filter className="h-6 w-6" />
              </div>
              <h3 className="mt-4 text-base font-bold text-slate-900">
                No journeys match these filters
              </h3>
              <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
                {searchResult?.total_candidates > 0
                  ? `${searchResult.total_candidates} candidate routes were found, but your active constraints filtered them all out.`
                  : "Try a different date, class, or corridor preset to explore available options."}
              </p>
              {anyStrictFilterActive && (
                <button
                  type="button"
                  onClick={handleRelaxFilters}
                  className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-4 py-2 text-xs font-bold text-white transition hover:bg-slate-800"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  Relax Filters
                </button>
              )}
            </div>
          ) : null}
        </section>
      </main>

      {/* Honest simulated-data footer */}
      <footer
        className={`mt-10 border-t border-slate-200 bg-white ${
          pinnedJourneys.length > 0 ? "pb-16" : ""
        }`}
      >
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-4 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <div>
            <span className="font-semibold text-slate-700">Rail Split Router (v1.2.0)</span> —{" "}
            {overview?.disclaimer ||
              "Static corridor dataset with simulated availability and delay parameters for routing algorithm development and testing."}
          </div>
          <div className="font-mono text-[11px] text-slate-400 shrink-0">
            Adapter: {overview?.active_adapter || "simulator"} · Source:{" "}
            {overview?.data_source || "simulated_corridor_seed"}
          </div>
        </div>
      </footer>

      {/* Side-by-Side Compare Bar & Modal */}
      <CompareDrawer
        journeys={pinnedJourneys}
        isOpen={compareOpen}
        onOpen={() => setCompareOpen(true)}
        onClose={() => setCompareOpen(false)}
        onRemove={handleToggleCompare}
        onClear={handleClearCompare}
      />

      {/* Monte Carlo Simulation Modal */}
      {simContext && (
        <DelaySimulationModal context={simContext} onClose={() => setSimContext(null)} />
      )}
    </div>
  );
}
