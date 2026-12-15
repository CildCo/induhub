<template>
  <div data-testid="alarm-ops-page">
    <PageHeader
      title="告警运维"
      description="维护窗口可按设备/分组/站点/产品限定，并可阻断或要求审批写入；升级策略支持多级升级和值班表。"
    />

    <DetailTabs
      v-model="activeTab"
      :items="tabs"
      aria-label="告警运维分区"
    />

    <p v-if="message" class="action-banner is-success" role="status">{{ message }}</p>
    <p v-if="error" class="action-banner" role="alert">{{ error }}</p>

    <section v-if="activeTab === 'maintenance'" class="flat-surface">
      <header class="surface-head">
        <div>
          <h2 class="surface-title">维护窗口</h2>
          <span class="surface-meta">窗口内告警静默；写入策略可阻断或要求审批</span>
        </div>
        <AppButton v-if="canWrite" type="button" size="sm" variant="primary" @click="openWindow()">
          新增维护窗口
        </AppButton>
      </header>
      <p v-if="loading" class="table-state">正在加载…</p>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>名称</th><th>范围</th><th>开始</th><th>结束</th><th>写入</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in windows" :key="item.id">
              <td><strong>{{ item.name }}</strong></td>
              <td class="muted">{{ scopeLabel(item) }}</td>
              <td class="muted">{{ formatTime(item.starts_at) }}</td>
              <td class="muted">{{ formatTime(item.ends_at) }}</td>
              <td><StatusText :label="writePolicyLabel(item.write_policy)" :tone="item.write_policy === 'allow' ? 'neutral' : 'warning'" /></td>
              <td><StatusText :label="windowState(item)" :tone="windowTone(item)" /></td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton v-if="canWrite" type="button" size="sm" @click="openWindow(item)">编辑</AppButton>
                  <AppButton v-if="canWrite" type="button" size="sm" @click="removeWindow(item)">删除</AppButton>
                </div>
              </td>
            </tr>
            <tr v-if="windows.length === 0"><td colspan="7" class="muted">暂无维护窗口</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-else-if="activeTab === 'escalation'" class="flat-surface">
      <header class="surface-head">
        <div>
          <h2 class="surface-title">升级策略</h2>
          <span class="surface-meta">按层级依次升级；可引用值班表通道</span>
        </div>
        <AppButton v-if="canWrite" type="button" size="sm" variant="primary" @click="openPolicy()">
          新增升级策略
        </AppButton>
      </header>
      <p v-if="loading" class="table-state">正在加载…</p>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>名称</th><th>层级</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in policies" :key="item.id">
              <td><strong>{{ item.name }}</strong></td>
              <td class="muted">
                <span v-for="level in item.levels" :key="level.level" class="level-chip">
                  L{{ level.level }} · {{ level.after_minutes }} 分钟 ·
                  {{ level.use_on_call ? "值班表" : channelNames(level.channel_ids) }}
                </span>
              </td>
              <td><StatusText :label="item.enabled ? '启用' : '停用'" :tone="item.enabled ? 'online' : 'neutral'" /></td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton v-if="canWrite" type="button" size="sm" @click="openPolicy(item)">编辑</AppButton>
                  <AppButton v-if="canWrite" type="button" size="sm" @click="removePolicy(item)">删除</AppButton>
                </div>
              </td>
            </tr>
            <tr v-if="policies.length === 0"><td colspan="4" class="muted">暂无升级策略</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-else-if="activeTab === 'on-call'" class="flat-surface">
      <header class="surface-head">
        <div>
          <h2 class="surface-title">值班表</h2>
          <span class="surface-meta">升级层级开启“使用值班表”时，按当前时间段取通道</span>
        </div>
        <AppButton v-if="canWrite" type="button" size="sm" variant="primary" @click="openOnCall()">
          新增值班表
        </AppButton>
      </header>
      <p v-if="loading" class="table-state">正在加载…</p>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>名称</th><th>通道</th><th>开始</th><th>结束</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in onCallRows" :key="item.id">
              <td><strong>{{ item.name }}</strong></td>
              <td class="muted">{{ channelNames(item.channel_ids) }}</td>
              <td class="muted">{{ formatTime(item.starts_at) }}</td>
              <td class="muted">{{ formatTime(item.ends_at) }}</td>
              <td><StatusText :label="onCallState(item)" :tone="onCallState(item) === '进行中' ? 'warning' : 'neutral'" /></td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton v-if="canWrite" type="button" size="sm" @click="openOnCall(item)">编辑</AppButton>
                  <AppButton v-if="canWrite" type="button" size="sm" @click="removeOnCall(item)">删除</AppButton>
                </div>
              </td>
            </tr>
            <tr v-if="onCallRows.length === 0"><td colspan="6" class="muted">暂无值班表</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section v-else class="flat-surface">
      <header class="surface-head">
        <div>
          <h2 class="surface-title">通知投递</h2>
          <span class="surface-meta">最近 {{ delivery.hours }} 小时</span>
        </div>
        <AppButton size="sm" @click="loadDelivery">刷新</AppButton>
      </header>
      <div class="delivery-cards">
        <div class="delivery-card"><span>总数</span><strong>{{ delivery.total }}</strong></div>
        <div class="delivery-card"><span>待发送</span><strong>{{ delivery.by_status.pending ?? 0 }}</strong></div>
        <div class="delivery-card"><span>成功</span><strong>{{ delivery.by_status.sent ?? 0 }}</strong></div>
        <div class="delivery-card"><span>失败</span><strong>{{ delivery.by_status.failed ?? 0 }}</strong></div>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>通道</th><th>状态</th><th>数量</th></tr></thead>
          <tbody>
            <template v-for="row in delivery.by_channel" :key="row.id">
              <tr v-for="(count, status) in row.counts" :key="`${row.id}-${status}`">
                <td>{{ row.name }}</td>
                <td class="muted">{{ status }}</td>
                <td>{{ count }}</td>
              </tr>
            </template>
            <tr v-if="delivery.by_channel.length === 0"><td colspan="3" class="muted">暂无投递记录</td></tr>
          </tbody>
        </table>
      </div>
      <h3 class="surface-title delivery-subtitle">最近失败</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>时间</th><th>通道</th><th>告警</th><th>尝试</th><th>错误</th></tr></thead>
          <tbody>
            <tr v-for="item in delivery.recent_failures" :key="item.id">
              <td class="muted">{{ formatTime(item.created_at) }}</td>
              <td>{{ item.channel }}</td>
              <td class="muted">{{ item.message }}</td>
              <td>{{ item.attempts }}</td>
              <td class="muted">{{ item.error || "—" }}</td>
            </tr>
            <tr v-if="delivery.recent_failures.length === 0"><td colspan="5" class="muted">暂无失败</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <AppDialog v-model="windowOpen" :title="windowForm.id ? '编辑维护窗口' : '新增维护窗口'" size="md">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名称">
          <el-input v-model="windowForm.name" placeholder="例如 年度检修" />
        </el-form-item>
        <el-form-item label="范围">
          <el-select v-model="windowForm.scope_type" style="width: 100%">
            <el-option label="整个租户" value="tenant" />
            <el-option label="指定设备" value="device" />
            <el-option label="设备分组" value="group" />
            <el-option label="站点" value="site" />
            <el-option label="产品" value="product" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="windowForm.scope_type !== 'tenant'" label="范围对象">
          <el-select v-model="windowForm.scope_id" filterable placeholder="选择对象" style="width: 100%">
            <el-option
              v-for="option in scopeOptions"
              :key="option.id"
              :label="option.label"
              :value="option.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间">
          <input v-model="windowForm.starts_at" class="native-datetime" type="datetime-local" />
        </el-form-item>
        <el-form-item label="结束时间">
          <input v-model="windowForm.ends_at" class="native-datetime" type="datetime-local" />
        </el-form-item>
        <el-form-item label="写入策略">
          <el-select v-model="windowForm.write_policy" style="width: 100%">
            <el-option label="允许写入" value="allow" />
            <el-option label="禁止写入" value="block" />
            <el-option label="需要审批" value="approval" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="windowForm.enabled" />
        </el-form-item>
        <p v-if="dialogError" class="form-error" role="alert">{{ dialogError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="windowOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="saving" @click="saveWindow">保存</AppButton>
      </template>
    </AppDialog>

    <AppDialog v-model="policyOpen" :title="policyForm.id ? '编辑升级策略' : '新增升级策略'" size="md">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名称">
          <el-input v-model="policyForm.name" placeholder="例如 15 分钟未确认升级" />
        </el-form-item>
        <div v-for="(level, index) in policyForm.levels" :key="index" class="level-editor">
          <header class="level-head">
            <strong>第 {{ index + 1 }} 级</strong>
            <AppButton v-if="policyForm.levels.length > 1" size="sm" @click="removeLevel(index)">移除</AppButton>
          </header>
          <el-form-item label="等待分钟">
            <el-input-number v-model="level.after_minutes" :min="1" :max="1440" />
          </el-form-item>
          <el-form-item label="告警级别">
            <el-select v-model="level.severities" multiple clearable placeholder="留空表示全部" style="width: 100%">
              <el-option label="提示" value="info" />
              <el-option label="警告" value="warning" />
              <el-option label="严重" value="critical" />
            </el-select>
          </el-form-item>
          <el-form-item label="通知通道">
            <el-select v-model="level.channel_ids" multiple placeholder="选择通道" style="width: 100%">
              <el-option v-for="channel in channels" :key="channel.id" :label="channel.name" :value="channel.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="使用当前值班表">
            <el-switch v-model="level.use_on_call" />
          </el-form-item>
        </div>
        <AppButton v-if="policyForm.levels.length < 5" size="sm" @click="addLevel">增加层级</AppButton>
        <el-form-item label="启用">
          <el-switch v-model="policyForm.enabled" />
        </el-form-item>
        <p v-if="dialogError" class="form-error" role="alert">{{ dialogError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="policyOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="saving" @click="savePolicy">保存</AppButton>
      </template>
    </AppDialog>

    <AppDialog v-model="onCallOpen" :title="onCallForm.id ? '编辑值班表' : '新增值班表'" size="md">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名称">
          <el-input v-model="onCallForm.name" placeholder="例如 夜班" />
        </el-form-item>
        <el-form-item label="通知通道">
          <el-select v-model="onCallForm.channel_ids" multiple placeholder="选择通道" style="width: 100%">
            <el-option v-for="channel in channels" :key="channel.id" :label="channel.name" :value="channel.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间">
          <input v-model="onCallForm.starts_at" class="native-datetime" type="datetime-local" />
        </el-form-item>
        <el-form-item label="结束时间">
          <input v-model="onCallForm.ends_at" class="native-datetime" type="datetime-local" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="onCallForm.enabled" />
        </el-form-item>
        <p v-if="dialogError" class="form-error" role="alert">{{ dialogError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="onCallOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="saving" @click="saveOnCall">保存</AppButton>
      </template>
    </AppDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import DetailTabs from "../../components/common/DetailTabs.vue";
import StatusText from "../../components/common/StatusText.vue";
import { AppButton, AppDialog } from "../../components/ui";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { errorMessage } from "../../api/errors";
import { devicesApi, productsApi } from "../../api/d2";
import { deviceGroupsApi, sitesApi } from "../../api/d3";
import {
  alarmOpsApi,
  type ChannelOption,
  type DeliverySummary,
  type EscalationPolicy,
  type MaintenanceWindow,
  type OnCallSchedule,
} from "../../api/alarmOps";
import { iamApi } from "../../api/d3";

const auth = useAuthStore();
const canWrite = auth.can("alarm.alarm.write");
const tabs = [
  { key: "maintenance", label: "维护窗口" },
  { key: "escalation", label: "升级策略" },
  { key: "on-call", label: "值班表" },
];
const activeTab = ref("maintenance");
const windows = ref<MaintenanceWindow[]>([]);
const policies = ref<EscalationPolicy[]>([]);
const onCallRows = ref<OnCallSchedule[]>([]);
const users = ref<Array<{ id: number; username: string }>>([]);
const delivery = ref<DeliverySummary>({
  hours: 24, total: 0, by_status: {}, by_channel: [], recent_failures: [],
});
const channels = ref<ChannelOption[]>([]);
const devices = ref<Array<{ id: number; code: string; name: string }>>([]);
const groups = ref<Array<{ id: number; code: string; name: string }>>([]);
const sites = ref<Array<{ id: number; code: string; name: string }>>([]);
const products = ref<Array<{ id: number; code: string; name: string }>>([]);
const loading = ref(true);
const saving = ref(false);
const message = ref("");
const error = ref("");
const dialogError = ref("");
const windowOpen = ref(false);
const policyOpen = ref(false);
const onCallOpen = ref(false);

const windowForm = reactive({
  id: 0,
  name: "",
  starts_at: "",
  ends_at: "",
  scope_type: "tenant" as MaintenanceWindow["scope_type"],
  scope_id: null as number | null,
  write_policy: "allow" as MaintenanceWindow["write_policy"],
  enabled: true,
});
const policyForm = reactive({
  id: 0,
  name: "",
  levels: [] as Array<{
    after_minutes: number;
    channel_ids: number[];
    severities: string[];
    use_on_call: boolean;
  }>,
  enabled: true,
});
const onCallForm = reactive({
  id: 0,
  name: "",
  user_id: null as number | null,
  channel_ids: [] as number[],
  starts_at: "",
  ends_at: "",
  enabled: true,
});

const scopeOptions = computed(() => {
  const source =
    windowForm.scope_type === "device"
      ? devices.value
      : windowForm.scope_type === "group"
        ? groups.value
        : windowForm.scope_type === "site"
          ? sites.value
          : products.value;
  return source.map((item) => ({
    id: item.id,
    label: item.name ? `${item.name} (${item.code})` : item.code,
  }));
});

function formatTime(value: string) {
  return new Date(value).toLocaleString();
}
function toLocalInput(value: string) {
  const date = new Date(value);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function toIso(value: string) {
  return new Date(value).toISOString();
}
function windowState(item: MaintenanceWindow) {
  const now = Date.now();
  if (!item.enabled) return "已停用";
  if (new Date(item.starts_at).getTime() > now) return "未开始";
  if (new Date(item.ends_at).getTime() < now) return "已结束";
  return "进行中";
}
function windowTone(item: MaintenanceWindow) {
  return windowState(item) === "进行中" ? "warning" : "neutral";
}
function onCallState(item: OnCallSchedule) {
  const now = Date.now();
  if (!item.enabled) return "已停用";
  if (new Date(item.starts_at).getTime() > now) return "未开始";
  if (new Date(item.ends_at).getTime() < now) return "已结束";
  return "进行中";
}
function writePolicyLabel(value: MaintenanceWindow["write_policy"]) {
  if (value === "block") return "禁止写入";
  if (value === "approval") return "写入审批";
  return "允许";
}
function channelNames(ids: number[]) {
  const names = ids
    .map((id) => channels.value.find((item) => item.id === id)?.name)
    .filter(Boolean);
  return names.length ? names.join("、") : "—";
}
function scopeLabel(item: MaintenanceWindow) {
  if (item.scope_type === "tenant") return "整个租户";
  const source =
    item.scope_type === "device"
      ? devices.value
      : item.scope_type === "group"
        ? groups.value
        : item.scope_type === "site"
          ? sites.value
          : products.value;
  const found = source.find((row) => row.id === item.scope_id);
  return found ? `${scopeName(item.scope_type)}：${found.name || found.code}` : `${scopeName(item.scope_type)} #${item.scope_id}`;
}
function scopeName(type: MaintenanceWindow["scope_type"]) {
  return { tenant: "租户", device: "设备", group: "分组", site: "站点", product: "产品" }[type];
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [
      windowRows,
      policyRows,
      onCallData,
      channelRows,
      deviceRows,
      groupRows,
      siteRows,
      productRows,
      userPage,
    ] = await Promise.all([
      alarmOpsApi.windows(),
      alarmOpsApi.policies(),
      alarmOpsApi.onCall(),
      alarmOpsApi.channels(),
      devicesApi.list(),
      deviceGroupsApi.list(),
      sitesApi.list(),
      productsApi.list(),
      iamApi.users(1, 100).catch(() => ({ items: [], total: 0 })),
    ]);
    windows.value = windowRows;
    policies.value = policyRows;
    onCallRows.value = onCallData;
    channels.value = channelRows;
    devices.value = deviceRows;
    groups.value = groupRows;
    sites.value = siteRows;
    products.value = productRows;
    users.value = userPage.items;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}

function openWindow(item?: MaintenanceWindow) {
  dialogError.value = "";
  Object.assign(windowForm, {
    id: item?.id ?? 0,
    name: item?.name ?? "",
    starts_at: item ? toLocalInput(item.starts_at) : "",
    ends_at: item ? toLocalInput(item.ends_at) : "",
    scope_type: item?.scope_type ?? "tenant",
    scope_id: item?.scope_id ?? null,
    write_policy: item?.write_policy ?? "allow",
    enabled: item?.enabled ?? true,
  });
  windowOpen.value = true;
}
async function saveWindow() {
  saving.value = true;
  dialogError.value = "";
  try {
    const body = {
      name: windowForm.name,
      starts_at: toIso(windowForm.starts_at),
      ends_at: toIso(windowForm.ends_at),
      scope_type: windowForm.scope_type,
      scope_id: windowForm.scope_type === "tenant" ? null : windowForm.scope_id,
      write_policy: windowForm.write_policy,
      enabled: windowForm.enabled,
    };
    if (windowForm.id) await alarmOpsApi.updateWindow(windowForm.id, body);
    else await alarmOpsApi.createWindow(body);
    windowOpen.value = false;
    message.value = "维护窗口已保存";
    await load();
  } catch (err) {
    dialogError.value = errorMessage(err);
  } finally {
    saving.value = false;
  }
}
async function removeWindow(item: MaintenanceWindow) {
  if (!(await confirmDestructive(`删除维护窗口 ${item.name}？`, "删除维护窗口"))) return;
  try {
    await alarmOpsApi.deleteWindow(item.id);
    message.value = "维护窗口已删除";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

function blankLevel() {
  return {
    after_minutes: 15,
    channel_ids: [] as number[],
    severities: [] as string[],
    use_on_call: false,
  };
}
function openPolicy(item?: EscalationPolicy) {
  dialogError.value = "";
  policyForm.id = item?.id ?? 0;
  policyForm.name = item?.name ?? "";
  policyForm.enabled = item?.enabled ?? true;
  policyForm.levels = item?.levels?.length
    ? item.levels.map((level) => ({
        after_minutes: level.after_minutes,
        channel_ids: [...level.channel_ids],
        severities: [...level.severities],
        use_on_call: level.use_on_call,
      }))
    : [blankLevel()];
  policyOpen.value = true;
}
function addLevel() {
  policyForm.levels.push(blankLevel());
}
function removeLevel(index: number) {
  policyForm.levels.splice(index, 1);
}
async function savePolicy() {
  saving.value = true;
  dialogError.value = "";
  try {
    const body = {
      name: policyForm.name,
      levels: policyForm.levels,
      enabled: policyForm.enabled,
    };
    if (policyForm.id) await alarmOpsApi.updatePolicy(policyForm.id, body);
    else await alarmOpsApi.createPolicy(body);
    policyOpen.value = false;
    message.value = "升级策略已保存";
    await load();
  } catch (err) {
    dialogError.value = errorMessage(err);
  } finally {
    saving.value = false;
  }
}
async function removePolicy(item: EscalationPolicy) {
  if (!(await confirmDestructive(`删除升级策略 ${item.name}？`, "删除升级策略"))) return;
  try {
    await alarmOpsApi.deletePolicy(item.id);
    message.value = "升级策略已删除";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

function openOnCall(item?: OnCallSchedule) {
  dialogError.value = "";
  Object.assign(onCallForm, {
    id: item?.id ?? 0,
    name: item?.name ?? "",
    user_id: item?.user_id ?? null,
    channel_ids: item?.channel_ids ?? [],
    starts_at: item ? toLocalInput(item.starts_at) : "",
    ends_at: item ? toLocalInput(item.ends_at) : "",
    enabled: item?.enabled ?? true,
  });
  onCallOpen.value = true;
}
async function saveOnCall() {
  saving.value = true;
  dialogError.value = "";
  try {
    const body = {
      name: onCallForm.name,
      user_id: onCallForm.user_id,
      channel_ids: onCallForm.channel_ids,
      starts_at: toIso(onCallForm.starts_at),
      ends_at: toIso(onCallForm.ends_at),
      enabled: onCallForm.enabled,
    };
    if (onCallForm.id) await alarmOpsApi.updateOnCall(onCallForm.id, body);
    else await alarmOpsApi.createOnCall(body);
    onCallOpen.value = false;
    message.value = "值班表已保存";
    await load();
  } catch (err) {
    dialogError.value = errorMessage(err);
  } finally {
    saving.value = false;
  }
}
async function removeOnCall(item: OnCallSchedule) {
  if (!(await confirmDestructive(`删除值班表 ${item.name}？`, "删除值班表"))) return;
  try {
    await alarmOpsApi.deleteOnCall(item.id);
    message.value = "值班表已删除";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

async function loadDelivery() {
  try {
    delivery.value = await alarmOpsApi.deliverySummary(24);
  } catch (err) {
    error.value = errorMessage(err);
  }
}

onMounted(async () => {
  await load();
  await loadDelivery();
});
</script>

<style scoped>
.flat-surface {
  margin-top: 16px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--card);
}
.surface-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.surface-title {
  margin: 0;
  font-size: var(--text-lg);
}
.surface-meta {
  color: var(--muted);
  font-size: var(--text-sm);
}
.table-scroll {
  overflow-x: auto;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}
.data-table th,
.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
  text-align: left;
}
.data-table th {
  color: var(--muted);
  font-weight: 500;
}
.muted {
  color: var(--muted);
}
.level-chip {
  display: inline-block;
  margin: 2px 8px 2px 0;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
}
.level-editor {
  padding: 10px;
  margin-bottom: 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}
.level-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.delivery-cards {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}
.delivery-card {
  display: flex;
  justify-content: space-between;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-muted);
  font-size: var(--text-sm);
}
.delivery-card strong {
  font-size: var(--text-lg);
}
.delivery-subtitle {
  margin-top: 18px;
}
.action-banner {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--surface-muted);
  color: var(--color-danger);
  font-size: var(--text-sm);
}
.action-banner.is-success {
  color: var(--color-success);
}
.native-datetime {
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  color: var(--ink);
  font: inherit;
}
</style>
