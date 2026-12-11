import assert from "node:assert/strict";
import test from "node:test";

import { AgentApiClient } from "../src/client.mjs";

test("adminAnalyticsReport calls GET /analytics/report with cleaned params", async () => {
  const c = new AgentApiClient({ baseUrl: "http://test", apiKey: "yna_test" });
  /** @type {{ path?: string; params?: Record<string, unknown> } | null} */
  let captured = null;
  c.adminGet = async (path, params) => {
    captured = { path, params };
    return { ok: true };
  };
  await c.adminAnalyticsReport({
    date_from: "2026-11-01",
    date_to: "2026-11-06",
    sections: "totals,daily",
    limit: 30,
    include_bots: false,
    empty: "",
  });
  assert.equal(captured?.path, "/analytics/report");
  assert.deepEqual(captured?.params, {
    date_from: "2026-11-01",
    date_to: "2026-11-06",
    sections: "totals,daily",
    limit: 30,
    include_bots: false,
  });
});

test("adminAnalyticsFacilityInsights maps to report sections", async () => {
  const c = new AgentApiClient({ baseUrl: "http://test", apiKey: "yna_test" });
  /** @type {Record<string, unknown> | null} */
  let reportParams = null;
  c.adminAnalyticsReport = async (params) => {
    reportParams = params;
    return {};
  };
  await c.adminAnalyticsFacilityInsights({
    date_from: "2026-11-01",
    facility_limit: 40,
    search_limit: 25,
  });
  assert.equal(reportParams?.sections, "facility_ranking,search_terms");
  assert.equal(reportParams?.limit, 40);
  assert.equal(reportParams?.date_from, "2026-11-01");
});

test("adminRunDailyAggregate strips purge_raw_logs", async () => {
  const c = new AgentApiClient({ baseUrl: "http://test", apiKey: "yna_test" });
  /** @type {Record<string, unknown> | null} */
  let postParams = null;
  c.adminPost = async (path, params) => {
    assert.equal(path, "/analytics/run-daily-aggregate");
    postParams = params;
    return {};
  };
  await c.adminRunDailyAggregate({ date: "2026-11-05", purge_raw_logs: true });
  assert.deepEqual(postParams, { date: "2026-11-05" });
});
