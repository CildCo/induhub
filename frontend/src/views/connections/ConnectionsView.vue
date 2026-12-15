<template>
  <div class="connections-page">
    <PageHeader
      title="连接"
      description="注册驱动包，查看驱动实例健康；采集器在「采集」页新建和部署。"
    >
      <template v-if="auth.can('driver.driver.write')" #actions>
        <el-button @click="openManualDriver">注册驱动</el-button>
        <el-button data-testid="driver-gallery-open" @click="galleryOpen = true">
          协议接入
        </el-button>
      </template>
    </PageHeader>

    <p v-if="instanceActionError" class="action-banner" role="alert">
      {{ instanceActionError }}
    </p>

    <nav class="detail-tabs" role="tablist" aria-label="连接分区">
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': tab === 'instances' }"
        :aria-selected="tab === 'instances'"
        @click="tab = 'instances'"
      >
        驱动实例
      </button>
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': tab === 'channels' }"
        :aria-selected="tab === 'channels'"
        @click="tab = 'channels'"
      >
        连接通道
      </button>
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': tab === 'drivers' }"
        :aria-selected="tab === 'drivers'"
        @click="tab = 'drivers'"
      >
        驱动包
      </button>
    </nav>

    <ListSurface v-show="tab === 'drivers'" data-testid="drivers-card">
      <template #toolbar>
        <strong class="surface-title">驱动包</strong>
        <span class="toolbar-count">{{ drivers.length }} 个</span>
      </template>

      <p v-if="driversLoading" class="state-note" role="status">正在加载驱动包…</p>
      <p v-else-if="driversError" class="state-error" role="alert">
        {{ driversError }}
        <AppButton type="button" @click="loadDrivers" size="sm">重试</AppButton>
      </p>
      <div v-else-if="drivers.length === 0" class="surface-empty">
        <EmptyState
          :title="auth.can('driver.driver.write') ? '先注册驱动包' : '暂无驱动包'"
          description="驱动包描述协议与运行资源，注册后才能创建驱动实例。"
        />
      </div>
      <div v-else class="table-scroll">
        <table class="data-table driver-table">
          <caption class="sr-only">驱动包列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">版本</th>
              <th scope="col">协议</th>
              <th scope="col">状态</th>
              <th scope="col">校验和</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="driver in drivers" :key="driver.id" data-testid="driver-row">
              <td class="mono driver-code">{{ driver.code }}</td>
              <td class="driver-name">{{ driver.name }}</td>
              <td class="muted">{{ driver.version }}</td>
              <td class="muted">{{ driver.protocol }}</td>
              <td>
                <StatusPill
                  :label="driverStatusLabel(driver.status)"
                  :tone="driverStatusTone(driver.status)"
                />
              </td>
              <td>
                <code class="checksum" :title="driver.checksum">
                  {{ shortChecksum(driver.checksum) }}
                </code>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </ListSurface>

    <ListSurface v-show="tab === 'instances'" data-testid="instances-card">
      <template #toolbar>
        <strong class="surface-title">驱动实例</strong>
        <span class="toolbar-count">{{ instances.length }} 个</span>
        <div class="push-right instance-actions">
          <AppButton
            v-if="auth.can('driver.driver.write')"
            to="/collectors"
            variant="primary"
            size="sm"
          >
            新建采集器
          </AppButton>
          <AppButton
            v-if="auth.can('driver.driver.write')"
            type="button"
            data-testid="instance-legacy-open"
            @click="instanceDialogOpen = true"
            size="sm"
          >
            高级：手动创建实例
          </AppButton>
        </div>
      </template>

      <p v-if="instancesLoading" class="state-note" role="status">正在加载驱动实例…</p>
      <p v-else-if="instancesError" class="state-error" role="alert">
        {{ instancesError }}
        <AppButton type="button" @click="loadInstances" size="sm">重试</AppButton>
      </p>
      <div v-else-if="instances.length === 0" class="surface-empty">
        <EmptyState
          :title="auth.can('driver.driver.write') ? '还没有采集器' : '暂无驱动实例'"
          description="在「采集」页选择协议、填写地址并部署；手动创建的实例会显示在这里。"
        />
      </div>
      <div v-else class="table-scroll">
        <table class="data-table instance-table">
          <caption class="sr-only">驱动实例列表</caption>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">驱动</th>
              <th scope="col">站点</th>
              <th scope="col">状态</th>
              <th scope="col">创建时间</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="instance in instances" :key="instance.id" data-testid="instance-row">
              <td class="instance-name">{{ instance.name }}</td>
              <td class="muted">{{ driverLabel(instance.driver_id) }}</td>
              <td class="muted">{{ siteLabel(instance.site_id) }}</td>
              <td>
                <StatusPill
                  :label="instanceStatusLabel(instance.status)"
                  :tone="instanceStatusTone(instance.status)"
                />
              </td>
              <td class="muted">{{ formatTime(instance.created_at) }}</td>
              <td class="actions-cell">
                <template v-if="auth.can('driver.driver.write')">
                  <AppButton
                    type="button"
                    :aria-label="`启动 ${instance.name}`"
                    :disabled="pendingId === instance.id || instance.status === 'running'"
                    @click="startInstance(instance)"
                    size="sm"
                  >
                    启动
                  </AppButton>
                  <AppButton
                    type="button"
                    :aria-label="`停止 ${instance.name}`"
                    :disabled="pendingId === instance.id || instance.status !== 'running'"
                    @click="stopInstance(instance)"
                    size="sm"
                  >
                    停止
                  </AppButton>
                </template>
                <AppButton
                  type="button"
                  :aria-label="`查看健康 ${instance.name}`"
                  :disabled="pendingId === instance.id"
                  @click="openHealth(instance)"
                  size="sm"
                >
                  查看健康
                </AppButton>
                <AppButton
                  v-if="auth.can('driver.driver.write')"
                  type="button"
                  data-testid="instance-delete"
                  :aria-label="`删除 ${instance.name}`"
                  :disabled="pendingId === instance.id"
                  variant="danger"
                  @click="removeInstance(instance)"
                  size="sm"
                >
                  删除
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <template #footer>
        <span class="footer-note">
          启动/停止仅改变平台中的实例状态；宿主部署见驱动宿主运行手册
        </span>
      </template>
    </ListSurface>

    <ListSurface v-show="tab === 'channels'" data-testid="channels-card">
      <template #toolbar>
        <strong class="surface-title">连接通道</strong>
        <span class="toolbar-count">{{ channels.length }} 个</span>
        <AppButton
          v-if="auth.can('driver.driver.write')"
          type="button"
          data-testid="channel-open-create"
          class="push-right"
          @click="openChannel"
          size="sm"
        >
          新建通道
        </AppButton>
      </template>

      <p v-if="channelsLoading" class="state-note" role="status">正在加载通道…</p>
      <p v-else-if="channelsError" class="state-error" role="alert">
        {{ channelsError }}
        <AppButton type="button" @click="loadChannels" size="sm">重试</AppButton>
      </p>
      <div v-else-if="channels.length === 0" class="surface-empty">
        <EmptyState
          title="还没有连接通道"
          description="把主机、端口与认证保存为通道，多个采集器可以复用。"
        />
      </div>
      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">连接通道列表</caption>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">协议</th>
              <th scope="col">地址</th>
              <th scope="col">使用中</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="channel in channels" :key="channel.id" data-testid="channel-row">
              <td>{{ channel.name }}</td>
              <td class="muted">{{ channel.protocol }}</td>
              <td class="mono">{{ channelAddress(channel) }}</td>
              <td class="muted">{{ channel.instance_count }} 个采集器</td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    v-if="auth.can('driver.driver.write')"
                    type="button"
                    data-testid="channel-edit"
                    size="sm"
                    @click="openChannel(channel)"
                  >
                    编辑
                  </AppButton>
                  <AppButton
                    v-if="auth.can('driver.driver.write')"
                    type="button"
                    data-testid="channel-delete"
                    variant="danger"
                    size="sm"
                    @click="removeChannel(channel)"
                  >
                    删除
                  </AppButton>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </ListSurface>

    <section v-if="healthInstance" class="flat-surface" data-testid="health-card">
      <header class="surface-head">
        <div class="surface-head-text">
          <h2 class="surface-title">驱动健康 · {{ healthInstance.name }}</h2>
        </div>
        <div class="surface-actions">
          <el-button size="small" @click="closeHealth">关闭</el-button>
        </div>
      </header>

      <p v-if="healthLoading" class="state-note" role="status">正在加载健康状态…</p>
      <p v-else-if="healthError" class="state-error" role="alert">
        {{ healthError }}
        <AppButton type="button" @click="reloadHealth" size="sm">重试</AppButton>
      </p>
      <div v-else-if="healthMissing" class="surface-empty">
        <EmptyState title="暂无健康数据" description="驱动实例尚未上报心跳。" />
      </div>
      <div v-else-if="health" class="health-body">
        <dl class="health-meta">
          <div class="health-item">
            <dt>状态</dt>
            <dd>
              <StatusText
                :label="instanceStatusLabel(health.status)"
                :tone="instanceStatusTone(health.status)"
              />
            </dd>
          </div>
          <div class="health-item">
            <dt>更新时间</dt>
            <dd>{{ formatTime(health.updated_at) }}</dd>
          </div>
        </dl>
        <p v-if="health.last_error" class="health-error" role="alert">
          最近错误：{{ health.last_error }}
        </p>
        <h3 class="metrics-title">指标</h3>
        <pre data-testid="health-metrics" class="metrics-json">{{ prettyMetrics }}</pre>
      </div>
    </section>

    <el-dialog
      v-model="galleryOpen"
      title="协议接入"
      width="720px"
      data-testid="driver-gallery"
    >
      <p class="gallery-intro">
        选择协议会打开注册驱动表单并预填清单与校验和占位值；日常接入请到「采集」页新建采集器。
      </p>
      <div class="gallery-grid">
        <article
          v-for="entry in DRIVER_GALLERY"
          :key="entry.key"
          class="protocol-card"
          data-testid="driver-gallery-card"
        >
          <h3 class="protocol-name">{{ entry.name }}</h3>
          <p class="protocol-desc">{{ entry.description }}</p>
          <el-button
            size="small"
            type="primary"
            :data-testid="`driver-gallery-use-${entry.key}`"
            @click="useProtocol(entry)"
          >
            使用此协议
          </el-button>
        </article>
      </div>
    </el-dialog>

    <AppDrawer
      v-model="channelOpen"
      :title="editingChannelId ? '编辑连接通道' : '新建连接通道'"
      size="md"
      data-testid="channel-create-dialog"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名称">
          <el-input v-model="channelForm.name" placeholder="例如 车间 A 网络" data-testid="channel-name" />
        </el-form-item>
        <el-form-item label="协议">
          <el-select
            v-model="channelForm.protocol"
            data-testid="channel-protocol"
            style="width: 100%"
            :disabled="Boolean(editingChannelId && editingChannelInstanceCount > 0)"
          >
            <el-option v-for="option in CHANNEL_PROTOCOLS" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
        </el-form-item>
        <template v-if="channelForm.protocol === 's7'">
          <el-form-item label="IPv4 地址">
            <el-input v-model="channelForm.ipAddress" placeholder="192.168.1.10" data-testid="channel-ip" />
          </el-form-item>
          <el-form-item label="机架 / 槽位">
            <div class="inline-fields">
              <el-input-number v-model="channelForm.rack" :min="0" :max="7" />
              <el-input-number v-model="channelForm.slot" :min="0" :max="31" />
            </div>
          </el-form-item>
        </template>
        <template v-else-if="channelForm.protocol === 'modbus-tcp'">
          <el-form-item label="主机">
            <el-input v-model="channelForm.host" placeholder="192.168.1.20" data-testid="channel-host" />
          </el-form-item>
          <el-form-item label="端口 / 从站">
            <div class="inline-fields">
              <el-input-number v-model="channelForm.port" :min="1" :max="65535" />
              <el-input-number v-model="channelForm.unitId" :min="0" :max="247" />
            </div>
          </el-form-item>
        </template>
        <el-form-item v-else-if="channelForm.protocol === 'opcua'" label="OPC UA 端点">
          <el-input v-model="channelForm.endpoint" placeholder="opc.tcp://192.168.1.30:4840" data-testid="channel-endpoint" />
        </el-form-item>
        <el-form-item v-else-if="channelForm.protocol === 'http'" label="URL">
          <el-input v-model="channelForm.url" placeholder="http://192.168.1.40/measurements" data-testid="channel-url" />
        </el-form-item>
        <template v-else>
          <el-form-item label="Broker">
            <el-input v-model="channelForm.broker" placeholder="192.168.1.50" data-testid="channel-broker" />
          </el-form-item>
          <el-form-item label="端口 / 主题">
            <div class="inline-fields">
              <el-input-number v-model="channelForm.mqttPort" :min="1" :max="65535" />
              <el-input v-model="channelForm.topic" placeholder="factory/+/telemetry" />
            </div>
          </el-form-item>
          <el-form-item label="用户名 / 口令（可选）">
            <div class="inline-fields">
              <el-input v-model="channelForm.username" placeholder="用户名" autocomplete="off" />
              <el-input v-model="channelForm.password" type="password" show-password placeholder="口令" autocomplete="off" />
            </div>
          </el-form-item>
        </template>
        <p v-if="channelError" class="form-error" role="alert">{{ channelError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="channelOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          :loading="channelSaving"
          data-testid="channel-create-submit"
          @click="submitChannel"
        >
          {{ editingChannelId ? "保存" : "创建" }}
        </AppButton>
      </template>
    </AppDrawer>

    <DriverFormDialog
      v-model="driverDialogOpen"
      :preset="driverPreset"
      @created="onDriverCreated"
    />
    <InstanceFormDialog
      v-model="instanceDialogOpen"
      :drivers="drivers"
      :sites="sites"
      @created="onInstanceCreated"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton, AppDrawer } from "../../components/ui";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import { RouterLink } from "vue-router";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusText from "../../components/common/StatusText.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { collectorsApi, type DriverChannel } from "../../api/collectors";
import {
  driversApi,
  sitesApi,
  type Driver,
  type DriverHealth,
  type DriverInstance,
  type Site,
} from "../../api/d3";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";
import DriverFormDialog from "./DriverFormDialog.vue";
import InstanceFormDialog from "./InstanceFormDialog.vue";
import {
  DRIVER_GALLERY,
  type DriverFormPreset,
  type DriverGalleryEntry,
} from "./driverGallery";

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

const drivers = ref<Driver[]>([]);
const driversLoading = ref(false);
const driversError = ref("");
const auth = useAuthStore();
const tab = ref<"instances" | "channels" | "drivers">("instances");

const instances = ref<DriverInstance[]>([]);
const instancesLoading = ref(false);
const instancesError = ref("");
const instanceActionError = ref("");
const pendingId = ref<number | null>(null);

const sites = ref<Site[]>([]);

const CHANNEL_PROTOCOLS = [
  { value: "s7", label: "Siemens S7" },
  { value: "modbus-tcp", label: "Modbus TCP" },
  { value: "opcua", label: "OPC UA" },
  { value: "http", label: "HTTP Pull" },
  { value: "mqtt", label: "MQTT Bridge" },
];

const channels = ref<DriverChannel[]>([]);
const channelsLoading = ref(false);
const channelsError = ref("");
const channelOpen = ref(false);
const editingChannelId = ref<number | null>(null);
const editingChannelInstanceCount = ref(0);
const channelSaving = ref(false);
const channelError = ref("");
const channelForm = reactive({
  name: "",
  protocol: "s7",
  ipAddress: "",
  rack: 0,
  slot: 1,
  host: "",
  port: 502,
  unitId: 1,
  endpoint: "",
  url: "",
  broker: "",
  topic: "",
  mqttPort: 1883,
  username: "",
  password: "",
});


const driverDialogOpen = ref(false);
const driverPreset = ref<DriverFormPreset | null>(null);
const galleryOpen = ref(false);
const instanceDialogOpen = ref(false);

const healthOpenId = ref<number | null>(null);
const health = ref<DriverHealth | null>(null);
const healthLoading = ref(false);
const healthError = ref("");
const healthMissing = ref(false);

let driversController: AbortController | null = null;
let instancesController: AbortController | null = null;
let sitesController: AbortController | null = null;
let healthController: AbortController | null = null;

const driverNames = computed(
  () => new Map(drivers.value.map((driver) => [driver.id, driver.name])),
);
const siteNames = computed(
  () => new Map(sites.value.map((site) => [site.id, site.name])),
);

const healthInstance = computed(
  () =>
    instances.value.find((instance) => instance.id === healthOpenId.value) ??
    null,
);

const prettyMetrics = computed(() =>
  JSON.stringify(health.value?.metrics ?? {}, null, 2),
);

function formatTime(raw: string): string {
  if (!raw) return "—";
  // The API returns naive UTC timestamps; append the zone when it is absent so
  // the browser does not read them as local time.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}

function shortChecksum(checksum: string): string {
  if (checksum.length <= 18) return checksum;
  return `${checksum.slice(0, 18)}…`;
}

function driverLabel(driverId: number): string {
  return driverNames.value.get(driverId) ?? `#${driverId}`;
}

function siteLabel(siteId: number | null): string {
  if (siteId === null) return "—";
  return siteNames.value.get(siteId) ?? `#${siteId}`;
}

function driverStatusLabel(status: string): string {
  switch (status) {
    case "active":
      return "启用";
    case "inactive":
    case "disabled":
      return "停用";
    default:
      return status || "未知";
  }
}

function driverStatusTone(status: string): StatusTone {
  switch (status) {
    case "active":
      return "online";
    case "inactive":
    case "disabled":
      return "offline";
    default:
      return "warning";
  }
}

function instanceStatusLabel(status: string): string {
  switch (status) {
    case "connected":
    case "running":
      return "运行中";
    case "error":
      return "异常";
    case "stopped":
    case "inactive":
      return "已停止";
    default:
      return status || "未知";
  }
}

function instanceStatusTone(status: string): StatusTone {
  switch (status) {
    case "connected":
    case "running":
      return "online";
    case "error":
      return "error";
    case "stopped":
    case "inactive":
      return "offline";
    default:
      return "warning";
  }
}

async function loadChannels(): Promise<void> {
  channelsLoading.value = true;
  channelsError.value = "";
  try {
    channels.value = await collectorsApi.channels();
  } catch (err) {
    channelsError.value = `加载连接通道失败：${errorMessage(err)}`;
  } finally {
    channelsLoading.value = false;
  }
}

function openChannel(channel?: DriverChannel): void {
  channelError.value = "";
  editingChannelId.value = channel?.id ?? null;
  editingChannelInstanceCount.value = channel?.instance_count ?? 0;
  const config = (channel?.config ?? {}) as Record<string, unknown>;
  Object.assign(channelForm, {
    name: channel?.name ?? "",
    protocol: channel?.protocol ?? "s7",
    ipAddress: String(config.ip_address ?? ""),
    rack: Number(config.rack_number ?? 0),
    slot: Number(config.slot_number ?? 1),
    host: String(config.host ?? ""),
    port: Number(config.port ?? 502),
    unitId: Number(config.unit_id ?? 1),
    endpoint: String(config.endpoint ?? ""),
    url: String(config.url ?? ""),
    broker: String(config.broker ?? ""),
    topic: String(config.topic ?? ""),
    mqttPort: Number(config.port ?? 1883),
    username: String(config.username ?? ""),
    password: String(config.password ?? ""),
  });
  channelOpen.value = true;
}

function buildChannelConfig(): Record<string, unknown> {
  if (channelForm.protocol === "s7") {
    return {
      ip_address: channelForm.ipAddress.trim(),
      rack_number: channelForm.rack,
      slot_number: channelForm.slot,
    };
  }
  if (channelForm.protocol === "modbus-tcp") {
    return {
      host: channelForm.host.trim(),
      port: channelForm.port,
      unit_id: channelForm.unitId,
    };
  }
  if (channelForm.protocol === "opcua") {
    return { endpoint: channelForm.endpoint.trim() };
  }
  if (channelForm.protocol === "http") {
    return { url: channelForm.url.trim() };
  }
  return {
    broker: channelForm.broker.trim(),
    port: channelForm.mqttPort,
    topic: channelForm.topic.trim(),
    ...(channelForm.username.trim()
      ? { username: channelForm.username.trim(), password: channelForm.password }
      : {}),
  };
}

async function submitChannel(): Promise<void> {
  channelError.value = "";
  if (!channelForm.name.trim()) {
    channelError.value = "请输入通道名称";
    return;
  }
  const config = buildChannelConfig();
  const address =
    config.ip_address || config.host || config.endpoint || config.url || config.broker;
  if (!address) {
    channelError.value = "请填写通道地址";
    return;
  }
  channelSaving.value = true;
  try {
    const body = {
      name: channelForm.name.trim(),
      protocol: channelForm.protocol,
      config,
    };
    if (editingChannelId.value) {
      await collectorsApi.updateChannel(editingChannelId.value, body);
    } else {
      await collectorsApi.createChannel(body);
    }
    channelOpen.value = false;
    await loadChannels();
    ElMessage.success(editingChannelId.value ? "连接通道已保存" : "连接通道已创建");
  } catch (err) {
    channelError.value = `创建失败：${errorMessage(err)}`;
  } finally {
    channelSaving.value = false;
  }
}

function channelAddress(channel: DriverChannel): string {
  const config = channel.config as Record<string, unknown>;
  const host = String(
    config.ip_address || config.host || config.endpoint || config.url || config.broker || "—",
  );
  const port = config.port ?? config.mqtt_port;
  return port ? `${host} : ${port}` : host;
}

async function removeInstance(instance: DriverInstance): Promise<void> {
  const confirmed = await confirmDestructive(
    `删除采集器「${instance.name}」？标签与健康记录会一并删除，已写入的点位和设备会保留。`,
    "删除采集器",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.deleteInstance(instance.id);
    if (healthOpenId.value === instance.id) closeHealth();
    await loadInstances();
    ElMessage.success("采集器已删除");
  } catch (err) {
    instancesError.value = `删除失败：${errorMessage(err)}`;
  }
}

async function removeChannel(channel: DriverChannel): Promise<void> {
  const confirmed = await confirmDestructive(
    `删除连接通道「${channel.name}」？仍被采集器使用时无法删除。`,
    "删除连接通道",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.deleteChannel(channel.id);
    await loadChannels();
    ElMessage.success("连接通道已删除");
  } catch (err) {
    channelsError.value = `删除失败：${errorMessage(err)}`;
  }
}

async function loadDrivers(): Promise<void> {
  driversController?.abort();
  const controller = new AbortController();
  driversController = controller;
  driversLoading.value = true;
  driversError.value = "";
  try {
    const items = await driversApi.list(controller.signal);
    if (controller.signal.aborted || driversController !== controller) return;
    drivers.value = items;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    driversError.value = `驱动包加载失败：${errorMessage(reason)}`;
  } finally {
    if (driversController === controller) {
      driversLoading.value = false;
    }
  }
}

async function loadInstances(): Promise<void> {
  instancesController?.abort();
  const controller = new AbortController();
  instancesController = controller;
  instancesLoading.value = true;
  instancesError.value = "";
  try {
    const items = await driversApi.instances(controller.signal);
    if (
      controller.signal.aborted ||
      instancesController !== controller
    ) {
      return;
    }
    instances.value = items;
    if (
      healthOpenId.value !== null &&
      !items.some((instance) => instance.id === healthOpenId.value)
    ) {
      closeHealth();
    }
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    instancesError.value = `驱动实例加载失败：${errorMessage(reason)}`;
  } finally {
    if (instancesController === controller) {
      instancesLoading.value = false;
    }
  }
}

async function loadSites(): Promise<void> {
  sitesController?.abort();
  const controller = new AbortController();
  sitesController = controller;
  try {
    const items = await sitesApi.list(controller.signal);
    if (controller.signal.aborted || sitesController !== controller) return;
    sites.value = items;
  } catch (reason) {
    // Sites only decorate the instance table (and feed the optional select).
    // A failure leaves the `#id` fallback in place instead of failing the page.
    if (isAbortError(reason) || controller.signal.aborted) return;
  }
}

function onDriverCreated(): void {
  void loadDrivers();
}

function openManualDriver(): void {
  driverPreset.value = null;
  driverDialogOpen.value = true;
}

function useProtocol(entry: DriverGalleryEntry): void {
  driverPreset.value = { manifest: entry.manifest, checksum: entry.checksum };
  galleryOpen.value = false;
  driverDialogOpen.value = true;
}

function onInstanceCreated(): void {
  void loadInstances();
}

function applyInstance(updated: DriverInstance): void {
  instances.value = instances.value.map((instance) =>
    instance.id === updated.id ? updated : instance,
  );
}

async function startInstance(instance: DriverInstance): Promise<void> {
  if (pendingId.value !== null) return;
  const confirmed = await confirmDestructive(
    `确认启动驱动实例「${instance.name}」？此操作仅改变平台中的实例状态。`,
    "确认启动",
    { confirmButtonText: "启动", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  pendingId.value = instance.id;
  instanceActionError.value = "";
  try {
    const updated = await driversApi.start(instance.id);
    applyInstance(updated);
    if (healthOpenId.value === updated.id) void loadHealth(updated.id);
  } catch (reason) {
    instanceActionError.value = `启动失败：${errorMessage(reason)}`;
  } finally {
    if (pendingId.value === instance.id) pendingId.value = null;
  }
}

async function stopInstance(instance: DriverInstance): Promise<void> {
  if (pendingId.value !== null) return;
  const confirmed = await confirmDestructive(
    `确认停止驱动实例「${instance.name}」？此操作仅改变平台中的实例状态。`,
    "确认停止",
    { confirmButtonText: "停止", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  pendingId.value = instance.id;
  instanceActionError.value = "";
  try {
    const updated = await driversApi.stop(instance.id);
    applyInstance(updated);
    if (healthOpenId.value === updated.id) void loadHealth(updated.id);
  } catch (reason) {
    instanceActionError.value = `停止失败：${errorMessage(reason)}`;
  } finally {
    if (pendingId.value === instance.id) pendingId.value = null;
  }
}

async function loadHealth(instanceId: number): Promise<void> {
  healthController?.abort();
  const controller = new AbortController();
  healthController = controller;
  healthLoading.value = true;
  healthError.value = "";
  healthMissing.value = false;
  health.value = null;
  try {
    const data = await driversApi.health(instanceId, controller.signal);
    if (
      controller.signal.aborted ||
      healthOpenId.value !== instanceId
    ) {
      return;
    }
    health.value = data;
  } catch (reason) {
    if (
      isAbortError(reason) ||
      controller.signal.aborted ||
      healthOpenId.value !== instanceId
    ) {
      return;
    }
    if (apiErrorStatus(reason) === 404) {
      healthMissing.value = true;
    } else {
      healthError.value = `健康状态加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (healthController === controller) {
      healthLoading.value = false;
    }
  }
}

function openHealth(instance: DriverInstance): void {
  healthOpenId.value = instance.id;
  void loadHealth(instance.id);
}

function reloadHealth(): void {
  if (healthOpenId.value !== null) void loadHealth(healthOpenId.value);
}

function closeHealth(): void {
  healthController?.abort();
  healthOpenId.value = null;
  health.value = null;
  healthError.value = "";
  healthMissing.value = false;
  healthLoading.value = false;
}

onMounted(() => {
  void loadDrivers();
  void loadInstances();
  void loadSites();
  void loadChannels();
});

onUnmounted(() => {
  driversController?.abort();
  instancesController?.abort();
  sitesController?.abort();
  healthController?.abort();
});
</script>

<style scoped>
.connections-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.gallery-intro {
  margin: 0 0 14px;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.gallery-grid {
  display: grid;
  gap: 0;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.protocol-card {
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-soft);
  background: var(--card);
}

.protocol-card:last-child {
  border-bottom: 0;
}

.protocol-name {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-md);
  font-weight: 600;
}

.protocol-desc {
  flex: 1;
  margin: 0 0 4px;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.action-banner {
  padding: 9px 14px;
  margin: 0;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.toolbar-count {
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.push-right {
  margin-left: auto;
}

.surface-title {
  color: var(--ink);
  font-size: var(--text-md);
  font-weight: 600;
}

.surface-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-soft);
}

.surface-head-text {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2);
  min-width: 0;
}

.surface-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.flat-surface {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.surface-empty {
  padding: 6px 14px;
}

.table-scroll {
  overflow-x: auto;
}

.driver-table {
  min-width: 720px;
}

.instance-table {
  min-width: 780px;
}

.driver-code {
  color: var(--muted);
}

.driver-name,
.instance-name {
  color: var(--ink);
  font-weight: 600;
}

.checksum {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.instance-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.state-note {
  margin: 0;
  padding: 14px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.state-error {
  margin: 0;
  padding: 14px;
  color: var(--red);
  font-size: var(--text-sm);
}

.footer-note {
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.health-body {
  display: grid;
  gap: 12px;
  padding: 14px;
}

.health-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 22px;
  margin: 0;
}

.health-item {
  display: flex;
  align-items: center;
  gap: 8px;
}

.health-item dt {
  color: var(--muted);
  font-size: var(--text-xs);
}

.health-item dd {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-sm);
}

.health-error {
  margin: 0;
  padding: 8px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.metrics-title {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
}

.metrics-json {
  max-height: 320px;
  padding: 12px;
  margin: 0;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-muted);
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  line-height: 1.55;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  white-space: nowrap;
  border: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
}

@media (max-width: 760px) {
  .push-right,
  .surface-actions {
    margin-left: 0;
  }
}

.state-error .app-button { margin-left: 8px; }
</style>
