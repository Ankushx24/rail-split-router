import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_SEARCH_PARAMS,
  buildSearchQuery,
  parseSearchFromQuery,
} from "../src/utils/searchUrl.js";

test("empty query string returns exact defaults", () => {
  assert.deepEqual(parseSearchFromQuery("", DEFAULT_SEARCH_PARAMS), DEFAULT_SEARCH_PARAMS);
  assert.deepEqual(parseSearchFromQuery("?", DEFAULT_SEARCH_PARAMS), DEFAULT_SEARCH_PARAMS);
  assert.equal(buildSearchQuery(DEFAULT_SEARCH_PARAMS, DEFAULT_SEARCH_PARAMS), "");
});

test("round-trip serialization and parsing preserves all fields", () => {
  const custom = {
    source: "NDLS",
    dest: "HWH",
    date: "2026-12-28",
    travelClass: "2A",
    season: "normal",
    sortBy: "safest",
    avoidNightSwitch: true,
    seniorFriendly: true,
    confirmedOnly: true,
    minLayoverMin: 60,
    maxLayoverMin: 240,
  };

  const query = buildSearchQuery(custom, DEFAULT_SEARCH_PARAMS);
  assert.ok(query.startsWith("?"));
  assert.ok(query.includes("dst=HWH"));
  assert.ok(query.includes("cls=2A"));
  assert.ok(query.includes("avoid_night_switch=1"));
  assert.ok(query.includes("senior_friendly=1"));
  assert.ok(query.includes("confirmed_only=1"));
  // source matches default NDLS so it should be omitted cleanly.
  assert.ok(!query.includes("src="));

  const parsed = parseSearchFromQuery(query, DEFAULT_SEARCH_PARAMS);
  assert.deepEqual(parsed, custom);
});

test("boolean flags parse truthy and falsy variants safely", () => {
  const parsedTrue = parseSearchFromQuery(
    "?avoid_night_switch=true&senior_friendly=yes&confirmed_only=1",
    DEFAULT_SEARCH_PARAMS
  );
  assert.equal(parsedTrue.avoidNightSwitch, true);
  assert.equal(parsedTrue.seniorFriendly, true);
  assert.equal(parsedTrue.confirmedOnly, true);

  const defaultsAllTrue = {
    ...DEFAULT_SEARCH_PARAMS,
    avoidNightSwitch: true,
    seniorFriendly: true,
    confirmedOnly: true,
  };
  const parsedFalse = parseSearchFromQuery(
    "?avoid_night_switch=false&senior_friendly=no&confirmed_only=0",
    defaultsAllTrue
  );
  assert.equal(parsedFalse.avoidNightSwitch, false);
  assert.equal(parsedFalse.seniorFriendly, false);
  assert.equal(parsedFalse.confirmedOnly, false);

  const parsedGarbage = parseSearchFromQuery("?confirmed_only=maybe", DEFAULT_SEARCH_PARAMS);
  assert.equal(parsedGarbage.confirmedOnly, false);
});

test("invalid enums, dates, stations, and layover bounds fall back cleanly", () => {
  const parsed = parseSearchFromQuery(
    "?src=bad!&dst=HWH&date=2026-02-31&cls=1A&season=monsoon&sort=random&min_layover=5&max_layover=9999",
    DEFAULT_SEARCH_PARAMS
  );

  assert.equal(parsed.source, DEFAULT_SEARCH_PARAMS.source);
  assert.equal(parsed.dest, "HWH");
  assert.equal(parsed.date, DEFAULT_SEARCH_PARAMS.date);
  assert.equal(parsed.travelClass, DEFAULT_SEARCH_PARAMS.travelClass);
  assert.equal(parsed.season, DEFAULT_SEARCH_PARAMS.season);
  assert.equal(parsed.sortBy, DEFAULT_SEARCH_PARAMS.sortBy);
  assert.equal(parsed.minLayoverMin, DEFAULT_SEARCH_PARAMS.minLayoverMin);
  assert.equal(parsed.maxLayoverMin, DEFAULT_SEARCH_PARAMS.maxLayoverMin);
});

test("inverted layover bounds and identical src/dst fall back to defaults", () => {
  const inverted = parseSearchFromQuery(
    "?min_layover=240&max_layover=120",
    DEFAULT_SEARCH_PARAMS
  );
  assert.equal(inverted.minLayoverMin, DEFAULT_SEARCH_PARAMS.minLayoverMin);
  assert.equal(inverted.maxLayoverMin, DEFAULT_SEARCH_PARAMS.maxLayoverMin);

  const sameStations = parseSearchFromQuery("?src=pnbe&dst=PNBE", DEFAULT_SEARCH_PARAMS);
  assert.equal(sameStations.source, DEFAULT_SEARCH_PARAMS.source);
  assert.equal(sameStations.dest, DEFAULT_SEARCH_PARAMS.dest);
});
