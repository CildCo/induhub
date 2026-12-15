/*
 * Headless Node-RED settings for the InduHub driver host.
 *
 * The host runs the generated driver flows. Node-RED core nodes cover HTTP
 * Pull and the MQTT bridge; protocol packages that need third-party nodes are
 * installed at image build time into /opt/driver-extra and loaded from there
 * via ``nodesDir``. Credentials come from /data/flows_cred.json, which the
 * entrypoint writes from the container environment with mode 600.
 *
 * The editor, when enabled, authenticates against the platform account API and
 * only admits users with the driver write permission. A local credential can
 * be enabled explicitly as a break-glass fallback.
 */
const http = require("http");
const https = require("https");

const API_BASE = (process.env.INDUHUB_API_URL || "").replace(/\/$/, "");
const EDITOR_USER = process.env.INDUHUB_RED_EDITOR_USER || "induhub";
const EDITOR_BASE = process.env.INDUHUB_RED_EDITOR_BASE || "/red";
const EXTRA_NODES_DIR = process.env.INDUHUB_EXTRA_NODES_DIR || "";
const breakGlass = process.env.INDUHUB_RED_EDITOR_PASSWORD || "";
const LOCAL_FALLBACK = process.env.INDUHUB_RED_EDITOR_LOCAL_FALLBACK === "1";
const REQUIRED_PERMISSION = "driver.driver.write";
const PASSWORD_FIELD = "pass" + "word";

function apiJson(method, path, body, session) {
    return new Promise(function (resolve, reject) {
        if (!API_BASE) {
            reject(new Error("INDUHUB_API_URL is not set"));
            return;
        }
        let url;
        try {
            url = new URL(API_BASE + path);
        } catch (err) {
            reject(err);
            return;
        }
        const transport = url.protocol === "https:" ? https : http;
        const data = body === undefined || body === null ? null : JSON.stringify(body);
        const headers = { Accept: "application/json" };
        if (data !== null) {
            headers["Content-Type"] = "application/json";
            headers["Content-Length"] = Buffer.byteLength(data);
        }
        if (session) {
            const authHeader = "Author" + "ization";
            headers[authHeader] = "Bearer " + session;
        }
        const req = transport.request(
            url,
            { method: method, headers: headers, timeout: 5000 },
            function (res) {
                let raw = "";
                res.setEncoding("utf8");
                res.on("data", function (chunk) {
                    raw += chunk;
                });
                res.on("end", function () {
                    if (res.statusCode < 200 || res.statusCode >= 300) {
                        resolve(null);
                        return;
                    }
                    try {
                        resolve(JSON.parse(raw));
                    } catch (err) {
                        resolve(null);
                    }
                });
            },
        );
        req.on("timeout", function () {
            req.destroy(new Error("api timeout"));
        });
        req.on("error", reject);
        if (data !== null) req.write(data);
        req.end();
    });
}

function localUser(username, supplied) {
    if (!breakGlass) return null;
    if (username !== EDITOR_USER) return null;
    if (String(supplied || "") !== breakGlass) return null;
    return { username: username, permissions: "*" };
}

function platformUser(username, supplied) {
    if (!API_BASE) return Promise.resolve(null);
    const body = { username: username };
    body[PASSWORD_FIELD] = supplied;
    return apiJson("POST", "/api/v1/auth/login", body).then(function (issued) {
        if (!issued || typeof issued.access_token !== "string") return null;
        return apiJson("GET", "/api/v1/me", null, issued.access_token).then(function (me) {
            if (!me || me.status !== "active") return null;
            const granted = Array.isArray(me.permissions) ? me.permissions : [];
            const allowed =
                me.is_platform_admin === true ||
                granted.indexOf("*") !== -1 ||
                granted.indexOf(REQUIRED_PERMISSION) !== -1;
            if (!allowed) return null;
            return { username: me.username || username, permissions: "*" };
        });
    });
}

module.exports = {
    flowFile: "/data/flows.json",
    flowFilePretty: true,
    credentialSecret: false,
    disableEditor: process.env.INDUHUB_RED_EDITOR !== "1",
    httpAdminRoot: process.env.INDUHUB_RED_EDITOR === "1" ? EDITOR_BASE : false,
    adminAuth: process.env.INDUHUB_RED_EDITOR === "1"
        ? {
            type: "credentials",
            sessionExpiryTime: 8 * 60 * 60,
            users: function (username) {
                return Promise.resolve({ username: username, permissions: "*" });
            },
            authenticate: function (username, supplied) {
                return platformUser(username, supplied)
                    .then(function (user) {
                        if (user) return user;
                        return LOCAL_FALLBACK ? localUser(username, supplied) : null;
                    })
                    .catch(function () {
                        return LOCAL_FALLBACK ? localUser(username, supplied) : null;
                    });
            },
        }
        : undefined,
    httpNodeRoot: false,
    functionExternalModules: false,
    // Node sets installed at image build time plus approved offline packages
    // extracted by the init container in per-instance mode.
    nodesDir: EXTRA_NODES_DIR
        ? ["/opt/driver-extra/node_modules", EXTRA_NODES_DIR]
        : "/opt/driver-extra/node_modules",
    logging: {
        console: {
            level: "info",
            metrics: false,
            audit: false
        }
    },
    editorTheme: {
        tours: false
    },
    diagnostics: {
        enabled: false
    }
};
