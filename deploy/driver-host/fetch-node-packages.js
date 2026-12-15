// Fetch approved Node-RED node packages for one driver instance.
//
// Runs as an init container. It verifies the platform signature and SHA-256 of
// every bundle before extracting it into the emptyDir shared with Node-RED.
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const https = require("https");
const os = require("os");
const path = require("path");
const { execFileSync } = require("child_process");

const API = (process.env.INDUHUB_API_URL || "").replace(/\/$/, "");
const TOKEN = process.env.INDUHUB_COLLECTOR_TOKEN || "";
const INSTANCE_ID = (process.env.INDUHUB_DRIVER_INSTANCE_ID || "").trim();
const TARGET = process.env.INDUHUB_NODE_PACKAGE_DIR || "/opt/driver-extra-runtime";

function log(message) {
  process.stderr.write(`node-packages: ${message}\n`);
}

function fetchBuffer(url) {
  return new Promise((resolve, reject) => {
    const parsed = new URL(url);
    const client = parsed.protocol === "https:" ? https : http;
    const req = client.get(
      parsed,
      {
        headers: {
          "X-Collector-Token": TOKEN,
          Accept: "application/octet-stream, application/json",
        },
        timeout: 30000,
      },
      (res) => {
        if (res.statusCode !== 200) {
          res.resume();
          reject(new Error(`HTTP ${res.statusCode} for ${parsed.pathname}`));
          return;
        }
        const chunks = [];
        res.on("data", (chunk) => chunks.push(chunk));
        res.on("end", () => resolve(Buffer.concat(chunks)));
      },
    );
    req.on("timeout", () => req.destroy(new Error("request timeout")));
    req.on("error", reject);
  });
}

function verifyEntry(name) {
  if (!name) throw new Error("empty archive path");
  if (name.startsWith("/")) throw new Error(`absolute path ${name}`);
  if (name.split("/").includes("..")) throw new Error(`parent path ${name}`);
}

function extractBundle(file) {
  const names = execFileSync("tar", ["-tzf", file], { encoding: "utf8" });
  for (const name of names.split("\n")) {
    if (name.trim()) verifyEntry(name.trim());
  }
  const verbose = execFileSync("tar", ["-tvzf", file], { encoding: "utf8" });
  for (const line of verbose.split("\n")) {
    if (/^[lh]/.test(line.trim())) {
      throw new Error("archive contains links");
    }
  }
  execFileSync("tar", ["-xzf", file, "-C", TARGET], { stdio: "inherit" });
}

async function main() {
  if (!API || !TOKEN || !INSTANCE_ID) {
    throw new Error("API URL, collector token and instance id are required");
  }
  fs.mkdirSync(TARGET, { recursive: true, mode: 0o755 });
  for (const entry of fs.readdirSync(TARGET)) {
    fs.rmSync(path.join(TARGET, entry), { recursive: true, force: true });
  }
  fs.mkdirSync(path.join(TARGET, "node_modules"), {
    recursive: true,
    mode: 0o755,
  });
  const manifestUrl =
    `${API}/api/v1/internal/node-packages?instance_id=` +
    encodeURIComponent(INSTANCE_ID);
  const manifest = JSON.parse((await fetchBuffer(manifestUrl)).toString("utf8"));
  const packages = Array.isArray(manifest.packages) ? manifest.packages : [];
  if (!packages.length) {
    log("no approved packages for this instance");
    return;
  }
  if (!manifest.public_key_pem) {
    throw new Error("manifest is missing the signing public key");
  }
  for (const item of packages) {
    const url = String(item.url || "").startsWith("http")
      ? String(item.url)
      : API + String(item.url || "");
    const data = await fetchBuffer(url);
    const digest = crypto.createHash("sha256").update(data).digest();
    if (digest.toString("hex") !== item.sha256) {
      throw new Error(`checksum mismatch for ${item.name}`);
    }
    if (!item.signature) {
      throw new Error(`missing signature for ${item.name}`);
    }
    const valid = crypto.verify(
      null,
      digest,
      manifest.public_key_pem,
      Buffer.from(item.signature, "hex"),
    );
    if (!valid) {
      throw new Error(`signature mismatch for ${item.name}`);
    }
    const temp = path.join(
      os.tmpdir(),
      `induhub-node-package-${item.id}-${process.pid}.tar.gz`,
    );
    try {
      fs.writeFileSync(temp, data, { mode: 0o600 });
      extractBundle(temp);
    } finally {
      fs.rmSync(temp, { force: true });
    }
    log(`loaded ${item.name}@${item.version}`);
  }
}

main().catch((err) => {
  log(`failed: ${err.message}`);
  process.exit(1);
});
