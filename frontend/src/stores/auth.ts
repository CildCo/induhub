import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { api } from "../api/client";
import {
  ADMIN_LANDING,
  ADMIN_PERMISSIONS,
  PLATFORM_LANDING,
  TENANT_LANDING,
  TENANT_NAV_ITEMS,
} from "../navigation";

export interface MeScope {
  site_ids: number[] | null;
  asset_ids: number[] | null;
  device_ids: number[] | null;
  group_ids: number[] | null;
}

/** The `/api/v1/me` payload: identity, tenant, platform flag and grants. */
export interface Me {
  id: number;
  username: string;
  email: string | null;
  status: string;
  tenant_id: number | null;
  tenant_code: string | null;
  tenant_name: string | null;
  is_platform_admin: boolean;
  permissions: string[];
  scope: MeScope;
}

/**
 * Mirror of the backend `permission_covers`: `*` covers everything, an exact
 * grant covers itself, and `prefix.*` covers concrete scopes under `prefix.`
 * but never the global `*`.
 */
export function permissionCovers(granted: string, requested: string): boolean {
  if (granted === "*" || granted === requested) return true;
  return (
    granted.endsWith(".*") &&
    requested !== "*" &&
    requested.startsWith(granted.slice(0, -1))
  );
}

export const useAuthStore = defineStore("auth", () => {
  const token = ref(localStorage.getItem("induhub_token") ?? "");
  const user = ref<Me | null>(null);
  // Flips once the stored-token `/me` lookup has settled, successfully or
  // not, so the shell can avoid rendering a misleading "not signed in" state.
  const restored = ref(false);
  let restorePromise: Promise<void> | null = null;

  const permissions = computed<string[]>(() => user.value?.permissions ?? []);
  const tenantId = computed<number | null>(() => user.value?.tenant_id ?? null);
  const tenantCode = computed<string | null>(
    () => user.value?.tenant_code ?? null,
  );
  const isPlatformAdmin = computed<boolean>(
    () => user.value?.is_platform_admin ?? false,
  );
  const scope = computed<MeScope | null>(() => user.value?.scope ?? null);

  function can(code: string): boolean {
    return permissions.value.some((granted) =>
      permissionCovers(granted, code),
    );
  }

  function canAny(codes: readonly string[]): boolean {
    return codes.some((code) => can(code));
  }

  /**
   * Where this account belongs after login and when `/` or an unknown route
   * is opened: platform administrators only have the tenant console; tenant
   * users get the overview, else the first permitted rail destination.
   */
  const canEnterAdmin = computed<boolean>(
    () =>
      isPlatformAdmin.value ||
      ADMIN_PERMISSIONS.some((code) => can(code)),
  );

  const landingPath = computed<string>(() => {
    if (isPlatformAdmin.value) return PLATFORM_LANDING;
    if (can("overview.overview.read")) return TENANT_LANDING;
    const first = TENANT_NAV_ITEMS.find((item) => canAny(item.permissions));
    if (first) return first.to;
    if (canEnterAdmin.value) return ADMIN_LANDING;
    return "/forbidden";
  });

  async function me() {
    const response = await api.get<Me>("/me");
    user.value = response.data;
  }

  async function login(username: string, password: string) {
    const { data } = await api.post("/auth/login", { username, password });
    token.value = data.access_token;
    localStorage.setItem("induhub_token", data.access_token);
    await me();
  }

  /**
   * Repopulate `user` after a page reload with a stored token.
   * The axios interceptor clears the token and redirects on 401.
   */
  function restore() {
    if (!token.value || user.value) {
      restored.value = true;
      return Promise.resolve();
    }
    if (!restorePromise) {
      restorePromise = me()
        .catch(() => undefined)
        .finally(() => {
          restorePromise = null;
          restored.value = true;
        });
    }
    return restorePromise;
  }

  function logout() {
    token.value = "";
    user.value = null;
    restored.value = false;
    restorePromise = null;
    localStorage.removeItem("induhub_token");
  }

  return {
    token,
    user,
    restored,
    permissions,
    tenantId,
    tenantCode,
    isPlatformAdmin,
    canEnterAdmin,
    scope,
    landingPath,
    can,
    canAny,
    login,
    logout,
    me,
    restore,
  };
});
