const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const appSource = readFileSync(path.join(__dirname, "..", "app.js"), "utf8");

function createApp(fetch) {
  const careContent = { innerHTML: "" };
  const app = { innerHTML: "" };
  const document = {
    querySelector(selector) {
      if (selector === "#app") return app;
      if (selector === "#careContent") return careContent;
      return null;
    },
    querySelectorAll() {
      return [];
    },
    getElementById() {
      return null;
    },
  };
  const context = vm.createContext({
    document,
    fetch,
    localStorage: {
      getItem() { return null; },
      setItem() {},
      removeItem() {},
    },
    Headers,
    FormData,
    URL,
    URLSearchParams,
  });

  vm.runInContext(
    `${appSource}\nglobalThis.testHooks = { loadCare, state };`,
    context,
  );
  return { hooks: context.testHooks, careContent };
}

function response(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async json() { return body; },
  };
}

const recommendation = {
  ai_detected_acne: false,
  knowledge_base_version: "test",
  detection_count_note: "Model observations only.",
  morning_routine: { steps: [] },
  evening_routine: { steps: [] },
  ingredient_recommendations: [],
  cautions: [],
};

test("missing saved recommendation triggers generation", async () => {
  const requests = [];
  const { hooks, careContent } = createApp(async (_url, options) => {
    const method = options.method || "GET";
    requests.push(method);
    return method === "GET"
      ? response(404, { message: "Recommendation not found" })
      : response(200, recommendation);
  });

  await hooks.loadCare("analysis-id");

  assert.deepEqual(requests, ["GET", "POST"]);
  assert.match(careContent.innerHTML, /Knowledge base test/);
});

test("non-404 recommendation errors do not trigger generation", async () => {
  const requests = [];
  const { hooks, careContent } = createApp(async (_url, options) => {
    requests.push(options.method || "GET");
    return response(403, { message: "Private backend detail" });
  });

  await hooks.loadCare("analysis-id");

  assert.deepEqual(requests, ["GET"]);
  assert.match(careContent.innerHTML, /You do not have permission/);
  assert.doesNotMatch(careContent.innerHTML, /Private backend detail/);
});
