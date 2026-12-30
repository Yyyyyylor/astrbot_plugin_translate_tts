// Run separately with `node tests/control_page_probe.cjs`; no npm packages needed.
// This stays outside unittest discovery so Node is optional for the Python suite.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor(id) {
    this.id = id;
    this.value = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.textContent = "";
    this.options = [];
    this.listeners = new Map();
  }

  set innerHTML(value) {
    assert.equal(value, "");
    this.options = [];
  }

  appendChild(child) {
    this.options.push(child);
    if (this.options.length === 1) this.value = child.value;
  }

  addEventListener(type, listener) {
    this.listeners.set(type, listener);
  }

  dispatch(type) {
    this.listeners.get(type)?.();
  }
}

const pageHtml = fs.readFileSync("pages/control/index.html", "utf8");
const pageScript = pageHtml.match(/<script>([\s\S]*?)<\/script>/)?.[1];
assert.ok(pageScript, "control page inline script exists");

async function createPage(previewDefaults) {
  const elements = new Map();
  const alerts = [];
  const calls = [];
  const handlers = new Map();
  let planNumber = 0;
  let downloadNumber = 0;
  const getElement = (id) => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const bridge = {
    ready: async () => ({}),
    t: (_key, fallback) => fallback,
    apiGet: async () => ({
      providers: [], cleanup: null, diagnostics: null, preview_defaults: previewDefaults,
    }),
    apiPost: async (endpoint, body) => {
      calls.push({ endpoint, body });
      const queued = handlers.get(endpoint);
      if (queued?.length) return queued.shift()(body);
      if (endpoint === "preview-plan") {
        planNumber += 1;
        return {
          confirmation: `preview-${planNumber}`,
          provider: { type: "probe", instance: "probe" },
        };
      }
      if (endpoint === "cleanup-plan") {
        planNumber += 1;
        return { confirmation: `cleanup-${planNumber}` };
      }
      if (endpoint === "preview-generate") {
        downloadNumber += 1;
        return { download: `download-${downloadNumber}` };
      }
      if (endpoint === "cleanup-run") return { status: null };
      if (endpoint === "preview-cancel") return { cancelled: false };
      return {};
    },
    download: async (endpoint, params) => {
      calls.push({ endpoint, params });
      return handlers.get(endpoint)?.shift()?.(params);
    },
  };
  const document = {
    getElementById: getElement,
    createElement: () => new Element("option"),
  };
  vm.runInNewContext(pageScript, {
    window: { AstrBotPluginPage: bridge },
    document,
    alert: (message) => alerts.push(message),
    console,
  });
  await new Promise(setImmediate);
  return {
    elements,
    getElement,
    alerts,
    calls,
    handlers,
    click: async (id) => {
      const element = getElement(id);
      if (!element.disabled) await element.onclick?.();
    },
    queue: (endpoint, handler) => {
      const queued = handlers.get(endpoint) || [];
      queued.push(handler);
      handlers.set(endpoint, queued);
    },
  };
}

async function testDefaultsAppliedOnlyOnInitialLoad() {
  const defaults = { text: "configured", emotion: "happy", translate: false };
  const page = await createPage(defaults);
  await page.click("plan");
  const body = page.calls.at(-1).body;
  assert.equal(body.text, defaults.text);
  assert.equal(body.emotion, defaults.emotion);
  assert.equal(body.translate, false);
  page.getElement("text").value = "edited";
  page.getElement("text").dispatch("input");
  page.getElement("translate").checked = true;
  await page.click("refreshDiagnostics");
  await page.click("plan");
  assert.equal(page.calls.at(-1).body.text, "edited");
  assert.equal(page.calls.at(-1).body.translate, true);
}

async function testFailedDownloadConsumesToken() {
  const page = await createPage();
  await page.click("plan");
  await page.click("generate");
  page.queue("preview-download", () => { throw new Error("download is unavailable"); });
  await page.click("download");
  assert.equal(page.getElement("download").disabled, true);
  assert.equal(page.getElement("download").hidden, true);
  await page.click("download");
  await page.click("plan");
  await page.click("generate");
  await page.click("download");
  assert.deepEqual(
    page.calls.filter(call => call.endpoint === "preview-download").map(call => call.params.token),
    ["download-1", "download-2"],
  );
}

async function testCanceledPreviewRequiresNewPlan() {
  const page = await createPage();
  await page.click("plan");
  let rejectGeneration;
  page.queue(
    "preview-generate",
    () => new Promise((_resolve, reject) => (rejectGeneration = reject)),
  );
  const generating = page.click("generate");
  await Promise.resolve();
  await page.click("cancel");
  rejectGeneration(new Error("preview cancelled"));
  await generating;

  assert.equal(page.getElement("generate").disabled, true);
  assert.match(page.alerts.at(-1), /preview cancelled/);
  await page.click("generate");
  assert.equal(
    page.calls.filter((call) => call.endpoint === "preview-generate").length,
    1,
  );
  await page.click("plan");
  await page.click("generate");
  assert.deepEqual(
    page.calls
      .filter((call) => call.endpoint === "preview-generate")
      .map((call) => call.body.confirmation),
    ["preview-1", "preview-2"],
  );
}

async function testTimeoutAndFailureRequireNewPlans() {
  for (const message of ["preview timed out", "provider returned no audio"]) {
    const page = await createPage();
    await page.click("plan");
    page.queue("preview-generate", () => {
      throw new Error(message);
    });
    await page.click("generate");
    assert.equal(page.getElement("generate").disabled, true);
    await page.click("generate");
    assert.equal(
      page.calls.filter((call) => call.endpoint === "preview-generate").length,
      1,
    );
    await page.click("plan");
    await page.click("generate");
    assert.deepEqual(
      page.calls
        .filter((call) => call.endpoint === "preview-generate")
        .map((call) => call.body.confirmation),
      ["preview-1", "preview-2"],
    );
  }
}

async function testBusyPreviewCanRetrySameConfirmation() {
  const page = await createPage();
  await page.click("plan");
  page.queue("preview-generate", () => {
    throw new Error("operation already running");
  });
  await page.click("generate");
  assert.equal(page.getElement("generate").disabled, false);
  await page.click("generate");
  assert.deepEqual(
    page.calls
      .filter((call) => call.endpoint === "preview-generate")
      .map((call) => call.body.confirmation),
    ["preview-1", "preview-1"],
  );
  assert.equal(page.getElement("download").hidden, false);
}

async function testStalePlanAndDuplicateDownloadStayBlocked() {
  const page = await createPage();
  await page.click("plan");
  page.getElement("text").value = "Changed after planning";
  page.getElement("text").dispatch("input");
  assert.equal(page.getElement("generate").disabled, true);
  assert.equal(page.getElement("download").hidden, true);
  await page.click("generate");
  assert.equal(
    page.calls.filter((call) => call.endpoint === "preview-generate").length,
    0,
  );
  await page.click("plan");
  await page.click("generate");
  await page.click("download");
  await page.click("download");
  assert.equal(page.getElement("download").disabled, true);
  assert.equal(
    page.calls.filter((call) => call.endpoint === "preview-generate").length,
    1,
  );
}

async function testBusyCleanupCanRetrySameConfirmation() {
  const page = await createPage();
  await page.click("cleanupPlan");
  page.queue("cleanup-run", () => {
    throw new Error("operation already running");
  });
  await page.click("cleanupRun");
  assert.equal(page.getElement("cleanupRun").disabled, false);
  await page.click("cleanupRun");
  assert.deepEqual(
    page.calls
      .filter((call) => call.endpoint === "cleanup-run")
      .map((call) => call.body.confirmation),
    ["cleanup-1", "cleanup-1"],
  );
}

async function testFailedCleanupRequiresNewPlan() {
  const page = await createPage();
  await page.click("cleanupPlan");
  page.queue("cleanup-run", () => {
    throw new Error("file registry unavailable");
  });
  await page.click("cleanupRun");
  assert.equal(page.getElement("cleanupRun").disabled, true);
  await page.click("cleanupRun");
  assert.equal(
    page.calls.filter((call) => call.endpoint === "cleanup-run").length,
    1,
  );
  await page.click("cleanupPlan");
  await page.click("cleanupRun");
  assert.deepEqual(
    page.calls
      .filter((call) => call.endpoint === "cleanup-run")
      .map((call) => call.body.confirmation),
    ["cleanup-1", "cleanup-2"],
  );
}

async function main() {
  const tests = [
    testDefaultsAppliedOnlyOnInitialLoad,
    testFailedDownloadConsumesToken,
    testCanceledPreviewRequiresNewPlan,
    testTimeoutAndFailureRequireNewPlans,
    testBusyPreviewCanRetrySameConfirmation,
    testStalePlanAndDuplicateDownloadStayBlocked,
    testBusyCleanupCanRetrySameConfirmation,
    testFailedCleanupRequiresNewPlan,
  ];
  for (const test of tests) await test();
  console.log(`Control page simulation: PASS (${tests.length} scenarios)`);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
