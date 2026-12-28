import test from "node:test";
import assert from "node:assert/strict";
import { similar, suggestions, timeTwins } from "./src/analysis.js";
import { notice, reverse } from "./src/actions.js";
const a = {
  hash: "00",
  usable: true,
  color: [30, 40, 50],
  aspect: 1,
  sharpness: 7,
  soft: true,
};
const item = (id, when) => ({ id, modified_at: "202" + when });
test("visual review needs detail, color, proximity and ranks by sharpness", () => {
  assert(similar(a, { ...a, hash: "7f" }));
  for (const change of [
    { hash: "ff" },
    { aspect: 1.6 },
    { usable: false },
    { color: [80, 40, 50] },
  ])
    assert(!similar(a, { ...a, ...change }));
  const items = [
    item("a", "4-01-01T01:00"),
    item("b", "4-01-01T01:01"),
    item("c", "4-01-01T01:03"),
  ];
  const signals = { a, b: { ...a, sharpness: 80, soft: false }, c: a };
  assert.deepEqual(suggestions(items, signals, "similar"), [
    [items[1], items[0]],
  ]);
  assert.deepEqual(suggestions(items, signals, "soft"), [[items[2], items[0]]]);
});
test("same calendar day, different years, nearest minutes", () => {
  const items = [
    item("a", "3-05-01T11:58"),
    item("b", "3-05-01T11:59"),
    item("c", "4-05-01T12:00"),
  ];
  assert.deepEqual(timeTwins(items), [{ gap: 1, items: items.slice(1) }]);
});
test("undo is allowlisted, expires and runs once", async () => {
  let calls = 0;
  const fn = () => calls++;
  assert.equal(notice("Deleted", "delete", fn).undo, null);
  const n = notice("Reset", "filters", fn, 0);
  await assert.rejects(reverse(n, 12000));
  await reverse(n, 5);
  await assert.rejects(reverse(n, 6));
  assert.equal(calls, 1);
});
