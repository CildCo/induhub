import { api } from "./client";
import type { ApiList } from "./client";

/**
 * Tenant OIDC providers.
 *
 * The public directory and login URL are unauthenticated; the CRUD surface
 * lives under `/sso/providers` and requires `iam.user.write` at tenant scope.
 * The client secret is write-only: responses only report whether one exists.
 */

export interface SsoProviderSummary {
  id: number;
  code: string;
  name: string;
}

export interface SsoProvider {
  id: number;
  code: string;
  name: string;
  issuer: string;
  client_id: string;
  scopes: string;
  default_role_code: string | null;
  auto_create_users: boolean;
  enabled: boolean;
  has_client_secret: boolean;
  created_at: string;
  updated_at: string;
}

export interface SsoProviderCreateBody {
  code: string;
  name: string;
  issuer: string;
  client_id: string;
  client_secret: string;
  scopes: string;
  default_role_code: string | null;
  auto_create_users: boolean;
  enabled: boolean;
}

export interface SsoProviderUpdateBody {
  code?: string;
  name?: string;
  issuer?: string;
  client_id?: string;
  /** Omit or leave blank to keep the stored secret. */
  client_secret?: string;
  scopes?: string;
  default_role_code?: string | null;
  auto_create_users?: boolean;
  enabled?: boolean;
}

export interface SsoProviderTestResult {
  ok: boolean;
  issuer: string;
  authorization_endpoint: string | null;
  token_endpoint: string | null;
  error: string | null;
}

export interface SsoLoginResponse {
  authorization_url: string;
}

export const ssoApi = {
  /** Enabled providers for the current public tenant directory. */
  async publicProviders(signal?: AbortSignal): Promise<SsoProviderSummary[]> {
    const { data } = await api.get<ApiList<SsoProviderSummary>>(
      "/auth/sso/providers",
      { signal },
    );
    return data.items;
  },

  /** Resolve the provider's authorization URL for a browser redirect. */
  async loginUrl(
    id: number,
    next = "/overview",
    signal?: AbortSignal,
  ): Promise<string> {
    const { data } = await api.get<SsoLoginResponse>(
      `/auth/sso/${id}/login`,
      { params: { next }, signal },
    );
    return data.authorization_url;
  },

  async list(signal?: AbortSignal): Promise<SsoProvider[]> {
    const { data } = await api.get<ApiList<SsoProvider>>("/sso/providers", {
      signal,
    });
    return data.items;
  },

  async create(body: SsoProviderCreateBody): Promise<SsoProvider> {
    const { data } = await api.post<SsoProvider>("/sso/providers", body);
    return data;
  },

  async update(
    id: number,
    body: SsoProviderUpdateBody,
  ): Promise<SsoProvider> {
    const { data } = await api.put<SsoProvider>(
      `/sso/providers/${id}`,
      body,
    );
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/sso/providers/${id}`);
  },

  /** Discovery test; a failed discovery resolves with `ok: false`. */
  async test(id: number): Promise<SsoProviderTestResult> {
    const { data } = await api.post<SsoProviderTestResult>(
      `/sso/providers/${id}/test`,
    );
    return data;
  },
};
