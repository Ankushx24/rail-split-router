import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertCircle,
  CloudFog,
  Loader2,
  Sun,
  X,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { simulateDelay, subscribeSlowRequests } from "../api/client";

const TRIAL_OPTIONS = [1000, 2000, 5000];

function riskPillStyle(tier) {
  if (tier === "LOW") return "bg-emerald-100 text-emerald-800 border-emerald-200";
  if (tier === "MEDIUM") return "bg-amber-100 text-amber-800 border-amber-200";
  return "bg-rose-100 text-rose-800 border-rose-200";
}

function getBinLabelForLayover(histogram, layoverMin) {
  if (!histogram || histogram.length === 0) return null;
  for (const bin of histogram) {
    if (bin.end_min === null) {
      if (layoverMin >= bin.start_min) return bin.label;
    } else if (layoverMin >= bin.start_min && layoverMin < bin.end_min) {
      return bin.label;
    }
  }
  return histogram[histogram.length - 1].label;
}

function getClosestSweepLayover(sensitivity, layoverMin) {
  if (!sensitivity || sensitivity.length === 0) return null;
  let best = sensitivity[0].layover_min;
  let bestDist = Math.abs(best - layoverMin);
  for (const pt of sensitivity) {
    const d = Math.abs(pt.layover_min - layoverMin);
    if (d < bestDist) {
      best = pt.layover_min;
      bestDist = d;
    }
  }
  return best;
}

function HistogramTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null;
  const bin = payload[0].payload;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="font-mono font-bold text-slate-900">Delay {bin.label} min</div>
      <div className="mt-1 space-y-0.5 text-slate-600">
        <div>
          Samples: <span className="font-mono font-semibold text-slate-900">{bin.count}</span> (
          {bin.pct}%)
        </div>
        <div>
          Cumulative:{" "}
          <span className="font-mono font-semibold text-slate-900">{bin.cumulative_pct}%</span>
        </div>
      </div>
    </div>
  );
}

function SensitivityTooltip({ active, payload }) {
  if (!active || !payload || !payload.length) return null;
  const pt = payload[0].payload;
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="font-mono font-bold text-slate-900">{pt.layover_min} min layover</div>
      <div className="mt-1 space-y-0.5">
        <div className="text-violet-700">
          Analytical: <span className="font-mono font-semibold">{pt.analyticalPct}%</span>
        </div>
        <div className="text-emerald-700">
          Simulated: <span className="font-mono font-semibold">{pt.simulatedPct}%</span>
        </div>
      </div>
    </div>
  );
}

export default function DelaySimulationModal({ context, onClose }) {
  const [layoverMin, setLayoverMin] = useState(
    Math.min(300, Math.max(15, context?.layoverMin ?? 60))
  );
  const [season, setSeason] = useState(context?.season ?? "fog");
  const [trials, setTrials] = useState(2000);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isSlow, setIsSlow] = useState(false);

  useEffect(() => {
    return subscribeSlowRequests(setIsSlow);
  }, []);

  useEffect(() => {
    if (!context) return;
    setLayoverMin(Math.min(300, Math.max(15, context.layoverMin ?? 60)));
    setSeason(context.season ?? "fog");
  }, [context]);

  useEffect(() => {
    function handleKeyDown(e) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  useEffect(() => {
    if (!context) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await simulateDelay(
          {
            trainNo: context.trainNo,
            season,
            layoverMin,
            trials,
            seed: 42,
          },
          controller.signal
        );
        setData(res);
      } catch (err) {
        if (err && err.name === "AbortError") return;
        setError(err.message || "Failed to load simulation.");
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }, 120);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [context, season, layoverMin, trials]);

  const refBinLabel = useMemo(
    () => (data ? getBinLabelForLayover(data.histogram, layoverMin) : null),
    [data, layoverMin]
  );

  const sensitivityChartData = useMemo(() => {
    if (!data) return [];
    return data.layover_sensitivity.map((pt) => ({
      layover_min: pt.layover_min,
      label: `${pt.layover_min}m`,
      analyticalPct: Number((pt.analytical_miss_prob * 100).toFixed(1)),
      simulatedPct: Number((pt.simulated_miss_prob * 100).toFixed(1)),
    }));
  }, [data]);

  const refSweepLabel = useMemo(() => {
    if (!data) return null;
    const closest = getClosestSweepLayover(data.layover_sensitivity, layoverMin);
    return closest !== null ? `${closest}m` : null;
  }, [data, layoverMin]);

  if (!context) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-3 backdrop-blur-xs sm:p-6"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="sim-modal-title"
    >
      <div
        className="relative flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 bg-slate-900 px-5 py-4 text-white">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-violet-500/20 text-violet-300">
                <Activity className="h-4 w-4" />
              </span>
              <h2 id="sim-modal-title" className="text-base font-bold sm:text-lg">
                Monte Carlo Delay Simulation
              </h2>
              {data && (
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] font-bold ${riskPillStyle(
                    data.risk_tier
                  )}`}
                >
                  {data.risk_tier}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-300 sm:text-sm">
              Inbound Train{" "}
              <span className="font-mono font-semibold text-white">{context.trainNo}</span> ·{" "}
              {context.trainName}{" "}
              {context.strategy === "TRANSFER_1HOP" && context.hubStation
                ? `(transfer @ ${context.hubStation})`
                : "(arrival delay profile)"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white"
            aria-label="Close modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="overflow-y-auto p-5 space-y-5">
          {/* Interactive Controls */}
          <div className="grid gap-4 rounded-xl border border-slate-200 bg-slate-50 p-4 md:grid-cols-12 md:items-center">
            {/* Layover Slider */}
            <div className="md:col-span-6">
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="sim-layover-slider"
                  className="text-xs font-semibold uppercase tracking-wider text-slate-500"
                >
                  Layover Buffer
                </label>
                <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-xs font-bold text-white">
                  {layoverMin} min
                </span>
              </div>
              <input
                id="sim-layover-slider"
                type="range"
                min={15}
                max={300}
                step={5}
                value={layoverMin}
                onChange={(e) => setLayoverMin(Number(e.target.value))}
                className="layover-slider w-full"
              />
              <div className="mt-1 flex justify-between font-mono text-[10px] text-slate-400">
                <span>15m</span>
                <span>60m</span>
                <span>120m</span>
                <span>180m</span>
                <span>240m</span>
                <span>300m</span>
              </div>
            </div>

            {/* Season Toggle */}
            <div className="md:col-span-3">
              <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Season
              </div>
              <div className="grid grid-cols-2 rounded-lg border border-slate-200 bg-white p-0.5">
                <button
                  type="button"
                  onClick={() => setSeason("normal")}
                  className={`flex items-center justify-center gap-1 rounded-md py-1.5 text-xs font-semibold transition ${
                    season === "normal"
                      ? "bg-slate-900 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <Sun className="h-3.5 w-3.5" />
                  Normal
                </button>
                <button
                  type="button"
                  onClick={() => setSeason("fog")}
                  className={`flex items-center justify-center gap-1 rounded-md py-1.5 text-xs font-semibold transition ${
                    season === "fog"
                      ? "bg-amber-500 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  <CloudFog className="h-3.5 w-3.5" />
                  Fog
                </button>
              </div>
            </div>

            {/* Trials Selector */}
            <div className="md:col-span-3">
              <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                Trials
              </div>
              <div className="grid grid-cols-3 rounded-lg border border-slate-200 bg-white p-0.5">
                {TRIAL_OPTIONS.map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setTrials(t)}
                    className={`rounded-md py-1.5 font-mono text-[11px] font-semibold transition ${
                      trials === t
                        ? "bg-violet-600 text-white shadow-xs"
                        : "text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {isSlow && loading && !error && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-600"
            >
              <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-amber-400" />
              <span>
                API is starting up (free-tier cold start can take a few seconds)...
              </span>
            </div>
          )}

          {error && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* KPI row */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Analytical Miss %
              </div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-violet-700">
                {data ? `${(data.analytical_miss_prob * 100).toFixed(1)}%` : "—"}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">Log-normal formula</div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Simulated Miss %
              </div>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="font-mono text-2xl font-extrabold text-emerald-700">
                  {data ? `${(data.simulated_miss_prob * 100).toFixed(1)}%` : "—"}
                </span>
                {loading && <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-400" />}
              </div>
              <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                {data ? `Δ ${(data.abs_diff * 100).toFixed(2)}% vs exact` : `${trials} trials`}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Median (p50)
              </div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-slate-900">
                {data ? `${data.p50_min}m` : "—"}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">
                {data ? `Profile median: ${data.input_median_min}m` : "—"}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                p90 Delay
              </div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-amber-700">
                {data ? `${data.p90_min}m` : "—"}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">
                {data ? `p95: ${data.p95_min}m · max: ${data.max_sample_min}m` : "—"}
              </div>
            </div>
          </div>

          {/* Charts */}
          {data && (
            <div className="grid gap-4 lg:grid-cols-2">
              {/* Histogram */}
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-slate-900">
                      Delay Distribution Histogram
                    </h3>
                    <p className="text-[11px] text-slate-500">
                      {data.trials.toLocaleString()} samples (seed {data.seed}) · bins past{" "}
                      {layoverMin}m miss transfer
                    </p>
                  </div>
                </div>

                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={data.histogram}
                      margin={{ top: 10, right: 10, left: -16, bottom: 20 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 10, fill: "#64748b" }}
                        angle={-35}
                        textAnchor="end"
                        interval={0}
                        height={44}
                      />
                      <YAxis
                        tick={{ fontSize: 10, fill: "#64748b" }}
                        tickFormatter={(v) => `${v}%`}
                      />
                      <Tooltip content={<HistogramTooltip />} />
                      {refBinLabel && (
                        <ReferenceLine
                          x={refBinLabel}
                          stroke="#e11d48"
                          strokeWidth={2}
                          strokeDasharray="4 3"
                          label={{
                            value: `${layoverMin}m`,
                            position: "top",
                            fill: "#be123c",
                            fontSize: 10,
                            fontWeight: 700,
                          }}
                        />
                      )}
                      <Bar dataKey="pct" radius={[4, 4, 0, 0]}>
                        {data.histogram.map((bin) => {
                          const isMissBin =
                            bin.end_min === null
                              ? true
                              : bin.start_min >= layoverMin;
                          return (
                            <Cell
                              key={bin.label}
                              fill={isMissBin ? "#f43f5e" : "#10b981"}
                              fillOpacity={isMissBin ? 0.85 : 0.82}
                            />
                          );
                        })}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>

                <div className="mt-2 flex items-center justify-center gap-4 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" />
                    Within layover
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2.5 w-2.5 rounded-sm bg-rose-500" />
                    Exceeds layover (miss)
                  </span>
                </div>
              </div>

              {/* Sensitivity Curve */}
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="mb-3">
                  <h3 className="text-sm font-bold text-slate-900">
                    Layover Sensitivity Curve
                  </h3>
                  <p className="text-[11px] text-slate-500">
                    How missed-connection probability drops as buffer increases
                  </p>
                </div>

                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart
                      data={sensitivityChartData}
                      margin={{ top: 10, right: 12, left: -16, bottom: 20 }}
                    >
                      <defs>
                        <linearGradient id="analyticalFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#7c3aed" stopOpacity={0.22} />
                          <stop offset="95%" stopColor="#7c3aed" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis
                        dataKey="label"
                        tick={{ fontSize: 10, fill: "#64748b" }}
                        height={44}
                      />
                      <YAxis
                        domain={[0, 100]}
                        tick={{ fontSize: 10, fill: "#64748b" }}
                        tickFormatter={(v) => `${v}%`}
                      />
                      <Tooltip content={<SensitivityTooltip />} />
                      {refSweepLabel && (
                        <ReferenceLine
                          x={refSweepLabel}
                          stroke="#0f172a"
                          strokeWidth={1.5}
                          strokeDasharray="4 3"
                        />
                      )}
                      <Area
                        type="monotone"
                        dataKey="analyticalPct"
                        name="Analytical %"
                        stroke="#7c3aed"
                        strokeWidth={2.5}
                        fill="url(#analyticalFill)"
                        dot={{ r: 3, fill: "#7c3aed" }}
                        activeDot={{ r: 5 }}
                      />
                      <Area
                        type="monotone"
                        dataKey="simulatedPct"
                        name="Simulated %"
                        stroke="#059669"
                        strokeWidth={2}
                        strokeDasharray="5 3"
                        fill="none"
                        dot={{ r: 2.5, fill: "#059669" }}
                        activeDot={{ r: 5 }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>

                <div className="mt-2 flex items-center justify-center gap-4 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-4 bg-violet-600" />
                    Analytical formula
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-4 border-t-2 border-dashed border-emerald-600" />
                    Monte Carlo simulated
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Reason & disclaimer */}
          {data && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
              <div className="font-semibold text-slate-800">{data.risk_reason}</div>
              <div className="mt-1 text-[11px] text-slate-500">
                Source: <span className="font-mono">{data.data_source}</span> — {data.disclaimer}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
