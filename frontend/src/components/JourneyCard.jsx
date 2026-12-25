import { useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Clock,
  GitBranch,
  IndianRupee,
  Moon,
  Scale,
  ShieldCheck,
  Sparkles,
  TrainFront,
} from "lucide-react";

function formatInr(amount) {
  return new Intl.NumberFormat("en-IN").format(Math.round(amount));
}

function formatDayOffset(offset) {
  if (!offset || offset <= 0) return "";
  return `+${offset}d`;
}

function statusPillClasses(status) {
  if (status === "CNF") {
    return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
  if (status === "RAC") {
    return "bg-amber-50 text-amber-700 border-amber-200";
  }
  return "bg-rose-50 text-rose-700 border-rose-200";
}

function riskBadgeClasses(tier) {
  switch (tier) {
    case "LOW":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "MEDIUM":
      return "bg-amber-50 text-amber-700 border-amber-200";
    case "HIGH":
      return "bg-rose-50 text-rose-700 border-rose-200";
    default:
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
  }
}

function strategyMeta(strategy) {
  switch (strategy) {
    case "SPLIT_QUOTA_SAME_TRAIN":
      return {
        label: "Split-Quota",
        subtitle: "Same Train · 0% Miss Risk",
        borderClass: "border-l-emerald-500",
        badgeClass: "bg-emerald-600 text-white",
        chipClass: "bg-amber-50 text-amber-800 border-amber-200",
        icon: GitBranch,
      };
    case "TRANSFER_1HOP":
      return {
        label: "1-Hop Transfer",
        subtitle: "Change trains at hub",
        borderClass: "border-l-violet-500",
        badgeClass: "bg-violet-600 text-white",
        chipClass: "bg-violet-50 text-violet-700 border-violet-200",
        icon: AlertTriangle,
      };
    default:
      return {
        label: "Direct",
        subtitle: "Single ticket end-to-end",
        borderClass: "border-l-blue-600",
        badgeClass: "bg-slate-800 text-white",
        chipClass: "bg-blue-50 text-blue-700 border-blue-200",
        icon: TrainFront,
      };
  }
}

function ScoreBar({ label, value, max, colorClass, isPenalty = false }) {
  const pct = isPenalty
    ? Math.min(100, (Math.abs(value) / Math.abs(max)) * 100)
    : Math.min(100, Math.max(0, (value / max) * 100));

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-medium text-slate-600">{label}</span>
        <span
          className={`font-mono font-semibold ${
            isPenalty && value < 0 ? "text-rose-600" : "text-slate-800"
          }`}
        >
          {isPenalty ? (value === 0 ? "0" : value.toFixed(1)) : `${value.toFixed(1)}/${max}`}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
        <div
          className={`h-full rounded-full transition-all duration-300 ${colorClass}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export default function JourneyCard({
  journey,
  onSimulate,
  isTopPick = false,
  isCompared = false,
  compareDisabled = false,
  onToggleCompare,
}) {
  const [expanded, setExpanded] = useState(false);
  const meta = strategyMeta(journey.strategy);
  const StrategyIcon = meta.icon;

  const isSplit = journey.strategy === "SPLIT_QUOTA_SAME_TRAIN";
  const isTransfer = journey.strategy === "TRANSFER_1HOP";
  const isDirect = journey.strategy === "DIRECT";

  const firstLeg = journey.legs[0];
  const lastLeg = journey.legs[journey.legs.length - 1];
  const missPct = (journey.delay_risk.miss_probability * 100).toFixed(1);
  const daySpan = lastLeg.arrival_day_offset - firstLeg.departure_day_offset;
  const bd = journey.score_breakdown;

  function handleOpenSimulation() {
    onSimulate({
      trainNo: firstLeg.train_no,
      trainName: firstLeg.name,
      trainType: firstLeg.train_type,
      hubStation: journey.hub_station || lastLeg.to_code,
      layoverMin: isTransfer && journey.layover_min ? journey.layover_min : 60,
      season: journey.delay_risk.season,
      strategy: journey.strategy,
    });
  }

  return (
    <article
      className={`overflow-hidden rounded-2xl border border-slate-200/90 border-l-4 ${meta.borderClass} bg-white shadow-xs transition hover:border-slate-300 hover:shadow-md`}
    >
      <div className="p-4 sm:p-5">
        {/* Top badges row */}
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold ${meta.badgeClass}`}
            >
              <StrategyIcon className="h-3.5 w-3.5" />
              {meta.label}
            </span>

            {isTopPick && (
              <span className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2 py-1 text-[11px] font-semibold text-amber-300">
                <Sparkles className="h-3 w-3" />
                Top Match
              </span>
            )}

            {isSplit && (
              <span className="inline-flex items-center gap-1 rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                <ShieldCheck className="h-3.5 w-3.5" />
                Same Train · 0% Miss Risk
              </span>
            )}

            {isSplit && journey.direct_fare_diff_inr !== null && (
              <span
                className={`inline-flex items-center gap-0.5 rounded-lg border px-2 py-0.5 font-mono text-[11px] font-semibold ${
                  journey.direct_fare_diff_inr > 0
                    ? "border-amber-200 bg-amber-50 text-amber-800"
                    : "border-emerald-200 bg-emerald-50 text-emerald-700"
                }`}
              >
                {journey.direct_fare_diff_inr >= 0 ? "+" : "-"}₹
                {formatInr(Math.abs(journey.direct_fare_diff_inr))} vs direct
              </span>
            )}

            {isTransfer && (
              <span
                className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[11px] font-semibold ${riskBadgeClasses(
                  journey.delay_risk.risk_tier
                )}`}
              >
                {journey.delay_risk.risk_tier} RISK · {missPct}% miss
              </span>
            )}

            {isTransfer && journey.is_night_switch && (
              <span className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
                <Moon className="h-3 w-3" />
                Night Switch
              </span>
            )}
          </div>

          {/* Right: Fare & Score */}
          <div className="flex items-center gap-4">
            <div className="text-right">
              <div className="flex items-center justify-end gap-0.5 text-lg font-extrabold tracking-tight text-slate-900 sm:text-xl">
                <IndianRupee className="h-4 w-4 stroke-[2.5] text-slate-700" />
                {formatInr(journey.total_fare_inr)}
              </div>
              <div className="text-[11px] font-medium text-slate-500">
                {journey.total_distance_km} km · {journey.legs[0].travel_class}
              </div>
            </div>

            <div className="flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-xl border border-slate-200 bg-slate-50">
              <span className="font-mono text-sm font-bold leading-none text-slate-900">
                {Math.round(journey.score)}
              </span>
              <span className="mt-0.5 text-[9px] font-semibold uppercase tracking-wider text-slate-400">
                Score
              </span>
            </div>
          </div>
        </div>

        {/* Route timeline */}
        <div className="mt-4 rounded-xl border border-slate-100 bg-slate-50/75 p-3 sm:p-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            {/* Departure */}
            <div className="min-w-[84px]">
              <div className="font-mono text-lg font-bold text-slate-900">
                {firstLeg.departure_time}
              </div>
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-xs font-bold text-slate-700">
                  {firstLeg.from_code}
                </span>
                <span className="text-[11px] text-slate-400">{firstLeg.travel_date}</span>
              </div>
            </div>

            {/* Center visual timeline */}
            <div className="flex-1 sm:px-4">
              <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3" />
                  {journey.total_duration_label}
                </span>
                {journey.hub_station && (
                  <span
                    className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                      isSplit
                        ? "bg-emerald-100 text-emerald-800"
                        : "bg-violet-100 text-violet-800"
                    }`}
                  >
                    {isSplit ? `Split @ ${journey.hub_station}` : `Hub @ ${journey.hub_station}`}
                    {journey.layover_min !== null && ` (${journey.layover_min}m)`}
                  </span>
                )}
              </div>

              <div className="relative mt-2 flex items-center">
                <span className="h-2.5 w-2.5 shrink-0 rounded-full border-2 border-slate-700 bg-white" />
                <div
                  className={`h-0.5 flex-1 ${
                    isSplit
                      ? "bg-emerald-400"
                      : isTransfer
                      ? "border-t-2 border-dashed border-violet-400 bg-transparent"
                      : "bg-blue-400"
                  }`}
                />
                {journey.hub_station && (
                  <>
                    <span
                      className={`mx-0.5 h-3 w-3 shrink-0 rounded-full border-2 bg-white ${
                        isSplit ? "border-emerald-600" : "border-violet-600"
                      }`}
                      title={journey.hub_station}
                    />
                    <div
                      className={`h-0.5 flex-1 ${
                        isSplit
                          ? "bg-emerald-400"
                          : "border-t-2 border-dashed border-violet-400 bg-transparent"
                      }`}
                    />
                  </>
                )}
                <ArrowRight className="h-3.5 w-3.5 -ml-1 shrink-0 text-slate-700" />
              </div>

              {/* Quick leg code summary under timeline */}
              <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
                <span>
                  {isDirect
                    ? `${firstLeg.train_no} · ${firstLeg.name}`
                    : isSplit
                    ? `${firstLeg.train_no} · ${firstLeg.name} (2 quota legs)`
                    : `${firstLeg.train_no} → ${lastLeg.train_no}`}
                </span>
                <span className="uppercase tracking-wide text-[10px] font-semibold text-slate-400">
                  {journey.delay_risk.season} season
                </span>
              </div>
            </div>

            {/* Arrival */}
            <div className="min-w-[84px] sm:text-right">
              <div className="font-mono text-lg font-bold text-slate-900">
                {lastLeg.arrival_time}
                {daySpan > 0 && (
                  <sup className="ml-0.5 text-[10px] font-semibold text-rose-600">
                    {formatDayOffset(daySpan)}
                  </sup>
                )}
              </div>
              <div className="flex items-center gap-1.5 sm:justify-end">
                <span className="font-mono text-xs font-bold text-slate-700">
                  {lastLeg.to_code}
                </span>
                <span className="text-[11px] text-slate-400">
                  {lastLeg.stops_count} stops
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Per-leg breakdown with availability pills */}
        <div className="mt-3 space-y-2">
          {journey.legs.map((leg, idx) => (
            <div
              key={`${leg.train_no}-${leg.from_code}-${leg.to_code}-${idx}`}
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-white px-3 py-2 text-xs"
            >
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-bold text-slate-700">
                  L{idx + 1}
                </span>
                <span className="font-mono font-bold text-slate-900">{leg.train_no}</span>
                <span className="truncate font-medium text-slate-700">{leg.name}</span>
                <span className="hidden text-slate-400 sm:inline">·</span>
                <span className="font-mono text-slate-600">
                  {leg.from_code} ({leg.departure_time}) → {leg.to_code} ({leg.arrival_time})
                </span>
                <span className="text-slate-400">· {leg.duration_label}</span>
              </div>

              <div className="flex items-center gap-2">
                <span className="font-mono text-[11px] text-slate-500">
                  ₹{formatInr(leg.fare_inr)}
                </span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-600">
                  {leg.availability.quota}
                </span>
                <span
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] font-bold ${statusPillClasses(
                    leg.availability.status
                  )}`}
                >
                  {leg.availability.status_detail}
                </span>
                <span
                  className="text-[11px] font-medium text-slate-400"
                  title="Simulated confirmation probability"
                >
                  {Math.round(leg.availability.confirmation_probability * 100)}%
                </span>
              </div>
            </div>
          ))}
        </div>

        {/* Delay-risk reason + warnings */}
        <div className="mt-3 flex flex-col gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2 text-slate-600">
            <span className="font-semibold text-slate-700">Delay note:</span>
            <span>{journey.delay_risk.risk_reason}</span>
          </div>

          {journey.warnings && journey.warnings.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {journey.warnings.map((w, i) => (
                <span
                  key={i}
                  className="inline-flex items-center gap-1 rounded-lg bg-amber-50 px-2 py-1 text-[11px] font-medium text-amber-800"
                >
                  <AlertTriangle className="h-3 w-3 shrink-0 text-amber-600" />
                  {w}
                </span>
              ))}
            </div>
          )}
        </div>

        {/* Action footer */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-semibold text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
          >
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
            Score Breakdown
          </button>

          <div className="flex flex-wrap items-center gap-2">
            {onToggleCompare && (
              <button
                type="button"
                aria-pressed={isCompared}
                disabled={compareDisabled && !isCompared}
                onClick={() => onToggleCompare(journey.journey_id)}
                title={
                  compareDisabled && !isCompared
                    ? "Remove one pinned route to compare this option"
                    : isCompared
                    ? "Remove from side-by-side comparison"
                    : "Pin for side-by-side comparison (max 2)"
                }
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                  isCompared
                    ? "border-emerald-600 bg-emerald-50 text-emerald-800"
                    : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50 hover:text-slate-900 disabled:cursor-not-allowed disabled:opacity-45"
                }`}
              >
                <Scale className="h-3.5 w-3.5" />
                {isCompared ? "Comparing" : "Compare"}
              </button>
            )}

            <button
              type="button"
              onClick={handleOpenSimulation}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                isTransfer
                  ? "bg-violet-600 text-white shadow-xs hover:bg-violet-700"
                  : "border border-slate-200 bg-white text-slate-700 hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              {isTransfer ? "Simulate Delay Risk" : "Explore Delay Profile"}
            </button>
          </div>
        </div>

        {/* Expandable score breakdown */}
        {expanded && (
          <div className="mt-3 grid gap-3 rounded-xl border border-slate-100 bg-slate-50 p-3.5 sm:grid-cols-2 lg:grid-cols-5">
            <ScoreBar
              label="Availability"
              value={bd.availability_score}
              max={35}
              colorClass="bg-emerald-500"
            />
            <ScoreBar
              label="Duration"
              value={bd.duration_score}
              max={25}
              colorClass="bg-blue-500"
            />
            <ScoreBar
              label="Fare"
              value={bd.fare_score}
              max={20}
              colorClass="bg-indigo-500"
            />
            <ScoreBar
              label="Reliability"
              value={bd.reliability_score}
              max={20}
              colorClass="bg-teal-500"
            />
            <ScoreBar
              label="Transfer Penalty"
              value={bd.transfer_penalty}
              max={-11}
              colorClass={bd.transfer_penalty < 0 ? "bg-rose-400" : "bg-slate-300"}
              isPenalty
            />
          </div>
        )}
      </div>
    </article>
  );
}
