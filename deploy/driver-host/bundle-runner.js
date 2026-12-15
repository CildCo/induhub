// Pull generated Node-RED flows from the platform and keep them in sync.
// In per-instance mode the editor's deployed flow is written back to the
// platform, which remains the source of truth for restarts.
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const https = require("https");
const { spawn } = require("child_process");
const { CustomSpool } = require("./reliability");

const API = (process.env.INDUHUB_API_URL || "").replace(/\/$/, "");
const TOKEN = process.env.INDUHUB_COLLECTOR_TOKEN || "";
const INSTANCE_ID = (process.env.INDUHUB_DRIVER_INSTANCE_ID || "").trim();
const DATA_DIR = process.env.DRIVER_HOST_DATA_DIR || "/data";
const BUNDLE_URL = INSTANCE_ID
  ? `${API}/api/v1/internal/collector-flows?instance_id=${encodeURIComponent(INSTANCE_ID)}`
  : `${API}/api/v1/internal/collector-flows`;
const NODE_RED_BIN = process.env.NODE_RED_BIN || "node-red";
const SETTINGS = `${DATA_DIR}/settings.js`;
const FLOWS = `${DATA_DIR}/flows.json`;
const INTERVAL = Math.max(5, Number(process.env.INDUHUB_BUNDLE_INTERVAL || 15)) * 1000;

if (!API) throw new Error("INDUHUB_API_URL is required");
if (!TOKEN) throw new Error("INDUHUB_COLLECTOR_TOKEN is required");

const spool = new CustomSpool({
  apiUrl: API,
  token: TOKEN,
  dataDir: DATA_DIR,
  broker: process.env.INDUHUB_INTERNAL_MQTT_BROKER || "127.0.0.1",
  port: process.env.INDUHUB_INTERNAL_MQTT_PORT || 1883,
  clientId: process.env.INDUHUB_INTERNAL_MQTT_CLIENT_ID || "induhub-collector-host",
  maxBytes: process.env.INDUHUB_CUSTOM_BUFFER_BYTES || 64 * 1024 * 1024,
  maxFiles: process.env.INDUHUB_CUSTOM_BUFFER_FILES || 20000,
});
spool.start();

let child = null;
let revision = null;
let stopping = false;
let suppressRestart = false;

function log(message) {
  process.stderr.write(`collector-host: ${message}\n`);
}

const FLOW_SYNC_INTERVAL = 3000;
const PLATFORM_BROKER_ID = "675a300c5387ef38";
let lastWrittenHash = null;
let lastSyncedHash = null;
let lastRejectedHash = null;
let lastAttemptHash = null;
let lastAttemptAt = 0;

function canonical(value) {
  if (Array.isArray(value)) {
    return "[" + value.map(canonical).join(",") + "]";
  }
  if (value && typeof value === "object") {
    return (
      "{" +
      Object.keys(value)
        .sort()
        .map((key) => JSON.stringify(key) + ":" + canonical(value[key]))
        .join(",") +
      "}"
    );
  }
  return JSON.stringify(value);
}

function stripBroker(flow) {
  return (Array.isArray(flow) ? flow : []).filter(
    (node) => node && node.id !== PLATFORM_BROKER_ID,
  );
}

function hashFlow(flow) {
  return crypto
    .createHash("sha256")
    .update(canonical(stripBroker(flow)))
    .digest("hex");
}

function readFlows() {
  try {
    const value = JSON.parse(fs.readFileSync(FLOWS, "utf8"));
    return Array.isArray(value) ? value : null;
  } catch (_) {
    return null;
  }
}

function putFlow(flow) {
  return new Promise((resolve, reject) => {
    const url = new URL(
      `${API}/api/v1/internal/driver-instances/${encodeURIComponent(
        INSTANCE_ID,
      )}/custom-flow`,
    );
    const client = url.protocol === "https:" ? https : http;
    const body = JSON.stringify({ flow: flow });
    const req = client.request(
      url,
      {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "Content-Length": Buffer.byteLength(body),
          "X-Collector-Token": TOKEN,
          Accept: "application/json",
        },
        timeout: 15000,
      },
      (res) => {
        let text = "";
        res.setEncoding("utf8");
        res.on("data", (chunk) => {
          text += chunk;
        });
        res.on("end", () => {
          if (res.statusCode >= 200 && res.statusCode < 300) {
            try {
              resolve(JSON.parse(text || "{}"));
            } catch (_) {
              resolve({});
            }
            return;
          }
          const error = new Error(`flow save HTTP ${res.statusCode}`);
          error.status = res.statusCode;
          reject(error);
        });
      },
    );
    req.on("timeout", () => req.destroy(new Error("flow save timeout")));
    req.on("error", reject);
    req.write(body);
    req.end();
  });
}

function syncEditorFlow() {
  if (!INSTANCE_ID || !child || !TOKEN) return;
  const flow = readFlows();
  if (!Array.isArray(flow)) return;
  const hash = hashFlow(flow);
  if (hash === lastWrittenHash || hash === lastRejectedHash) return;
  const now = Date.now();
  if (hash === lastAttemptHash && now - lastAttemptAt < 15000) return;
  lastAttemptHash = hash;
  lastAttemptAt = now;
  putFlow(stripBroker(flow))
    .then(() => {
      lastSyncedHash = hash;
      lastWrittenHash = hash;
      lastRejectedHash = null;
      log(`editor flow saved (${stripBroker(flow).length} nodes)`);
    })
    .catch((err) => {
      if (err.status === 422) {
        lastRejectedHash = hash;
        log("editor flow rejected by platform contract check");
        return;
      }
      log(`editor flow save failed: ${err.message}`);
    });
}

const initialFlow = readFlows();
if (initialFlow) {
  const initialHash = hashFlow(initialFlow);
  lastWrittenHash = initialHash;
  lastSyncedHash = initialHash;
}

function fetchBundle() {
  return new Promise((resolve, reject) => {
    const url = new URL(BUNDLE_URL);
    const client = url.protocol === "https:" ? https : http;
    const req = client.get(
      url,
      { headers: { "X-Collector-Token": TOKEN, Accept: "application/json" }, timeout: 10000 },
      (res) => {
        if (res.statusCode !== 200) {
          res.resume();
          reject(new Error(`bundle HTTP ${res.statusCode}`));
          return;
        }
        let body = "";
        res.setEncoding("utf8");
        res.on("data", (chunk) => { body += chunk; });
        res.on("end", () => {
          try { resolve(JSON.parse(body)); } catch (err) { reject(err); }
        });
      },
    );
    req.on("timeout", () => req.destroy(new Error("bundle timeout")));
    req.on("error", reject);
  });
}

function startNodeRed() {
  suppressRestart = false;
  child = spawn(NODE_RED_BIN, ["--settings", SETTINGS, "--userDir", DATA_DIR], {
    stdio: "inherit",
    env: process.env,
    detached: true,
  });
  child.on("exit", (code, signal) => {
    log(`node-red exited code=${code} signal=${signal}`);
    child = null;
    if (!stopping && !suppressRestart) setTimeout(() => startNodeRed(), 5000);
  });
}

function stopNodeRed() {
  return new Promise((resolve) => {
    if (!child) return resolve();
    const current = child;
    child = null;
    suppressRestart = true;
    const signal = (name) => {
      try {
        // The Node-RED launcher may exec a child node process; kill the whole
        // process group so no orphan keeps polling the PLC.
        process.kill(-current.pid, name);
      } catch (_) {
        try { current.kill(name); } catch (_) {}
      }
    };
    const timer = setTimeout(() => signal("SIGKILL"), 10000);
    current.once("exit", () => {
      clearTimeout(timer);
      signal("SIGKILL");
      resolve();
    });
    signal("SIGTERM");
  });
}

async function apply() {
  try {
    const bundle = await fetchBundle();
    if (Array.isArray(bundle.custom_instances)) {
      spool.setInstances(bundle.custom_instances);
    }
    if (bundle.revision === revision && child) return;
    const incomingHash = hashFlow(bundle.flows);
    const current = readFlows();
    const currentHash = current ? hashFlow(current) : null;
    if (
      child &&
      bundle.revision !== revision &&
      incomingHash === lastSyncedHash &&
      currentHash === incomingHash
    ) {
      revision = bundle.revision;
      log(`editor flow confirmed revision ${revision}`);
      return;
    }
    fs.writeFileSync(FLOWS, JSON.stringify(bundle.flows, null, 2), { mode: 0o600 });
    lastWrittenHash = incomingHash;
    lastSyncedHash = incomingHash;
    lastRejectedHash = null;
    revision = bundle.revision;
    const hasTabs = bundle.flows.some((node) => node.type === "tab");
    log(`applied revision ${revision} for ${INSTANCE_ID || 'all instances'} (${bundle.flows.length} nodes)`);
    if (!hasTabs) {
      if (child) await stopNodeRed();
      log("no active collectors; staying idle");
      return;
    }
    if (child) await stopNodeRed();
    startNodeRed();
  } catch (err) {
    log(`bundle fetch failed: ${err.message}`);
    if (!child) startNodeRed();
  }
}

process.on("SIGTERM", async () => {
  stopping = true;
  spool.stop();
  await stopNodeRed();
  process.exit(0);
});
process.on("SIGINT", async () => {
  stopping = true;
  spool.stop();
  await stopNodeRed();
  process.exit(0);
});

apply();
setInterval(apply, INTERVAL);
setInterval(syncEditorFlow, FLOW_SYNC_INTERVAL);
