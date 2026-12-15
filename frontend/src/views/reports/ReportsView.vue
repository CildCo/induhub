<template>
  <div data-testid="reports-page">
    <PageHeader
      title="定时报表"
      description="按日/周/月生成设备点位聚合 CSV，可下载或通过通知通道投递。"
    />
    <p v-if="message" class="action-banner is-success" role="status">{{ message }}</p>
    <p v-if="error" class="action-banner" role="alert">{{ error }}</p>

    <section class="flat-surface">
      <header class="surface-head">
        <div>
          <h2 class="surface-title">报表定义</h2>
          <span class="surface-meta">共 {{ definitions.length }} 个</span>
        </div>
        <AppButton v-if="canWrite" type="button" size="sm" variant="primary" @click="openForm()">
          新增报表
        </AppButton>
      </header>
      <p v-if="loading" class="table-state">正在加载…</p>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>名称</th><th>周期</th><th>设备</th><th>点位</th><th>通道</th><th>上次运行</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in definitions" :key="item.id">
              <td><strong>{{ item.name }}</strong></td>
              <td class="muted">{{ periodLabel(item.period) }} {{ item.hour }}:00 UTC · {{ (item.format || "csv").toUpperCase() }}</td>
              <td class="muted">{{ item.device_ids.length }}</td>
              <td class="muted">{{ item.point_codes.join("、") }}</td>
              <td class="muted">{{ channelNames(item.channel_ids) }}</td>
              <td class="muted">{{ item.last_run_at ? formatTime(item.last_run_at) : "—" }}</td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton type="button" size="sm" @click="openRuns(item)">运行记录</AppButton>
                  <el-dropdown trigger="click" :persistent="false" @command="onReportCommand($event, item)">
                    <button
                      type="button"
                      class="row-more"
                      aria-label="更多报表操作"
                      data-testid="report-more"
                    >
                      ⋯
                    </button>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item command="run" :disabled="runningId === item.id">
                          立即生成
                        </el-dropdown-item>
                        <el-dropdown-item v-if="canWrite" command="edit">编辑</el-dropdown-item>
                        <el-dropdown-item v-if="canWrite" command="delete" divided>删除</el-dropdown-item>
                      </el-dropdown-menu>
                    </template>
                  </el-dropdown>
                </div>
              </td>
            </tr>
            <tr v-if="definitions.length === 0"><td colspan="7" class="muted">暂无报表</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <AppDialog v-model="formOpen" :title="form.id ? '编辑报表' : '新增报表'" size="md">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名称">
          <el-input v-model="form.name" placeholder="例如 每日产线报表" />
        </el-form-item>
        <div class="inline-fields">
          <el-form-item label="周期">
            <el-select v-model="form.period" style="width: 100%">
              <el-option label="每天" value="daily" />
              <el-option label="每周" value="weekly" />
              <el-option label="每月" value="monthly" />
            </el-select>
          </el-form-item>
          <el-form-item label="执行小时（UTC）">
            <el-input-number v-model="form.hour" :min="0" :max="23" />
          </el-form-item>
          </div>
          <div class="inline-fields">
          <el-form-item label="文件格式">
            <el-select v-model="form.format" style="width: 100%">
              <el-option label="CSV" value="csv" />
              <el-option label="Excel" value="xlsx" />
            </el-select>
          </el-form-item>
          <el-form-item label="导出列">
            <el-select v-model="form.columns" multiple style="width: 100%">
              <el-option label="设备编码" value="device_code" />
              <el-option label="点位编码" value="point_code" />
              <el-option label="时间" value="time" />
              <el-option label="值" value="value" />
              <el-option label="质量" value="quality" />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="设备">
          <el-select v-model="form.device_ids" multiple filterable placeholder="选择设备" style="width: 100%">
            <el-option v-for="device in devices" :key="device.id" :label="`${device.name} (${device.code})`" :value="device.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="点位编码（逗号分隔）">
          <el-input v-model="form.point_codes_text" placeholder="例如 T01,T02" />
        </el-form-item>
        <el-form-item label="通知通道（可选）">
          <el-select v-model="form.channel_ids" multiple placeholder="不选则仅提供下载" style="width: 100%">
            <el-option v-for="channel in channels" :key="channel.id" :label="channel.name" :value="channel.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="formOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="saving" @click="save">保存</AppButton>
      </template>
    </AppDialog>

    <AppDialog v-model="runsOpen" :title="`运行记录 · ${runsTitle}`" size="md">
      <p v-if="runsError" class="form-error" role="alert">{{ runsError }}</p>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>时间</th><th>周期</th><th>状态</th><th>行数</th><th>投递</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="run in runs" :key="run.id">
              <td class="muted">{{ formatTime(run.created_at) }}</td>
              <td class="muted">{{ run.period_start.slice(0, 10) }} ~ {{ run.period_end.slice(0, 10) }}</td>
              <td><StatusText :label="run.status" :tone="run.status === 'completed' ? 'online' : 'error'" /></td>
              <td class="muted">{{ run.rows }}</td>
              <td class="muted">{{ run.delivered && runsHasChannels ? "已投递" : run.error || "仅下载" }}</td>
              <td>
                <AppButton v-if="run.status === 'completed'" type="button" size="sm" @click="download(run)">下载 CSV</AppButton>
              </td>
            </tr>
            <tr v-if="runs.length === 0"><td colspan="6" class="muted">暂无运行记录</td></tr>
          </tbody>
        </table>
      </div>
      <template #footer>
        <AppButton @click="runsOpen = false">关闭</AppButton>
      </template>
    </AppDialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import StatusText from "../../components/common/StatusText.vue";
import { AppButton, AppDialog } from "../../components/ui";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { errorMessage } from "../../api/errors";
import { alarmOpsApi, type ChannelOption } from "../../api/alarmOps";
import { reportsApi, type ReportDefinition, type ReportRun } from "../../api/reports";
import { api } from "../../api/client";

interface DeviceOption {
  id: number;
  name: string;
  code: string;
}

const auth = useAuthStore();
const canWrite = auth.can("report.report.write");
const definitions = ref<ReportDefinition[]>([]);
const devices = ref<DeviceOption[]>([]);
const channels = ref<ChannelOption[]>([]);
const loading = ref(true);
const saving = ref(false);
const runningId = ref(0);
const message = ref("");
const error = ref("");
const formError = ref("");
const formOpen = ref(false);
const runsOpen = ref(false);
const runs = ref<ReportRun[]>([]);
const runsTitle = ref("");
const runsError = ref("");
const runsHasChannels = ref(false);
const form = reactive({
  id: 0,
  name: "",
  period: "daily" as ReportDefinition["period"],
  format: "csv" as "csv" | "xlsx",
  columns: ["device_code", "point_code", "time", "value", "quality"] as string[],
  hour: 8,
  device_ids: [] as number[],
  point_codes_text: "",
  channel_ids: [] as number[],
  enabled: true,
});

function periodLabel(value: string) {
  return { daily: "每天", weekly: "每周", monthly: "每月" }[value] ?? value;
}
function formatTime(value: string) {
  return new Date(value).toLocaleString();
}
function channelNames(ids: number[]) {
  const names = ids
    .map((id) => channels.value.find((item) => item.id === id)?.name)
    .filter(Boolean);
  return names.length ? names.join("、") : "—";
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [reportRows, deviceData, channelRows] = await Promise.all([
      reportsApi.list(),
      api.get<{ items: DeviceOption[] }>("/devices", { params: { page_size: 100 } }),
      alarmOpsApi.channels(),
    ]);
    definitions.value = reportRows;
    devices.value = deviceData.data.items;
    channels.value = channelRows;
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}

function onReportCommand(command: string, item: ReportDefinition) {
  if (command === "run") void runNow(item);
  else if (command === "edit") openForm(item);
  else if (command === "delete") void remove(item);
}

function openForm(item?: ReportDefinition) {
  formError.value = "";
  Object.assign(form, {
    id: item?.id ?? 0,
    name: item?.name ?? "",
    period: item?.period ?? "daily",
    format: item?.format ?? "csv",
    columns: item?.columns?.length
      ? [...item.columns]
      : ["device_code", "point_code", "time", "value", "quality"],
    hour: item?.hour ?? 8,
    device_ids: item?.device_ids ?? [],
    point_codes_text: (item?.point_codes ?? []).join(","),
    channel_ids: item?.channel_ids ?? [],
    enabled: item?.enabled ?? true,
  });
  formOpen.value = true;
}

async function save() {
  saving.value = true;
  formError.value = "";
  try {
    const pointCodes = form.point_codes_text
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    const body = {
      name: form.name,
      period: form.period,
      format: form.format,
      columns: form.columns,
      hour: form.hour,
      device_ids: form.device_ids,
      point_codes: pointCodes,
      channel_ids: form.channel_ids,
      enabled: form.enabled,
    };
    if (form.id) await reportsApi.update(form.id, body);
    else await reportsApi.create(body);
    formOpen.value = false;
    message.value = "报表已保存";
    await load();
  } catch (err) {
    formError.value = errorMessage(err);
  } finally {
    saving.value = false;
  }
}

async function remove(item: ReportDefinition) {
  if (!(await confirmDestructive(`删除报表 ${item.name}？`, "删除报表"))) return;
  try {
    await reportsApi.remove(item.id);
    message.value = "报表已删除";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

async function runNow(item: ReportDefinition) {
  runningId.value = item.id;
  message.value = "";
  try {
    const run = await reportsApi.run(item.id);
    message.value = `已生成 ${run.rows} 行`;
    await load();
    await openRuns(item);
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    runningId.value = 0;
  }
}

async function openRuns(item: ReportDefinition) {
  runsTitle.value = item.name;
  runsHasChannels.value = item.channel_ids.length > 0;
  runsOpen.value = true;
  runsError.value = "";
  try {
    runs.value = await reportsApi.runs(item.id);
  } catch (err) {
    runsError.value = errorMessage(err);
  }
}

async function download(run: ReportRun) {
  try {
    const blob = await reportsApi.download(run.id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `report-${run.definition_id}-${run.period_end.slice(0, 10)}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    runsError.value = errorMessage(err);
  }
}

onMounted(load);
</script>

<style scoped>
.flat-surface {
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
</style>
