import { api } from "./client";
import { sitesApi as sitesListApi } from "./d2";
import type {
  ApiList,
  AuditEvent,
  Device,
  DriverHealth,
  DriverInstance,
  PagedResponse,
  Site,
} from "./client";

/* Re-export the shared shapes so views can take everything they need from
   this module without a second client import. Device, Site, DriverInstance,
   DriverHealth and AuditEvent come from the existing D2 surface. */
export type {
  ApiList,
  AuditEvent,
  Device,
  DriverHealth,
  DriverInstance,
  PagedResponse,
  Site,
} from "./client";

/* D3 shapes. `Asset.type_id` is nullable in the UI contract even though the
   current backend always resolves a type; keeping it nullable lets the tree
   render older rows and draft input without special cases. */

export interface Asset {
  id: number;
  site_id: number;
  parent_id: number | null;
  code: string;
  name: string;
  type_id: number | null;
  device_count?: number;
  children?: Asset[];
}

export type AssetAttributeSource = "static" | "telemetry";
export type AssetAttributeDataType = "number" | "string" | "boolean";

export interface AssetAttributeDefinition {
  id: number;
  type_id: number;
  code: string;
  name: string;
  data_type: AssetAttributeDataType;
  unit: string | null;
  source: AssetAttributeSource;
  required: boolean;
  sort_order: number;
}

export interface AssetAttributeDefinitionBody {
  code: string;
  name: string;
  data_type?: AssetAttributeDataType;
  unit?: string | null;
  source?: AssetAttributeSource;
  required?: boolean;
  sort_order?: number;
}

export interface AssetAttribute {
  id: number | null;
  definition_id: number;
  code: string;
  name: string;
  data_type: AssetAttributeDataType;
  unit: string | null;
  source: AssetAttributeSource;
  required: boolean;
  sort_order: number;
  value_text: string | null;
  device_id: number | null;
  device_code: string | null;
  device_name: string | null;
  point_code: string | null;
  point_name: string | null;
  latest_value: number | string | null;
  quality: number | null;
  received_ts: string | null;
  bindings?: Array<{ device_id: number; point_code: string }>;
  formula?: string | null;
  aggregate?: string;
}

export interface AssetAttributeValueBody {
  definition_id: number;
  value_text?: string | null;
  device_id?: number | null;
  point_code?: string | null;
  bindings?: Array<{ device_id: number; point_code: string }>;
  formula?: string | null;
  aggregate?: "first" | "sum" | "avg" | "min" | "max" | "count";
}

export interface AssetType {
  id: number;
  code: string;
  name: string;
}

export interface DeviceGroup {
  id: number;
  code: string;
  name: string;
  description: string | null;
  created_at: string;
}

export interface Driver {
  id: number;
  code: string;
  name: string;
  version: string;
  protocol: string;
  manifest: Record<string, unknown>;
  package_uri: string | null;
  checksum: string;
  status: string;
  created_at: string;
}

export interface User {
  id: number;
  username: string;
  email: string | null;
  status: string;
}

export interface Role {
  id: number;
  code: string;
  name: string;
  permissions: string[];
}

export interface IamGroup {
  id: number;
  name: string;
}

export interface ApiKey {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  expires_at: string | null;
  revoked: boolean;
}

export interface CreatedApiKey {
  id: number;
  key: string;
  prefix: string;
}

export interface Tenant {
  id: number;
  code: string;
  name: string;
  status: "active" | "disabled";
}

export type PermissionScope =
  | "tenant"
  | "site"
  | "asset"
  | "device"
  | "device_group";

/** Shared value shape for `ScopePicker` / role assignment bodies. */
export interface ScopeValue {
  scope_type: PermissionScope;
  scope_id: number | null;
}

/* Request payloads mirroring the backend schemas. */

export interface SiteCreateBody {
  code: string;
  name: string;
  timezone?: string;
}

export interface AssetCreateBody {
  site_id: number;
  parent_id?: number | null;
  code: string;
  name: string;
  type_id?: number | null;
  type?: string;
}

export interface AssetUpdateBody {
  parent_id?: number | null;
  name?: string;
  type_id?: number | null;
  type?: string;
}

export interface AssetTypeBody {
  code: string;
  name: string;
}

export interface DeviceGroupCreateBody {
  code: string;
  name: string;
  description?: string | null;
}

export interface DeviceGroupUpdateBody {
  code?: string;
  name?: string;
  description?: string | null;
}

export interface DriverCreateBody {
  manifest: Record<string, unknown>;
  package_uri?: string | null;
  checksum: string;
}

export interface InstanceCreateBody {
  driver_id: number;
  site_id?: number | null;
  name: string;
  config?: Record<string, unknown>;
}

export interface UserCreateBody {
  username: string;
  password: string;
  email?: string | null;
}

export interface UserUpdateBody {
  email?: string | null;
  status?: "active" | "disabled";
}

export interface PasswordResetBody {
  password: string;
}

/** A user's role binding as returned by `GET /users/{id}/roles`. */
export interface UserRoleAssignment {
  id: number;
  role_id: number;
  role_code: string;
  role_name: string;
  scope_type: string;
  scope_id: number | null;
}

export interface AssignRoleBody {
  role_id: number;
  scope_type?: PermissionScope;
  scope_id?: number | null;
}

export interface RoleCreateBody {
  code: string;
  name: string;
  permissions?: string[];
}

export interface RoleUpdateBody {
  name?: string;
  permissions?: string[];
}

export interface IamGroupCreateBody {
  name: string;
}

export interface ApiKeyCreateBody {
  name: string;
  scopes: string[];
  expires_at?: string | null;
}

export interface TenantCreateBody {
  code: string;
  name: string;
  admin_username: string;
  admin_password: string;
}

export interface TenantUpdateBody {
  name?: string;
  status?: "active" | "disabled";
}

function pageParams(page: number, pageSize: number): Record<string, number> {
  return { page, page_size: pageSize };
}

/* Sites: the read path stays in `d2.ts`; this module adds the create call the
   administration console needs and keeps a single `sitesApi` entry point.
   Views that need `create` must import `sitesApi` from here — the `d2.ts`
   export only has `list`, and neither module duplicates the list logic. */
export const sitesApi = {
  list: (signal?: AbortSignal): Promise<Site[]> => sitesListApi.list(signal),

  async create(body: SiteCreateBody): Promise<Site> {
    const { data } = await api.post<Site>("/sites", body);
    return data;
  },
};

export const assetsApi = {
  async tree(siteId: number, signal?: AbortSignal): Promise<Asset[]> {
    // The backend answers with a bare array here, not `{items}`.
    const { data } = await api.get<Asset[]>("/assets/tree", {
      params: { site_id: siteId },
      signal,
    });
    return data;
  },

  async all(signal?: AbortSignal): Promise<Asset[]> {
    const { data } = await api.get<ApiList<Asset>>("/assets", { signal });
    return data.items;
  },

  async attributes(
    assetId: number,
    signal?: AbortSignal,
  ): Promise<AssetAttribute[]> {
    const { data } = await api.get<ApiList<AssetAttribute>>(
      `/assets/${assetId}/attributes`,
      { signal },
    );
    return data.items;
  },

  async saveAttributes(
    assetId: number,
    items: AssetAttributeValueBody[],
  ): Promise<AssetAttribute[]> {
    const { data } = await api.put<ApiList<AssetAttribute>>(
      `/assets/${assetId}/attributes`,
      { items },
    );
    return data.items;
  },

  async definitions(
    typeId: number,
    signal?: AbortSignal,
  ): Promise<AssetAttributeDefinition[]> {
    const { data } = await api.get<ApiList<AssetAttributeDefinition>>(
      `/asset-types/${typeId}/attributes`,
      { signal },
    );
    return data.items;
  },

  async createDefinition(
    typeId: number,
    body: AssetAttributeDefinitionBody,
  ): Promise<AssetAttributeDefinition> {
    const { data } = await api.post<AssetAttributeDefinition>(
      `/asset-types/${typeId}/attributes`,
      body,
    );
    return data;
  },

  async updateDefinition(
    typeId: number,
    id: number,
    body: AssetAttributeDefinitionBody,
  ): Promise<AssetAttributeDefinition> {
    const { data } = await api.put<AssetAttributeDefinition>(
      `/asset-types/${typeId}/attributes/${id}`,
      body,
    );
    return data;
  },

  async removeDefinition(typeId: number, id: number): Promise<void> {
    await api.delete(`/asset-types/${typeId}/attributes/${id}`);
  },

  async create(body: AssetCreateBody): Promise<Asset> {
    const { data } = await api.post<Asset>("/assets", body);
    return data;
  },

  async update(
    id: number,
    body: AssetUpdateBody,
    signal?: AbortSignal,
  ): Promise<Asset> {
    const { data } = await api.put<Asset>(`/assets/${id}`, body, { signal });
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/assets/${id}`);
  },

  async types(signal?: AbortSignal): Promise<AssetType[]> {
    const { data } = await api.get<ApiList<AssetType>>("/asset-types", {
      signal,
    });
    return data.items;
  },

  async createType(body: AssetTypeBody): Promise<AssetType> {
    const { data } = await api.post<AssetType>("/asset-types", body);
    return data;
  },

  async updateType(id: number, body: AssetTypeBody): Promise<AssetType> {
    const { data } = await api.put<AssetType>(`/asset-types/${id}`, body);
    return data;
  },

  async removeType(id: number): Promise<void> {
    await api.delete(`/asset-types/${id}`);
  },
};

/* Device groups (not IAM user groups; those live on `iamApi.groups`). */
export const deviceGroupsApi = {
  async list(signal?: AbortSignal): Promise<DeviceGroup[]> {
    const { data } = await api.get<ApiList<DeviceGroup>>("/device-groups", {
      signal,
    });
    return data.items;
  },

  async create(body: DeviceGroupCreateBody): Promise<DeviceGroup> {
    const { data } = await api.post<DeviceGroup>("/device-groups", body);
    return data;
  },

  async update(
    id: number,
    body: DeviceGroupUpdateBody,
  ): Promise<DeviceGroup> {
    const { data } = await api.put<DeviceGroup>(
      `/device-groups/${id}`,
      body,
    );
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/device-groups/${id}`);
  },

  async members(id: number, signal?: AbortSignal): Promise<Device[]> {
    const { data } = await api.get<ApiList<Device>>(
      `/device-groups/${id}/members`,
      { signal },
    );
    return data.items;
  },

  async addMember(id: number, deviceId: number): Promise<void> {
    await api.post(`/device-groups/${id}/members`, { device_id: deviceId });
  },

  async removeMember(id: number, deviceId: number): Promise<void> {
    await api.delete(`/device-groups/${id}/members/${deviceId}`);
  },
};

export const driversApi = {
  async list(signal?: AbortSignal): Promise<Driver[]> {
    const { data } = await api.get<ApiList<Driver>>("/drivers", { signal });
    return data.items;
  },

  async get(id: number, signal?: AbortSignal): Promise<Driver> {
    const { data } = await api.get<Driver>(`/drivers/${id}`, { signal });
    return data;
  },

  async create(body: DriverCreateBody): Promise<Driver> {
    const { data } = await api.post<Driver>("/drivers", body);
    return data;
  },

  async instances(signal?: AbortSignal): Promise<DriverInstance[]> {
    const { data } = await api.get<ApiList<DriverInstance>>(
      "/driver-instances",
      { signal },
    );
    return data.items;
  },

  async instance(id: number, signal?: AbortSignal): Promise<DriverInstance> {
    const { data } = await api.get<DriverInstance>(
      `/driver-instances/${id}`,
      { signal },
    );
    return data;
  },

  async createInstance(body: InstanceCreateBody): Promise<DriverInstance> {
    const { data } = await api.post<DriverInstance>(
      "/driver-instances",
      body,
    );
    return data;
  },

  async start(id: number, signal?: AbortSignal): Promise<DriverInstance> {
    const { data } = await api.post<DriverInstance>(
      `/driver-instances/${id}/start`,
      null,
      { signal },
    );
    return data;
  },

  async stop(id: number, signal?: AbortSignal): Promise<DriverInstance> {
    const { data } = await api.post<DriverInstance>(
      `/driver-instances/${id}/stop`,
      null,
      { signal },
    );
    return data;
  },

  async health(id: number, signal?: AbortSignal): Promise<DriverHealth> {
    const { data } = await api.get<DriverHealth>(
      `/driver-instances/${id}/health`,
      { signal },
    );
    return data;
  },
};

export const iamApi = {
  async users(
    page: number,
    pageSize: number,
    signal?: AbortSignal,
  ): Promise<PagedResponse<User>> {
    const { data } = await api.get<PagedResponse<User>>("/users", {
      params: pageParams(page, pageSize),
      signal,
    });
    return data;
  },

  async createUser(body: UserCreateBody): Promise<User> {
    const { data } = await api.post<User>("/users", body);
    return data;
  },

  async updateUser(id: number, body: UserUpdateBody): Promise<User> {
    const { data } = await api.put<User>(`/users/${id}`, body);
    return data;
  },

  async resetPassword(id: number, body: PasswordResetBody): Promise<void> {
    await api.post(`/users/${id}/password`, body);
  },

  async userRoles(
    id: number,
    signal?: AbortSignal,
  ): Promise<UserRoleAssignment[]> {
    const { data } = await api.get<ApiList<UserRoleAssignment>>(
      `/users/${id}/roles`,
      { signal },
    );
    return data.items;
  },

  async removeUserRole(userId: number, relationId: number): Promise<void> {
    await api.delete(`/users/${userId}/roles/${relationId}`);
  },

  async assignRole(userId: number, body: AssignRoleBody): Promise<void> {
    await api.post(`/users/${userId}/roles`, body);
  },

  async roles(
    page: number,
    pageSize: number,
    signal?: AbortSignal,
  ): Promise<PagedResponse<Role>> {
    const { data } = await api.get<PagedResponse<Role>>("/roles", {
      params: pageParams(page, pageSize),
      signal,
    });
    return data;
  },

  async createRole(body: RoleCreateBody): Promise<Role> {
    const { data } = await api.post<Role>("/roles", body);
    return data;
  },

  async updateRole(id: number, body: RoleUpdateBody): Promise<Role> {
    const { data } = await api.put<Role>(`/roles/${id}`, body);
    return data;
  },

  async deleteRole(id: number): Promise<void> {
    await api.delete(`/roles/${id}`);
  },

  async groups(signal?: AbortSignal): Promise<IamGroup[]> {
    const { data } = await api.get<ApiList<IamGroup>>("/groups", { signal });
    return data.items;
  },

  async createGroup(body: IamGroupCreateBody): Promise<IamGroup> {
    const { data } = await api.post<IamGroup>("/groups", body);
    return data;
  },

  async addGroupMember(groupId: number, userId: number): Promise<void> {
    await api.post(`/groups/${groupId}/members`, { user_id: userId });
  },
};

export const apiKeysApi = {
  async list(signal?: AbortSignal): Promise<ApiKey[]> {
    const { data } = await api.get<ApiList<ApiKey>>("/api-keys", { signal });
    return data.items;
  },

  async create(body: ApiKeyCreateBody): Promise<CreatedApiKey> {
    const { data } = await api.post<CreatedApiKey>("/api-keys", body);
    return data;
  },

  async revoke(id: number): Promise<void> {
    await api.delete(`/api-keys/${id}`);
  },
};

export const auditApi = {
  async tenant(
    page: number,
    pageSize: number,
    signal?: AbortSignal,
  ): Promise<PagedResponse<AuditEvent>> {
    const { data } = await api.get<PagedResponse<AuditEvent>>(
      "/audit-events",
      { params: pageParams(page, pageSize), signal },
    );
    return data;
  },

  async verify(platform = false): Promise<{
    ok: boolean;
    checked: number;
    broken_at: number | null;
  }> {
    const { data } = await api.get(
      platform ? "/platform/audit-events/verify" : "/audit-events/verify",
    );
    return data;
  },

  async platform(
    page: number,
    pageSize: number,
    tenantId?: number | null,
    signal?: AbortSignal,
  ): Promise<PagedResponse<AuditEvent>> {
    const params: Record<string, number> = pageParams(page, pageSize);
    if (tenantId !== undefined && tenantId !== null) {
      params.tenant_id = tenantId;
    }
    const { data } = await api.get<PagedResponse<AuditEvent>>(
      "/platform/audit-events",
      { params, signal },
    );
    return data;
  },
};

export const tenantsApi = {
  async list(signal?: AbortSignal): Promise<Tenant[]> {
    const { data } = await api.get<ApiList<Tenant>>("/tenants", { signal });
    return data.items;
  },

  async create(body: TenantCreateBody): Promise<Tenant> {
    const { data } = await api.post<Tenant>("/tenants", body);
    return data;
  },

  async get(id: number, signal?: AbortSignal): Promise<Tenant> {
    const { data } = await api.get<Tenant>(`/tenants/${id}`, { signal });
    return data;
  },

  async update(id: number, body: TenantUpdateBody): Promise<Tenant> {
    const { data } = await api.put<Tenant>(`/tenants/${id}`, body);
    return data;
  },
};
