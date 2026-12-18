import test from "node:test";
import assert from "node:assert/strict";
import { loadSavedPaper } from "./paper.js";

test("reopening a saved conversation fetches its available paper", async () => {
  const request = async (path) => ({ path });
  const result = await loadSavedPaper({ id: "job-123", paper_available: true }, request);
  assert.deepEqual(result, { path: "/research-jobs/job-123/paper" });
});

test("a conversation without a saved paper does not request a paper route", async () => {
  let called = false;
  const request = async () => { called = true; };
  const result = await loadSavedPaper({ id: "job-123", paper_available: false }, request);
  assert.equal(result, null);
  assert.equal(called, false);
});
