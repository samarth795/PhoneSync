import test from "node:test";
import assert from "node:assert/strict";
import {matches,candidates,bytes} from "./src/library.js";
const i={modified_at:"2025-07-15T12:00:00",size_bytes:1e6,companion_size_bytes:2e6,kind:"live_photo"};
test("candidate buckets include both components",()=>{
 assert.equal(bytes(i),3e6);
 assert.deepEqual(candidates([i,i,{...i,companion_size_bytes:1}]),[[i,i]]);
});
test("metadata filters exclude unknown dimensions",()=>{
 assert.ok(matches(i,{start:"2025-07-15",month:"2025-07",min:3,max:3}));
 assert.ok(!matches(i,{end:"2025-07-14"}));
 assert.ok(!matches(i,{shape:"Portrait"}));
 assert.ok(matches(i,{shape:"Portrait",mp:2,camera:"wide"},{width:1000,height:2000,lens:"Wide"}));
});

import { normalizeTextEntries, latestTextFrom, normalizeShareFiles } from "./src/lib.js";
test("both active-session clipboard directions and file names match FastAPI responses", () => {
  const entries = normalizeTextEntries({
    desktop: { text: "to phone" },
    phone: { text: "to desktop" },
    history: [{ direction: "phone", text: "older" }],
  });
  assert.equal(latestTextFrom(entries, true).text, "to desktop");
  assert.equal(latestTextFrom(entries, false).text, "to phone");
  assert.equal(latestTextFrom(normalizeTextEntries({desktop:null,phone:null}), false), null);
  assert.equal(normalizeShareFiles({files:[{id:"a",name:"check.txt"}]})[0].name, "check.txt");
});
