import { reactive, toRefs } from "vue";

/**
 * Global appearance: theme (light / dark / control-room) and table density.
 *
 * State is module-level so every component sees the same values, and it is
 * applied as classes on <html> so the token overrides in tokens.css cascade
 * to every surface including Element Plus teleports. Persistence uses the
 * agreed localStorage keys; initAppearance() runs once at app start.
 */

export type AppearanceTheme = "light" | "dark" | "control";
export type AppearanceDensity = "comfortable" | "compact";

export const THEME_STORAGE_KEY = "induhub_theme";
export const DENSITY_STORAGE_KEY = "induhub_density";

const THEMES: AppearanceTheme[] = ["light", "dark", "control"];
const DENSITIES: AppearanceDensity[] = ["comfortable", "compact"];

const THEME_COLORS: Record<AppearanceTheme, string> = {
  light: "#1e3a8a",
  dark: "#0f172a",
  control: "#081321",
};

export interface AppearanceState {
  theme: AppearanceTheme;
  density: AppearanceDensity;
}

const state = reactive<AppearanceState>({
  theme: "light",
  density: "comfortable",
});

let initialized = false;

function readStorage(key: string): string | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.setItem(key, value);
  } catch {
    // Storage can be unavailable (private mode, quota); appearance still works.
  }
}

function readTheme(): AppearanceTheme {
  const stored = readStorage(THEME_STORAGE_KEY);
  return THEMES.includes(stored as AppearanceTheme)
    ? (stored as AppearanceTheme)
    : "light";
}

function readDensity(): AppearanceDensity {
  const stored = readStorage(DENSITY_STORAGE_KEY);
  return DENSITIES.includes(stored as AppearanceDensity)
    ? (stored as AppearanceDensity)
    : "comfortable";
}

/** Mirror state onto the document root; safe to call repeatedly. */
export function applyAppearance(): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.classList.toggle("theme-dark", state.theme === "dark");
  root.classList.toggle("theme-control", state.theme === "control");
  root.classList.toggle("density-compact", state.density === "compact");
  root.dataset.theme = state.theme;
  root.dataset.density = state.density;
  // Native controls (selects, date pickers, scrollbars) follow the theme too.
  root.style.colorScheme = state.theme === "light" ? "light" : "dark";
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", THEME_COLORS[state.theme]);
}

function persist(): void {
  writeStorage(THEME_STORAGE_KEY, state.theme);
  writeStorage(DENSITY_STORAGE_KEY, state.density);
}

/** Read stored preferences and apply them; call once before mounting the app. */
export function initAppearance(): AppearanceState {
  if (!initialized) {
    initialized = true;
    state.theme = readTheme();
    state.density = readDensity();
  }
  applyAppearance();
  return state;
}

export function useAppearance() {
  function setTheme(theme: AppearanceTheme): void {
    if (!THEMES.includes(theme)) return;
    state.theme = theme;
    persist();
    applyAppearance();
  }

  function setDensity(density: AppearanceDensity): void {
    if (!DENSITIES.includes(density)) return;
    state.density = density;
    persist();
    applyAppearance();
  }

  return { ...toRefs(state), setTheme, setDensity };
}
