import test from "node:test";
import assert from "node:assert/strict";

import { createApp } from "../src/server.js";

const token = "test-token-that-is-long-enough-123";

test("render API requires a strong service token at startup", () => {
  assert.throws(() => createApp({ token: "short" }), /at least 24 characters/);
});

test("render API rejects unauthenticated payloads before parsing media", async () => {
  const app = createApp({ token });
  const response = await app.request("/v1/render", {
    method: "POST",
    headers: { "content-length": "2" },
    body: "{}",
  });
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), { error: "unauthorized" });
});
