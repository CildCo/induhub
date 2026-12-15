import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const root = join(process.cwd(), "src", "views");
const strict = process.argv.includes("--strict");

const bannedFont = /font-size:\s*(9|9\.5|10|10\.5|11|11\.5|12\.5|15)px/g;
const nativeControl = /<(select|input)[^>]*>/g;
const localButton =
  /\.(row-action|action-button|mini-action|toolbar-ghost|advanced-toggle)\s*\{/g;
const localTab = /\.(ops-tab|ops-tabs|audit-tabs|detail-tab|tab-button)\s*\{/g;
const undefinedToken = /var\(--(?:border|surface|surface-2|accent|radius-md)\)/g;
const dialogTag = /<el-dialog[^>]*>/g;
const dialogWidth = /width="(\d+)px"/g;
const allowedWidths = new Set(["480", "560", "640", "720", "920", "960"]);

const issues = [];

function walk(dir) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) walk(full);
    else if (entry.endsWith(".vue")) inspect(full);
  }
}

function inspect(file) {
  const text = readFileSync(file, "utf8");
  const rel = relative(process.cwd(), file).replaceAll("\\", "/");
  for (const match of text.matchAll(bannedFont)) {
    issues.push(`${rel}: banned font size ${match[0]}`);
  }
  for (const match of text.matchAll(nativeControl)) {
    const tag = match[0];
    // File pickers and local datetime inputs are deliberate native controls.
    if (/type="(?:file|datetime-local)"/.test(tag)) continue;
    const name = tag.startsWith("<select") ? "select" : "input";
    issues.push(`${rel}: native <${name}> control`);
  }
  for (const match of text.matchAll(localTab)) {
    issues.push(`${rel}: local tab style ${match[0]}`);
  }
  for (const match of text.matchAll(undefinedToken)) {
    issues.push(`${rel}: undefined token ${match[0]}`);
  }
  for (const match of text.matchAll(localButton)) {
    issues.push(`${rel}: local button class ${match[0]}`);
  }
  for (const tag of text.matchAll(dialogTag)) {
    const width = dialogWidth.exec(tag[0]);
    if (width && !allowedWidths.has(width[1])) {
      issues.push(`${rel}: non-standard dialog width ${width[1]}px`);
    }
    dialogWidth.lastIndex = 0;
  }
}

walk(root);

const counts = issues.reduce((acc, item) => {
  const kind = item.includes("font size")
    ? "font"
    : item.includes("native")
      ? "native"
      : item.includes("button class")
        ? "button"
        : "width";
  acc[kind] = (acc[kind] ?? 0) + 1;
  return acc;
}, {});

console.log("UI contract check", counts);
if (strict && issues.length > 0) {
  console.error(issues.slice(0, 80).join("\n"));
  process.exit(1);
}
