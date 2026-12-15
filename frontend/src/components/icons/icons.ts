/**
 * Industrial icon set.
 *
 * Every glyph is drawn on a 24x24 grid with a 2px optical margin, 1.5px
 * strokes and flat industrial forms (tanks, pipe stubs, sensor heads, rack
 * lines). No external icon package and no emoji.
 */
export type IconName =
  | "tank"
  | "pump"
  | "sensor"
  | "gateway"
  | "edge"
  | "dashboard"
  | "valve"
  | "pipe"
  | "driver"
  | "command"
  | "shadow"
  | "group"
  | "tag"
  | "audit"
  | "overview"
  | "device"
  | "product"
  | "asset"
  | "system"
  | "search"
  | "bell"
  | "plus"
  | "check"
  | "alert"
  | "close"
  | "chevron-right"
  | "terminal";

/** SVG path `d` strings, rendered in order with a shared 1.5px stroke. */
export const icons: Record<IconName, string[]> = {
  tank: [
    "M6 8v9a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V8",
    "M6 8a6 4 0 0 1 12 0",
    "M6 13h12",
    "M9 19v3M15 19v3",
  ],
  pump: [
    "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14",
    "M12 9v3h3M12 12l-2.6 1.5M12 12l-2.6-1.5",
    "M12 2v3M12 19v3M10 2h4M10 22h4",
  ],
  sensor: [
    "M8 3h8v6a4 4 0 0 1-8 0V3z",
    "M12 13v6M9 21h6",
    "M17 6a4 4 0 0 1 0 7",
    "M19.5 4a8 8 0 0 1 0 11",
  ],
  gateway: [
    "M3 12h18v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-7z",
    "M7 12V5M5 5h4M17 12V5M15 5h4",
    "M6 16h2M11 16h2M16 16h2",
  ],
  edge: [
    "M4 8h16v9H4V8z",
    "M8 12h3v2H8z",
    "M14 11.5h3M14 14h3",
    "M12 8V4.5M9.5 4.5h5",
    "M7 17v3M17 17v3",
  ],
  dashboard: [
    "M3.5 4.5h17v15h-17z",
    "M3.5 9h17",
    "M7.5 12.5v4M12 11.5v5M16.5 13.5v3",
  ],
  valve: [
    "M3 9l9 3-9 3V9zM21 9l-9 3 9 3V9z",
    "M12 12V8",
    "M12 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
    "M9 5h6M12 2v6",
  ],
  pipe: ["M3 10h18v4H3v-4z", "M6 7v10M18 7v10"],
  driver: [
    "M7 7h10v10H7V7z",
    "M10 10h4v4h-4z",
    "M9 3v4M15 3v4M9 17v4M15 17v4M3 9h4M3 15h4M17 9h4M17 15h4",
  ],
  command: [
    "M5 3h14v18H5V3z",
    "M12 16V8M8 12l4-4 4 4",
  ],
  shadow: [
    "M9 3h12v12",
    "M3 9h12v12H3V9z",
    "M6 15h6",
  ],
  group: [
    "M8 4H4v4M16 4h4v4M4 16v4h4M20 16v4h-4",
    "M8 9.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3M15 7.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3M15 13.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3",
  ],
  tag: [
    "M3 3h9l9 9-9 9-9-9V3z",
    "M7 8a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3",
  ],
  audit: [
    "M6 3h8l4 4v14H6V3zM14 3v4h4",
    "M9 13l2 2 4-4",
    "M9 9h3",
  ],
  overview: [
    "M3 3h8v18H3V3z",
    "M13 3h8v8h-8V3z",
    "M13 13h8v8h-8V13z",
  ],
  device: [
    "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z",
    "M7 7h10v6H7V7z",
    "M8 17h3M15 17h1",
  ],
  product: [
    "M3 7l9-4 9 4-9 4-9-4z",
    "M3 7v10l9 4 9-4V7",
    "M12 11v10",
  ],
  asset: [
    "M12 3l9 5-9 5-9-5 9-5z",
    "M3 12l9 5 9-5",
    "M3 16l9 5 9-5",
  ],
  system: [
    "M4 6h16M4 12h16M4 18h16",
    "M9 4v4M15 10v4M7 16v4",
  ],
  search: [
    "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14",
    "M16 16l5 5",
  ],
  bell: [
    "M6 9a6 6 0 0 1 12 0v4l2 3H4l2-3V9z",
    "M10 19a2 2 0 0 0 4 0",
  ],
  plus: ["M12 5v14M5 12h14"],
  check: ["M5 12.5l4.5 4.5L19 7.5"],
  alert: ["M12 3l9 17H3L12 3z", "M12 9v5M12 17h.01"],
  close: ["M6 6l12 12M18 6L6 18"],
  "chevron-right": ["M9 5l7 7-7 7"],
  terminal: ["M3 4h18v16H3V4z", "M7 9l3 3-3 3M13 15h4"],
};
