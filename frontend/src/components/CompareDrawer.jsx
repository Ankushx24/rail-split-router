import { useEffect } from "react";
import {
  AlertTriangle,
  Clock,
  GitBranch,
  IndianRupee,
  Scale,
  ShieldCheck,
  TrainFront,
  X,
} from "lucide-react";

function formatInr(amount) {
  return new Intl.NumberFormat("en-IN").format(Math.round(amount));
}

function strategyLabel(strategy) {
  if (strategy === "SPLIT_QUOTA_SAME_TRAIN") return "Split-Quota";
  if (strategy === "TRANSFER_1HOP") return "1-Hop Transfer";
  return "Direct";
}

function strategyBadgeClass(strategy) {
  if (strategy === "SPLIT_QUOTA_SAME_TRAIN") return "bg-emerald-600 text-white";
  if (strategy === "TRANSFER_1HOP") return "bg-violet-600 text-white";
  return "bg-slate-800 text-white";
}

function StrategyIcon({ strategy, className = "h-3.5 w-3.5" }) {
  if (strategy === "SPLIT_QUOTA_SAME_TRAIN") return <GitBranch className={className} />;
  if (strategy === "TRANSFER_1HOP") return <AlertTriangle className={className} />;
  return <TrainFront className={className} />;
}

function statusPillClasses(status) {
  if (status === "CNF") return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (status === "RAC") return "bg-amber-50 text-amber-700 border-amber-200";
  return "bg-rose-50 text-rose-700 border-rose-200";
}

function missRiskPct(journey) {
  if (journey.strategy !== "TRANSFER_1HOP") return 0;
  return Number((journey.delay_risk.miss_probability * 100).toFixed(1));
}

function ScoreMiniBar({ label, value, max, colorClass, isPenalty = false }) {
  const pct = isPenalty
    ? Math.min(100, (Math.abs(value) / Math.abs(max)) * 100)
    : Math.min(100, Math.max(0, (value / max) * 100));

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-[11px]">
        <span className="text-slate-600">{label}</span>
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
          className={`h-full rounded-full ${colorClass}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export default function CompareDrawer({
  journeys = [],
  isOpen = false,
  onOpen,
  onClose,
  onRemove,
  onClear,
}) {
  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (journeys.length === 0) return null;

  const canCompare = journeys.length === 2;
  const [a, b] = journeys;

  const fareDiff = canCompare ? Math.abs(a.total_fare_inr - b.total_fare_inr) : 0;
  const cheaperIdx = canCompare
    ? a.total_fare_inr < b.total_fare_inr
      ? 0
      : b.total_fare_inr < a.total_fare_inr
      ? 1
      : -1
    : -1;

  const durDiff = canCompare ? Math.abs(a.total_duration_min - b.total_duration_min) : 0;
  const fasterIdx = canCompare
    ? a.total_duration_min < b.total_duration_min
      ? 0
      : b.total_duration_min < a.total_duration_min
      ? 1
      : -1
    : -1;

  const riskA = canCompare ? missRiskPct(a) : 0;
  const riskB = canCompare ? missRiskPct(b) : 0;
  const saferIdx = canCompare ? (riskA < riskB ? 0 : riskB < riskA ? 1 : -1) : -1;

  return (
    <>
      {/* Sticky bottom selection pill/bar */}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-30 flex justify-center px-4">
        <div className="pointer-events-auto flex flex-wrap items-center gap-3 rounded-2xl border border-slate-700/80 bg-slate-900 px-4 py-2.5 text-white shadow-xl">
          <div className="flex items-center gap-2 text-xs font-semibold sm:text-sm">
            <Scale className="h-4 w-4 text-emerald-400" />
            {canCompare ? (
              <span>2 routes pinned for comparison</span>
            ) : (
              <span>1 selected — pick 1 more to compare</span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {canCompare && (
              <button
                type="button"
                onClick={onOpen}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950 transition hover:bg-emerald-400"
              >
                <Scale className="h-3.5 w-3.5" />
                Compare (2)
              </button>
            )}
            <button
              type="button"
              onClick={onClear}
              className="rounded-xl border border-slate-700 px-2.5 py-1.5 text-xs font-semibold text-slate-300 transition hover:bg-slate-800 hover:text-white"
            >
              Clear
            </button>
          </div>
        </div>
      </div>

      {/* Side-by-side comparison modal */}
      {isOpen && canCompare && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-3 backdrop-blur-[2px] sm:p-5"
          role="dialog"
          aria-modal="true"
          aria-labelledby="compare-drawer-title"
          onClick={onClose}
        >
          <div
            className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl border border-slate-200 bg-white shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Header */}
            <div className="sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-emerald-400">
                  <Scale className="h-4.5 w-4.5" />
                </div>
                <div>
                  <h2 id="compare-drawer-title" className="text-base font-extrabold text-slate-900">
                    Side-by-Side Route Compare
                  </h2>
                  <p className="text-xs text-slate-500">
                    Direct fare, duration, delay miss risk, availability & score breakdown
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={onClose}
                aria-label="Close comparison"
                className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-slate-200 text-slate-500 transition hover:bg-slate-100 hover:text-slate-900"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Summary delta strip */}
            <div className="grid grid-cols-1 gap-2 border-b border-slate-100 bg-slate-50 px-5 py-3 text-xs sm:grid-cols-3">
              <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3 py-2">
                <span className="font-medium text-slate-500">Fare diff</span>
                <span className="font-mono font-bold text-slate-900">
                  {fareDiff === 0 ? "Same fare" : `₹${formatInr(fareDiff)}`}
                </span>
              </div>
              <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3 py-2">
                <span className="font-medium text-slate-500">Duration diff</span>
                <span className="font-mono font-bold text-slate-900">
                  {durDiff === 0 ? "Same duration" : `${durDiff} min`}
                </span>
              </div>
              <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-3 py-2">
                <span className="font-medium text-slate-500">Miss risk diff</span>
                <span className="font-mono font-bold text-slate-900">
                  {riskA === riskB ? "Equal risk" : `${Math.abs(riskA - riskB).toFixed(1)}%`}
                </span>
              </div>
            </div>

            {/* 2-column comparison body */}
            <div className="grid grid-cols-1 gap-4 p-5 md:grid-cols-2">
              {journeys.map((journey, idx) => {
                const firstLeg = journey.legs[0];
                const lastLeg = journey.legs[journey.legs.length - 1];
                const risk = missRiskPct(journey);
                const isCheaper = cheaperIdx === idx;
                const isFaster = fasterIdx === idx;
                const isSafer = saferIdx === idx;
                const bd = journey.score_breakdown;

                return (
                  <div
                    key={journey.journey_id}
                    className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs"
                  >
                    {/* Card top */}
                    <div className="flex items-start justify-between gap-2">
                      <div className="space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            className={`inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-xs font-semibold ${strategyBadgeClass(
                              journey.strategy
                            )}`}
                          >
                            <StrategyIcon strategy={journey.strategy} />
                            {strategyLabel(journey.strategy)}
                          </span>
                          <span className="rounded-lg bg-slate-100 px-2 py-0.5 font-mono text-xs font-bold text-slate-800">
                            Score {Math.round(journey.score)}/100
                          </span>
                        </div>
                        <div className="text-sm font-bold text-slate-900">
                          {journey.strategy === "TRANSFER_1HOP"
                            ? `${firstLeg.train_no} → ${lastLeg.train_no}`
                            : `${firstLeg.train_no} · ${firstLeg.name}`}
                        </div>
                        <div className="font-mono text-xs text-slate-500">
                          {firstLeg.from_code} {firstLeg.departure_time} → {lastLeg.to_code}{" "}
                          {lastLeg.arrival_time}
                          {journey.hub_station
                            ? journey.strategy === "SPLIT_QUOTA_SAME_TRAIN"
                              ? ` · Split @ ${journey.hub_station}`
                              : ` · Hub @ ${journey.hub_station} (${journey.layover_min}m)`
                            : " · Non-stop ticket"}
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => onRemove(journey.journey_id)}
                        className="rounded-lg p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
                        title="Remove from comparison"
                        aria-label={`Remove option ${idx + 1}`}
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>

                    {/* Key metric comparisons */}
                    <div className="grid grid-cols-3 gap-2">
                      <div
                        className={`rounded-xl border p-2.5 ${
                          isCheaper
                            ? "border-emerald-200 bg-emerald-50/70"
                            : "border-slate-100 bg-slate-50"
                        }`}
                      >
                        <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                          Total Fare
                        </div>
                        <div className="mt-1 flex items-center gap-0.5 font-mono text-sm font-extrabold text-slate-900">
                          <IndianRupee className="h-3.5 w-3.5" />
                          {formatInr(journey.total_fare_inr)}
                        </div>
                        {isCheaper && fareDiff > 0 && (
                          <div className="mt-1 text-[10px] font-bold text-emerald-700">
                            Saves ₹{formatInr(fareDiff)}
                          </div>
                        )}
                      </div>

                      <div
                        className={`rounded-xl border p-2.5 ${
                          isFaster
                            ? "border-blue-200 bg-blue-50/70"
                            : "border-slate-100 bg-slate-50"
                        }`}
                      >
                        <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                          Duration
                        </div>
                        <div className="mt-1 flex items-center gap-1 font-mono text-sm font-extrabold text-slate-900">
                          <Clock className="h-3.5 w-3.5 text-slate-500" />
                          {journey.total_duration_label}
                        </div>
                        {isFaster && durDiff > 0 && (
                          <div className="mt-1 text-[10px] font-bold text-blue-700">
                            {durDiff}m faster
                          </div>
                        )}
                      </div>

                      <div
                        className={`rounded-xl border p-2.5 ${
                          isSafer
                            ? "border-emerald-200 bg-emerald-50/70"
                            : risk > 0
                            ? "border-amber-200 bg-amber-50/70"
                            : "border-slate-100 bg-slate-50"
                        }`}
                      >
                        <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                          Miss Risk
                        </div>
                        <div className="mt-1 flex items-center gap-1 font-mono text-sm font-extrabold text-slate-900">
                          {risk === 0 && <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />}
                          {risk}%
                        </div>
                        <div className="mt-1 text-[10px] font-semibold text-slate-600">
                          {risk === 0 ? "Same train / direct" : `${journey.delay_risk.risk_tier} risk`}
                        </div>
                      </div>
                    </div>

                    {/* Availability per leg */}
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Leg Availability
                      </div>
                      {journey.legs.map((leg, legIdx) => (
                        <div
                          key={`${leg.train_no}-${leg.from_code}-${leg.to_code}-${legIdx}`}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-100 bg-slate-50 px-3 py-2 text-xs"
                        >
                          <div className="font-mono text-slate-700">
                            <span className="font-bold text-slate-900">L{legIdx + 1}</span>{" "}
                            {leg.train_no} · {leg.from_code}→{leg.to_code}
                          </div>
                          <div className="flex items-center gap-1.5">
                            <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-600 ring-1 ring-slate-200">
                              {leg.availability.quota}
                            </span>
                            <span
                              className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-bold ${statusPillClasses(
                                leg.availability.status
                              )}`}
                            >
                              {leg.availability.status_detail}
                            </span>
                            <span className="font-mono text-[10px] text-slate-500">
                              {Math.round(leg.availability.confirmation_probability * 100)}%
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>

                    {/* Score breakdown mini-bars */}
                    <div className="space-y-2 rounded-xl border border-slate-100 bg-slate-50/70 p-3">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Score Breakdown
                      </div>
                      <ScoreMiniBar
                        label="Availability"
                        value={bd.availability_score}
                        max={35}
                        colorClass="bg-emerald-500"
                      />
                      <ScoreMiniBar
                        label="Duration"
                        value={bd.duration_score}
                        max={25}
                        colorClass="bg-blue-500"
                      />
                      <ScoreMiniBar
                        label="Fare"
                        value={bd.fare_score}
                        max={20}
                        colorClass="bg-indigo-500"
                      />
                      <ScoreMiniBar
                        label="Reliability"
                        value={bd.reliability_score}
                        max={20}
                        colorClass="bg-teal-500"
                      />
                      <ScoreMiniBar
                        label="Transfer Penalty"
                        value={bd.transfer_penalty}
                        max={-11}
                        colorClass={bd.transfer_penalty < 0 ? "bg-rose-400" : "bg-slate-300"}
                        isPenalty
                      />
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Footer */}
            <div className="flex items-center justify-between gap-2 border-t border-slate-200 bg-slate-50 px-5 py-3">
              <span className="text-[11px] text-slate-500">
                Press <kbd className="rounded border border-slate-300 bg-white px-1.5 py-0.5 font-mono text-[10px]">Esc</kbd> to close
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onClear}
                  className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-100"
                >
                  Clear Pinned
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-xl bg-slate-900 px-3.5 py-1.5 text-xs font-bold text-white transition hover:bg-slate-800"
                >
                  Done
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
