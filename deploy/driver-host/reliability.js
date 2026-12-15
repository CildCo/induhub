// Durable spool for custom Node-RED drivers.
//
// Custom flows publish readings and health on iot.internal.custom.*. This
// worker claims the per-instance collector lease, spools readings to disk
// before publishing, replays them after a broker outage, and adds buffer
// metrics to health so the platform can raise the same drop alarm as the
// Python collector. One spool directory exists per driver instance.
const fs = require("fs");
const path = require("path");
const http = require("http");
const https = require("https");
const os = require("os");

const READINGS_TARGET = "iot.internal.readings.batch";
const HEALTH_TARGET = "iot.internal.driver-health";
const LEASE_INTERVAL = 15000;
const FLUSH_INTERVAL = 5000;

function log(message) {
  process.stderr.write(`custom-spool: ${message}\n`);
}

function loadMqtt() {
  const candidates = [
    "/usr/src/node-red/node_modules/mqtt",
    path.join(__dirname, "node_modules", "mqtt"),
  ];
  for (const candidate of candidates) {
    try {
      return require(candidate);
    } catch (_) {
      // Try the next known location.
    }
  }
  return require("mqtt");
}

function readJson(file, fallback) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (_) {
    return fallback;
  }
}

function writeJsonAtomic(file, value) {
  const tmp = `${file}.${process.pid}.${Math.random().toString(16).slice(2)}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(value), { mode: 0o600 });
  fs.renameSync(tmp, file);
}

class CustomSpool {
  constructor(options) {
    this.apiUrl = (options.apiUrl || "").replace(/\/$/, "");
    this.token = options.token || "";
    this.owner =
      options.owner || process.env.INDUHUB_COLLECTOR_OWNER || os.hostname();
    this.dataDir = options.dataDir || "/data";
    this.root = path.join(this.dataDir, "custom-spool");
    this.broker = options.broker || "127.0.0.1";
    this.port = Number(options.port || 1883);
    this.clientId = `${options.clientId || "induhub-collector-host"}-spool`;
    this.maxBytes = Number(options.maxBytes || 64 * 1024 * 1024);
    this.maxFiles = Number(options.maxFiles || 20000);
    this.states = new Map();
    this.flushing = new Set();
    this.connected = false;
    this.client = null;
    this.leaseTimer = null;
    this.flushTimer = null;
  }

  start() {
    fs.mkdirSync(this.root, { recursive: true, mode: 0o700 });
    const credentials = readJson(process.env.DRIVER_HOST_MQTT_CREDS_FILE || "", {});
    const mqtt = loadMqtt();
    this.client = mqtt.connect({
      host: this.broker,
      port: this.port,
      clientId: this.clientId,
      username: credentials.user || undefined,
      password: credentials.password || undefined,
      clean: true,
      reconnectPeriod: 2000,
      connectTimeout: 10000,
    });
    this.client.on("connect", () => {
      this.connected = true;
      log(`mqtt connected to ${this.broker}:${this.port}`);
      for (const id of this.states.keys()) {
        this.flush(id);
        this.flushHealth(id);
      }
    });
    this.client.on("close", () => {
      if (this.connected) log("mqtt disconnected");
      this.connected = false;
    });
    this.client.on("error", (err) => log(`mqtt error: ${err.message}`));
    this.leaseTimer = setInterval(() => this.refreshLeases(), LEASE_INTERVAL);
    this.flushTimer = setInterval(() => {
      for (const id of this.states.keys()) {
        this.flush(id);
        this.flushHealth(id);
      }
    }, FLUSH_INTERVAL);
  }

  stop() {
    if (this.leaseTimer) clearInterval(this.leaseTimer);
    if (this.flushTimer) clearInterval(this.flushTimer);
    this.leaseTimer = null;
    this.flushTimer = null;
    if (this.client) {
      try {
        this.client.end(true);
      } catch (_) {
        // Ignore shutdown errors.
      }
    }
    this.client = null;
    this.connected = false;
  }

  setInstances(instances) {
    const wanted = new Set();
    for (const item of instances || []) {
      const id = Number(item && item.id);
      if (!Number.isInteger(id) || id <= 0) continue;
      wanted.add(id);
      if (!this.states.has(id)) this.states.set(id, this.loadState(id));
    }
    for (const id of [...this.states.keys()]) {
      if (!wanted.has(id)) {
        this.states.delete(id);
        this.removeInstance(id);
      }
    }
    if (wanted.size) this.refreshLeases();
  }

  instanceDir(id) {
    return path.join(this.root, String(id));
  }

  pendingDir(id) {
    return path.join(this.instanceDir(id), "pending");
  }

  stateFile(id) {
    return path.join(this.instanceDir(id), "state.json");
  }

  loadState(id) {
    const dir = this.pendingDir(id);
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    const saved = readJson(this.stateFile(id), {});
    const pending = [];
    let bytes = 0;
    for (const name of fs.readdirSync(dir).sort()) {
      if (!name.endsWith(".json")) continue;
      const file = path.join(dir, name);
      try {
        const size = fs.statSync(file).size;
        pending.push({ name, size });
        bytes += size;
      } catch (_) {
        // A file removed between listing and stat is already gone.
      }
    }
    return {
      active: false,
      dropped: Math.max(0, Number(saved.dropped) || 0),
      pending,
      bytes,
    };
  }

  removeInstance(id) {
    try {
      fs.rmSync(this.instanceDir(id), { recursive: true, force: true });
    } catch (err) {
      log(`remove spool ${id} failed: ${err.message}`);
    }
  }

  clearPending(id, state) {
    const dir = this.pendingDir(id);
    let removed = 0;
    for (const item of state.pending) {
      try {
        fs.unlinkSync(path.join(dir, item.name));
        removed += 1;
      } catch (_) {
        // Already gone.
      }
    }
    if (removed > 0) {
      log(`discarded ${removed} standby batches for instance ${id}`);
    }
    state.pending = [];
    state.bytes = 0;
    fs.rmSync(path.join(this.instanceDir(id), "health", "latest.json"), {
      force: true,
    });
  }

  persistDropped(id, state) {
    try {
      writeJsonAtomic(this.stateFile(id), { dropped: state.dropped });
    } catch (err) {
      log(`persist state ${id} failed: ${err.message}`);
    }
  }

  enforceLimit(id, state) {
    let changed = false;
    while (
      state.pending.length > this.maxFiles ||
      (state.bytes > this.maxBytes && state.pending.length > 0)
    ) {
      const oldest = state.pending.shift();
      try {
        fs.unlinkSync(path.join(this.pendingDir(id), oldest.name));
      } catch (_) {
        // Already gone.
      }
      state.bytes = Math.max(0, state.bytes - oldest.size);
      state.dropped += 1;
      changed = true;
    }
    if (changed) {
      log(
        `buffer full for instance ${id}: dropped=${state.dropped} depth=${state.pending.length}`,
      );
      this.persistDropped(id, state);
    }
  }

  rescan(id) {
    const state = this.states.get(id);
    if (!state) return;
    const dir = this.pendingDir(id);
    const pending = [];
    let bytes = 0;
    try {
      for (const name of fs.readdirSync(dir).sort()) {
        if (!name.endsWith(".json")) continue;
        try {
          const size = fs.statSync(path.join(dir, name)).size;
          pending.push({ name, size });
          bytes += size;
        } catch (_) {
          // A file removed between listing and stat is already gone.
        }
      }
    } catch (_) {
      return;
    }
    state.pending = pending;
    state.bytes = bytes;
    this.enforceLimit(id, state);
  }

  flushHealth(id) {
    const state = this.states.get(id);
    if (!state) return;
    const file = path.join(this.instanceDir(id), "health", "latest.json");
    if (!state.active) {
      fs.rmSync(file, { force: true });
      return;
    }
    if (!this.connected) return;
    let raw;
    try {
      raw = fs.readFileSync(file, "utf8");
    } catch (_) {
      return;
    }
    let payload;
    try {
      payload = JSON.parse(raw);
    } catch (_) {
      fs.rmSync(file, { force: true });
      return;
    }
    payload.metrics =
      payload.metrics && typeof payload.metrics === "object"
        ? payload.metrics
        : {};
    payload.metrics.buffer = {
      depth: state.pending.length,
      dropped: state.dropped,
      bytes: state.bytes,
      max_bytes: this.maxBytes,
    };
    this.publish(HEALTH_TARGET, JSON.stringify(payload))
      .then(() => {
        try {
          if (fs.readFileSync(file, "utf8") === raw) fs.rmSync(file);
        } catch (_) {
          // A newer health snapshot replaced this one.
        }
      })
      .catch(() => {});
  }

  publish(topic, raw) {
    return new Promise((resolve, reject) => {
      if (!this.client || !this.connected) {
        reject(new Error("mqtt not connected"));
        return;
      }
      this.client.publish(topic, raw, { qos: 1, retain: false }, (err) =>
        err ? reject(err) : resolve(),
      );
    });
  }

  async flush(id) {
    const state = this.states.get(id);
    if (!state || this.flushing.has(id)) return;
    this.rescan(id);
    if (!state.active || !this.connected || !state.pending.length) return;
    this.flushing.add(id);
    try {
      while (this.connected && state.active && state.pending.length) {
        const item = state.pending[0];
        const file = path.join(this.pendingDir(id), item.name);
        let raw;
        try {
          raw = fs.readFileSync(file, "utf8");
        } catch (_) {
          state.pending.shift();
          state.bytes = Math.max(0, state.bytes - item.size);
          continue;
        }
        try {
          JSON.parse(raw);
          await this.publish(READINGS_TARGET, raw);
        } catch (err) {
          if (err instanceof SyntaxError) {
            state.pending.shift();
            state.bytes = Math.max(0, state.bytes - item.size);
            state.dropped += 1;
            this.persistDropped(id, state);
            fs.rmSync(file, { force: true });
            continue;
          }
          log(`publish paused for instance ${id}: ${err.message}`);
          return;
        }
        try {
          fs.unlinkSync(file);
        } catch (_) {
          // A duplicate batch is still idempotent on the platform.
        }
        state.pending.shift();
        state.bytes = Math.max(0, state.bytes - item.size);
      }
    } finally {
      this.flushing.delete(id);
    }
  }

  async refreshLeases() {
    if (!this.apiUrl || !this.token) return;
    for (const id of this.states.keys()) {
      const active = await this.checkLease(id);
      const state = this.states.get(id);
      if (!state) continue;
      if (active === true) {
        state.active = true;
        this.flush(id);
        this.flushHealth(id);
      } else if (active === false) {
        state.active = false;
        this.clearPending(id, state);
      }
    }
  }

  checkLease(id) {
    return new Promise((resolve) => {
      const url = new URL(`${this.apiUrl}/api/v1/internal/custom-driver-config`);
      url.searchParams.set("instance_id", String(id));
      const client = url.protocol === "https:" ? https : http;
      const req = client.get(
        url,
        {
          headers: {
            "X-Collector-Token": this.token,
            "X-Collector-Owner": this.owner,
            Accept: "application/json",
          },
          timeout: 10000,
        },
        (res) => {
          res.resume();
          if (res.statusCode === 200) {
            resolve(true);
          } else if (res.statusCode === 409) {
            resolve(false);
          } else {
            resolve(null);
          }
        },
      );
      req.on("timeout", () => req.destroy(new Error("lease timeout")));
      req.on("error", () => resolve(null));
    });
  }
}

module.exports = { CustomSpool };
