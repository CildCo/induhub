// Platform-owned output node for custom Node-RED drivers.
//
// The node writes a readings batch or a health snapshot straight to the local
// spool. The reliability worker publishes from that spool, so a broker outage
// never prevents the reading from being persisted first.
const fs = require("fs");
const path = require("path");

function writeAtomic(file, raw) {
  const tmp = `${file}.${process.pid}.${Math.random().toString(16).slice(2)}.tmp`;
  const fd = fs.openSync(tmp, "w", 0o600);
  try {
    fs.writeFileSync(fd, raw);
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  fs.renameSync(tmp, file);
}

module.exports = function (RED) {
  function InduHubOutNode(config) {
    RED.nodes.createNode(this, config);
    const node = this;
    const kind = config.kind === "health" ? "health" : "readings";
    const dataDir = process.env.DRIVER_HOST_DATA_DIR || "/data";
    const root = path.join(dataDir, "custom-spool");

    node.on("input", function (msg) {
      const payload = msg.payload;
      if (!payload || typeof payload !== "object") return;
      const id = Number(payload.driver_instance_id);
      if (!Number.isInteger(id) || id <= 0) {
        node.error("driver_instance_id is required", msg);
        return;
      }
      const base = path.join(root, String(id));
      const raw = JSON.stringify(payload);
      try {
        if (kind === "health") {
          const dir = path.join(base, "health");
          fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
          writeAtomic(path.join(dir, "latest.json"), raw);
          return;
        }
        const dir = path.join(base, "pending");
        fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
        const stamp = String(Date.now()).padStart(13, "0");
        const suffix = Math.random().toString(16).slice(2, 10);
        writeAtomic(path.join(dir, `${stamp}-${suffix}.json`), raw);
      } catch (err) {
        node.error(`spool write failed: ${err.message}`, msg);
      }
    });
  }

  RED.nodes.registerType("induhub-out", InduHubOutNode, {
    defaults: {
      name: { value: "" },
      kind: { value: "readings" },
      instance: { value: "" },
    },
    color: "#3f6f5f",
    category: "induhub",
    label: function () {
      return this.name || "InduHub 输出";
    },
  });
};
