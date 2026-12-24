import { test } from "node:test";
import assert from "node:assert/strict";
import { agreement } from "./src/agreement.ts";

const sample = (x, y) => ({
  expert: { percent: x, scores: { a: 1, b: 0 } },
  model_percent: y,
  model: { a: 1, b: 1 },
  criteria: [
    { id: "a", weight: 2 },
    { id: "b", weight: 1 },
  ],
});
test("Incomplete or unmarked data does not enter the sample", () => {
  const r = agreement([{}, { ...sample(0, 0), model: { a: 1 } }]);
  assert.equal(r.mae_pp, null);
  assert.equal(r.pearson, null);
  assert.equal(r.exact_percent, null);
});
test("Equal ranking can coexist with systematic bias", () => {
  const r = agreement([sample(0, 10), sample(10, 20), sample(80, 90)]);
  assert.equal(r.pearson, 1);
  assert.equal(r.bias_pp, 10);
  assert.equal(r.mae_pp, 10);
  assert.equal(r.exact_percent, 50);
  assert.equal(r.criteria_count, 6);
});
test("Constant scores and fewer than three pairs give no correlation", () => {
  assert.equal(agreement([sample(10, 10), sample(20, 20)]).pearson, null);
  assert.equal(agreement([sample(0, 0), sample(20, 0), sample(40, 0)]).pearson, null);
});
test("Opposite ranking and errors with opposite signs", () => {
  const r = agreement([sample(0, 90), sample(45, 45), sample(90, 0)]);
  assert.equal(r.pearson, -1);
  assert.equal(r.bias_pp, 0);
  assert.equal(r.mae_pp, 60);
});
