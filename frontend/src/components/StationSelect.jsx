import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, MapPin, Search, X } from "lucide-react";

export default function StationSelect({
  id,
  label,
  stations,
  value,
  onChange,
  excludeCode,
  placeholder = "Select station",
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef(null);
  const inputRef = useRef(null);

  const selectedStation = useMemo(
    () => stations.find((s) => s.code === value) || null,
    [stations, value]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return stations.filter((s) => {
      if (s.code === excludeCode && s.code !== value) return false;
      if (!q) return true;
      return (
        s.code.toLowerCase().includes(q) ||
        s.name.toLowerCase().includes(q) ||
        s.state.toLowerCase().includes(q) ||
        s.branch.toLowerCase().includes(q)
      );
    });
  }, [stations, query, excludeCode, value]);

  useEffect(() => {
    function handleOutsideClick(e) {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
        setQuery("");
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, []);

  useEffect(() => {
    if (open && inputRef.current) {
      inputRef.current.focus();
    }
  }, [open]);

  function handleSelect(code) {
    onChange(code);
    setOpen(false);
    setQuery("");
  }

  function handleKeyDown(e) {
    if (e.key === "Escape") {
      setOpen(false);
      setQuery("");
    } else if (e.key === "Enter" && filtered.length > 0) {
      e.preventDefault();
      handleSelect(filtered[0].code);
    }
  }

  return (
    <div ref={containerRef} className="relative">
      <label
        htmlFor={id}
        className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500"
      >
        {label}
      </label>

      <button
        id={id}
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className={`flex w-full items-center justify-between gap-2 rounded-xl border bg-white px-3 py-2.5 text-left shadow-xs transition ${
          open
            ? "border-slate-800 ring-2 ring-slate-900/10"
            : "border-slate-200 hover:border-slate-300"
        }`}
      >
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
            <MapPin className="h-3.5 w-3.5" />
          </span>
          {selectedStation ? (
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="font-mono text-sm font-bold text-slate-900">
                  {selectedStation.code}
                </span>
                <span className="truncate text-xs font-medium text-slate-500">
                  {selectedStation.zone}
                </span>
              </div>
              <div className="truncate text-xs text-slate-600">
                {selectedStation.name}
              </div>
            </div>
          ) : (
            <span className="text-sm text-slate-400">{placeholder}</span>
          )}
        </div>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-slate-400 transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {open && (
        <div className="absolute left-0 right-0 z-30 mt-1.5 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
          <div className="flex items-center gap-2 border-b border-slate-100 px-3 py-2">
            <Search className="h-4 w-4 shrink-0 text-slate-400" />
            <input
              ref={inputRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Search code, station, or state..."
              className="w-full bg-transparent text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
                aria-label="Clear search"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>

          <ul className="max-h-60 overflow-y-auto py-1" role="listbox">
            {filtered.length === 0 ? (
              <li className="px-3 py-4 text-center text-xs text-slate-500">
                No matching stations found
              </li>
            ) : (
              filtered.map((station) => {
                const isSelected = station.code === value;
                return (
                  <li key={station.code}>
                    <button
                      type="button"
                      onClick={() => handleSelect(station.code)}
                      className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm transition ${
                        isSelected
                          ? "bg-slate-900 text-white"
                          : "text-slate-800 hover:bg-slate-50"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span
                            className={`font-mono text-xs font-bold ${
                              isSelected ? "text-emerald-300" : "text-slate-900"
                            }`}
                          >
                            {station.code}
                          </span>
                          <span className="truncate font-medium">
                            {station.name}
                          </span>
                        </div>
                        <div
                          className={`truncate text-[11px] ${
                            isSelected ? "text-slate-300" : "text-slate-500"
                          }`}
                        >
                          {station.state} · {station.zone} · km {station.km_marker}
                        </div>
                      </div>
                      {station.branch === "loop" && (
                        <span
                          className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                            isSelected
                              ? "bg-white/15 text-amber-200"
                              : "bg-amber-50 text-amber-700"
                          }`}
                        >
                          Loop
                        </span>
                      )}
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
