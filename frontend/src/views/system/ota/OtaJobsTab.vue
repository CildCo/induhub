<template>
  <div data-testid="ota-jobs">
    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <span class="toolbar-count">共 {{ total }} 个任务</span>
        <AppButton
          type="button"
          data-testid="ota-refresh-jobs"
          :disabled="loading"
          @click="refreshAll"
          size="sm"
        >
          刷新
        </AppButton>
        <AppButton
          v-if="auth.can('device.ota.write')"
          type="button"
          data-testid="ota-open-create-job"
          @click="openCreate"
          variant="primary" size="sm"
        >
          新建升级任务
        </AppButton>
      </template>

      <div v-if="loading" class="table-state" role="status">正在加载升级任务…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadJobs(true)" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="jobs.length === 0"
        title="暂无升级任务"
        description="选择就绪的升级包并创建任务后即可灰度下发。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">升级任务列表</caption>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">升级包</th>
              <th scope="col">状态</th>
              <th scope="col">目标计数</th>
              <th scope="col">批次</th>
              <th scope="col">进度</th>
              <th scope="col">创建时间</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="job in jobs" :key="job.id">
              <tr data-testid="ota-job-row">
                <td class="name-cell" data-testid="ota-job-name">
                  {{ job.name }}
                  <button
                    type="button"
                    class="id-chip"
                    :aria-label="`复制任务 ID ${job.id}`"
                    :title="`任务 ID ${job.id}`"
                    data-testid="ota-job-copy-id"
                    @click="copyId(job.id)"
                  >
                    #{{ job.id }}
                  </button>
                </td>
                <td class="package-cell" data-testid="ota-job-package">
                  <template v-if="job.package">
                    {{ job.package.name }}
                    <span class="mono muted">{{ job.package.version }}</span>
                    <button
                      type="button"
                      class="id-chip"
                      :aria-label="`复制升级包 ID ${job.package.id}`"
                      :title="`升级包 ID ${job.package.id}`"
                      data-testid="ota-job-package-id"
                      @click="copyId(job.package.id)"
                    >
                      #{{ job.package.id }}
                    </button>
                  </template>
                  <span v-else class="tombstone" data-testid="ota-job-package-missing">
                    升级包缺失
                  </span>
                </td>
                <td>
                  <span data-testid="ota-job-status">
                    <StatusText
                      :label="jobStatusLabel(job.status)"
                      :tone="jobStatusTone(job.status)"
                    />
                  </span>
                </td>
                <td class="counts-cell" data-testid="ota-job-counts">
                  {{ countsText(job) }}
                </td>
                <td class="muted" data-testid="ota-job-batch">{{ batchText(job) }}</td>
                <td class="progress-cell">
                  <div
                    class="progress-track"
                    role="progressbar"
                    :aria-valuenow="jobProgress(job.counts)"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    :aria-label="`任务已终态比例 ${jobProgress(job.counts)}%`"
                    data-testid="ota-job-progress"
                  >
                    <div class="progress-fill" :style="{ width: `${jobProgress(job.counts)}%` }" />
                  </div>
                  <span class="progress-text">终态 {{ jobProgress(job.counts) }}%</span>
                </td>
                <td class="muted" data-testid="ota-job-created">
                  {{ formatOtaTime(job.created_at) }}
                </td>
                <td class="actions-cell">
                  <div class="row-actions">
                    <AppButton
                      v-if="auth.can('device.ota.write')"
                      type="button"
                      data-testid="ota-job-action-start"
                      :disabled="actingJobId !== null || !canStart(job)"
                      @click="runAction(job, 'start')"
                      size="sm"
                    >
                      {{ acting(job, "start") ? "开始中…" : "开始" }}
                    </AppButton>
                    <AppButton
                      v-if="auth.can('device.ota.write')"
                      type="button"
                      data-testid="ota-job-action-advance"
                      :disabled="actingJobId !== null || !canAdvance(job)"
                      @click="runAction(job, 'advance')"
                      size="sm"
                    >
                      {{ acting(job, "advance") ? "推进中…" : "推进" }}
                    </AppButton>
                    <AppButton
                      v-if="auth.can('device.ota.write')"
                      type="button"
                      data-testid="ota-job-action-cancel"
                      :disabled="actingJobId !== null || !canCancel(job)"
                      @click="runAction(job, 'cancel')"
                      variant="danger" size="sm"
                    >
                      {{ acting(job, "cancel") ? "取消中…" : "取消" }}
                    </AppButton>
                    <AppButton
                      v-if="auth.can('device.ota.write')"
                      type="button"
                      data-testid="ota-job-action-rollback"
                      :disabled="actingJobId !== null || !canRollback(job)"
                      @click="runAction(job, 'rollback')"
                      variant="danger" size="sm"
                    >
                      {{ acting(job, "rollback") ? "回滚中…" : "回滚" }}
                    </AppButton>
                    <AppButton
                      type="button"
                      data-testid="ota-job-details-toggle"
                      :aria-expanded="expandedJobId === job.id"
                      @click="toggleDetails(job)"
                      size="sm"
                    >
                      {{ expandedJobId === job.id ? "收起" : "详情" }}
                    </AppButton>
                  </div>
                </td>
              </tr>
              <tr v-if="expandedJobId === job.id" class="detail-row" data-testid="ota-job-detail">
                <td colspan="8">
                  <div v-if="detailLoading[job.id]" class="detail-state" role="status">
                    正在加载目标设备…
                  </div>
                  <div v-else-if="detailErrors[job.id]" class="inline-error" role="alert">
                    <span>{{ detailErrors[job.id] }}</span>
                    <AppButton type="button" @click="loadDetail(job.id, true)" size="sm">
                      重试
                    </AppButton>
                  </div>
                  <div v-else-if="details[job.id]" class="target-table-wrap">
                    <p class="detail-summary">
                      {{ countsText(job) }}
                      <span class="muted">· {{ batchText(job) }}</span>
                    </p>
                    <table class="target-table">
                      <caption class="sr-only">目标设备</caption>
                      <thead>
                        <tr>
                          <th scope="col">设备编码</th>
                          <th scope="col">名称</th>
                          <th scope="col">状态</th>
                          <th scope="col">进度</th>
                          <th scope="col">错误</th>
                          <th scope="col">更新时间</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr
                          v-for="target in details[job.id]?.targets ?? []"
                          :key="target.device_id"
                          data-testid="ota-job-target-row"
                        >
                          <td class="mono">{{ target.device_code }}</td>
                          <td>{{ target.device_name }}</td>
                          <td>
                            <span data-testid="ota-job-target-status">
                              <StatusText
                                :label="targetStatusLabel(target.status)"
                                :tone="targetStatusTone(target.status)"
                              />
                            </span>
                          </td>
                          <td data-testid="ota-job-target-progress">{{ target.progress }}%</td>
                          <td class="error-cell" data-testid="ota-job-target-error">
                            {{ target.error || "—" }}
                          </td>
                          <td class="muted">{{ formatOtaTime(target.updated_at) }}</td>
                        </tr>
                        <tr v-if="(details[job.id]?.targets.length ?? 0) === 0">
                          <td colspan="6" class="detail-state">暂无目标设备</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div v-else class="detail-state">暂无目标数据</div>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>

      <div v-if="!loading && !error && jobs.length < total" class="load-more-row">
        <AppButton
          type="button"
          :disabled="loadingMore"
          data-testid="ota-jobs-load-more"
          @click="loadMore"
          size="sm"
        >
          {{ loadingMore ? "加载中…" : `加载更多（${jobs.length}/${total}）` }}
        </AppButton>
      </div>
    </ListSurface>

    <el-dialog
      v-model="createOpen"
      title="新建升级任务"
      width="640px"
      :close-on-click-modal="false"
      data-testid="ota-create-job-dialog"
      @closed="resetCreate"
    >
      <div class="ota-form">
        <div class="form-field">
          <label class="control-label" for="ota-job-package">升级包</label>
          <el-select
            id="ota-job-package"
            v-model="formPackageId"
            class="full-select"
            placeholder="选择就绪的升级包"
            data-testid="ota-job-package-select"
          >
            <el-option
              v-for="pkg in readyPackages"
              :key="pkg.id"
              :label="`${pkg.name} ${pkg.version}`"
              :value="pkg.id"
            />
          </el-select>
          <p v-if="packagesError" class="field-hint is-error">
            {{ packagesError }}
          </p>
          <p v-else-if="readyPackages.length === 0" class="field-hint">
            暂无就绪的升级包，请先在「升级包」页上传。
          </p>
        </div>

        <div class="form-field">
          <label class="control-label" for="ota-job-name">任务名称（可选）</label>
          <el-input
            id="ota-job-name"
            v-model="formName"
            maxlength="128"
            placeholder="留空使用升级包名称与版本"
            data-testid="ota-job-name-input"
          />
        </div>

        <div class="form-field">
          <label class="control-label" for="ota-job-target-type">目标范围</label>
          <el-select
            id="ota-job-target-type"
            v-model="formTargetType"
            class="full-select"
            data-testid="ota-job-target-type"
          >
            <el-option label="全部设备" value="all" />
            <el-option label="设备 ID" value="device_ids" />
            <el-option label="分组" value="group" />
            <el-option label="标签" value="tag" />
          </el-select>
        </div>

        <div v-if="formTargetType === 'device_ids'" class="form-field">
          <label class="control-label" for="ota-job-device-ids">设备 ID</label>
          <el-input
            id="ota-job-device-ids"
            v-model="formDeviceIds"
            placeholder="多个设备 ID 用逗号或空格分隔"
            data-testid="ota-job-device-ids"
          />
        </div>

        <div v-if="formTargetType === 'group'" class="form-field">
          <label class="control-label" for="ota-job-group">分组</label>
          <el-select
            id="ota-job-group"
            v-model="formGroupId"
            class="full-select"
            placeholder="选择设备分组"
            data-testid="ota-job-group"
          >
            <el-option
              v-for="group in groups"
              :key="group.id"
              :label="`${group.name}（${group.code}）`"
              :value="group.id"
            />
          </el-select>
          <p v-if="groupsError" class="field-hint is-error">
            {{ groupsError }}
          </p>
        </div>

        <template v-if="formTargetType === 'tag'">
          <div class="form-field">
            <label class="control-label" for="ota-job-tag-key">标签键</label>
            <el-input
              id="ota-job-tag-key"
              v-model="formTagKey"
              placeholder="例如 line"
              data-testid="ota-job-tag-key"
            />
          </div>
          <div class="form-field">
            <label class="control-label" for="ota-job-tag-value">标签值</label>
            <el-input
              id="ota-job-tag-value"
              v-model="formTagValue"
              placeholder="例如 A"
              data-testid="ota-job-tag-value"
            />
          </div>
        </template>

        <div class="form-row">
          <div class="form-field">
            <label class="control-label" for="ota-job-rollout">灰度比例</label>
            <el-input-number
              id="ota-job-rollout"
              v-model="formRolloutPercent"
              class="number-input"
              :min="1"
              :max="100"
              :step="1"
              step-strictly
              controls-position="right"
              data-testid="ota-job-rollout"
            />
            <p class="field-hint">1–100%，默认 100%。</p>
          </div>
          <div class="form-field">
            <label class="control-label" for="ota-job-batch">每批设备数</label>
            <el-input-number
              id="ota-job-batch"
              v-model="formBatchSize"
              class="number-input"
              :min="0"
              :step="1"
              step-strictly
              controls-position="right"
              data-testid="ota-job-batch"
            />
            <p class="field-hint">0 表示全部目标一次下发。</p>
          </div>
        </div>

        <p
          v-if="formError"
          class="form-error"
          role="alert"
          data-testid="ota-create-job-error"
        >
          {{ formError }}
        </p>
      </div>

      <template #footer>
        <el-button :disabled="creating" @click="createOpen = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="creating"
          data-testid="ota-create-job-submit"
          @click="submitCreate"
        >
          创建
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import ListSurface from "../../../components/common/ListSurface.vue";
import EmptyState from "../../../components/common/EmptyState.vue";
import StatusText from "../../../components/common/StatusText.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import {
  otaApi,
  type Job,
  type JobCreateBody,
  type JobDetail,
  type Package,
} from "../../../api/ota";
import { deviceGroupsApi, type DeviceGroup } from "../../../api/d3";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../../api/errors";
import {
  batchText,
  countsText,
  formatOtaTime,
  jobProgress,
  jobStatusLabel,
  jobStatusTone,
  targetStatusLabel,
  targetStatusTone,
} from "./presentation";

type JobAction = "start" | "advance" | "cancel" | "rollback";

const PAGE_SIZE = 50;

const jobs = ref<Job[]>([]);
const total = ref(0);
const loading = ref(true);
const auth = useAuthStore();
const loadingMore = ref(false);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");
const actingJobId = ref<number | null>(null);
const actingAction = ref<JobAction | null>(null);

const expandedJobId = ref<number | null>(null);
const details = ref<Record<number, JobDetail>>({});
const detailLoading = reactive<Record<number, boolean>>({});
const detailErrors = reactive<Record<number, string>>({});
const detailControllers = new Map<number, AbortController>();

const packages = ref<Package[]>([]);
const packagesError = ref("");
const groups = ref<DeviceGroup[]>([]);
const groupsError = ref("");

const createOpen = ref(false);
const formPackageId = ref<number | null>(null);
const formName = ref("");
const formTargetType = ref<"all" | "device_ids" | "group" | "tag">("all");
const formDeviceIds = ref("");
const formGroupId = ref<number | null>(null);
const formTagKey = ref("");
const formTagValue = ref("");
const formRolloutPercent = ref(100);
const formBatchSize = ref(0);
const formError = ref("");
const creating = ref(false);

let listController: AbortController | null = null;
let disposed = false;

const readyPackages = computed(() =>
  packages.value.filter((pkg) => pkg.status === "ready"),
);

function canStart(job: Job): boolean {
  return job.status === "pending";
}

function canAdvance(job: Job): boolean {
  // The backend rejects an advance while the current batch still has any
  // dispatched or in-flight target; mirror that instead of failing on click.
  return (
    job.status === "running" &&
    job.counts.active + job.counts.dispatched === 0
  );
}

function canCancel(job: Job): boolean {
  return ["pending", "running", "rollback_requested"].includes(job.status);
}

function canRollback(job: Job): boolean {
  return ["running", "completed", "failed", "rollback_failed"].includes(
    job.status,
  );
}

function acting(job: Job, action: JobAction): boolean {
  return actingJobId.value === job.id && actingAction.value === action;
}

async function loadJobs(reset = true): Promise<void> {
  if (!reset && (loading.value || loadingMore.value)) return;
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  if (reset) {
    loading.value = true;
  } else {
    loadingMore.value = true;
  }
  error.value = "";
  try {
    const page = await otaApi.listJobs(
      {
        limit: PAGE_SIZE,
        offset: reset ? 0 : jobs.value.length,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    jobs.value = reset ? page.items : [...jobs.value, ...page.items];
    total.value = page.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      error.value = "无权访问 OTA 升级任务（403）";
    } else {
      error.value = `升级任务加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function loadMore(): void {
  void loadJobs(false);
}

function copyId(id: number): void {
  const clip = navigator.clipboard;
  if (!clip) return;
  void clip
    .writeText(String(id))
    .then(() => {
      actionMessage.value = `已复制 ID ${id}`;
    })
    .catch(() => {
      actionError.value = `无法复制 ID ${id}`;
    });
}

async function loadReferences(): Promise<void> {
  const [packageResult, groupResult] = await Promise.allSettled([
    otaApi.listPackages(),
    deviceGroupsApi.list(),
  ]);
  if (disposed) return;
  if (packageResult.status === "fulfilled") {
    packages.value = packageResult.value.items;
    packagesError.value = "";
  } else {
    packages.value = [];
    packagesError.value = `升级包加载失败：${errorMessage(packageResult.reason)}`;
  }
  if (groupResult.status === "fulfilled") {
    groups.value = groupResult.value;
    groupsError.value = "";
  } else {
    groups.value = [];
    groupsError.value = `分组加载失败：${errorMessage(groupResult.reason)}`;
  }
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadJobs(), loadReferences()]);
  if (expandedJobId.value !== null) {
    await loadDetail(expandedJobId.value, true);
  }
}

async function loadDetail(jobId: number, force = false): Promise<void> {
  if (!force && details.value[jobId]) return;
  detailControllers.get(jobId)?.abort();
  const controller = new AbortController();
  detailControllers.set(jobId, controller);
  detailLoading[jobId] = true;
  detailErrors[jobId] = "";
  try {
    const detail = await otaApi.getJob(jobId, controller.signal);
    if (controller.signal.aborted || disposed) return;
    details.value = { ...details.value, [jobId]: detail };
  } catch (reason) {
    if (controller.signal.aborted || isAbortError(reason)) return;
    detailErrors[jobId] = `目标设备加载失败：${errorMessage(reason)}`;
  } finally {
    if (detailControllers.get(jobId) === controller) {
      detailControllers.delete(jobId);
      detailLoading[jobId] = false;
    }
  }
}

function toggleDetails(job: Job): void {
  if (expandedJobId.value === job.id) {
    expandedJobId.value = null;
    return;
  }
  expandedJobId.value = job.id;
  void loadDetail(job.id);
}

function openCreate(): void {
  actionMessage.value = "";
  actionError.value = "";
  resetCreate();
  createOpen.value = true;
  void loadReferences();
}

function resetCreate(): void {
  formPackageId.value = null;
  formName.value = "";
  formTargetType.value = "all";
  formDeviceIds.value = "";
  formGroupId.value = null;
  formTagKey.value = "";
  formTagValue.value = "";
  formRolloutPercent.value = 100;
  formBatchSize.value = 0;
  formError.value = "";
  creating.value = false;
}

function parseDeviceIds(raw: string): number[] {
  return raw
    .split(/[\s,，;；]+/)
    .map((part) => part.trim())
    .filter((part) => part !== "")
    .map((part) => Number(part));
}

function validateCreate(): string {
  if (formPackageId.value === null) return "请选择升级包";
  if (!Number.isInteger(formPackageId.value) || formPackageId.value <= 0) {
    return "升级包无效";
  }
  if (formTargetType.value === "device_ids") {
    const ids = parseDeviceIds(formDeviceIds.value);
    if (ids.length === 0) return "请输入至少一个设备 ID";
    if (ids.some((id) => !Number.isInteger(id) || id <= 0)) {
      return "设备 ID 必须是正整数";
    }
  }
  if (formTargetType.value === "group" && formGroupId.value === null) {
    return "请选择分组";
  }
  if (formTargetType.value === "tag") {
    if (!formTagKey.value.trim()) return "请输入标签键";
    if (!formTagValue.value.trim()) return "请输入标签值";
  }
  const percent = formRolloutPercent.value;
  if (!Number.isInteger(percent) || percent < 1 || percent > 100) {
    return "灰度比例必须在 1 到 100 之间";
  }
  const batch = formBatchSize.value;
  if (!Number.isInteger(batch) || batch < 0) {
    return "每批设备数必须为非负整数";
  }
  return "";
}

function buildBody(): JobCreateBody {
  const target: JobCreateBody["target"] = {};
  if (formTargetType.value === "all") {
    target.all = true;
  } else if (formTargetType.value === "device_ids") {
    target.device_ids = parseDeviceIds(formDeviceIds.value);
  } else if (formTargetType.value === "group") {
    target.group_id = formGroupId.value ?? undefined;
  } else {
    target.tag_key = formTagKey.value.trim();
    target.tag_value = formTagValue.value.trim();
  }
  const body: JobCreateBody = {
    package_id: formPackageId.value as number,
    target,
    rollout_percent: formRolloutPercent.value,
    batch_size: formBatchSize.value,
  };
  const name = formName.value.trim();
  if (name) body.name = name;
  return body;
}

async function submitCreate(): Promise<void> {
  if (creating.value) return;
  formError.value = "";
  const invalid = validateCreate();
  if (invalid) {
    formError.value = invalid;
    return;
  }
  creating.value = true;
  try {
    const created = await otaApi.createJob(buildBody());
    if (disposed) return;
    createOpen.value = false;
    actionMessage.value = `已创建升级任务 ${created.name}`;
    await loadJobs();
    // Show the frozen target set straight away; the row is the server's.
    expandedJobId.value = created.id;
    await loadDetail(created.id, true);
  } catch (reason) {
    if (isAbortError(reason)) return;
    const status = apiErrorStatus(reason);
    if (status === 409) {
      formError.value = `创建失败：${errorMessage(reason)}`;
    } else if (status === 422) {
      formError.value = `目标范围无效：${errorMessage(reason)}`;
    } else if (status === 403) {
      formError.value = "无权创建升级任务（403）";
    } else {
      formError.value = `创建失败：${errorMessage(reason)}`;
    }
  } finally {
    if (!disposed) creating.value = false;
  }
}

function actionCopy(
  job: Job,
  action: JobAction,
): { message: string; title: string; confirm: string } {
  switch (action) {
    case "start":
      return {
        message: `确定开始升级任务「${job.name}」并下发第一批目标？`,
        title: "开始升级任务",
        confirm: "开始",
      };
    case "advance":
      return {
        message: `确定将升级任务「${job.name}」推进到下一批？当前批次需已完成。`,
        title: "推进升级任务",
        confirm: "推进",
      };
    case "cancel":
      return {
        message: `确定取消升级任务「${job.name}」？未完成的目标将停止。`,
        title: "取消升级任务",
        confirm: "取消",
      };
    default:
      return {
        message: `确定回滚升级任务「${job.name}」？已成功或回滚失败的设备将重试回滚。`,
        title: "回滚升级任务",
        confirm: "回滚",
      };
  }
}

async function runAction(job: Job, action: JobAction): Promise<void> {
  if (actingJobId.value !== null) return;
  actionMessage.value = "";
  actionError.value = "";
  const copy = actionCopy(job, action);
  const confirmed = await confirmDestructive(copy.message, copy.title, {
    confirmButtonText: copy.confirm,
    cancelButtonText: action === "cancel" ? "关闭" : "取消",
  });
  if (!confirmed || disposed) return;

  actingJobId.value = job.id;
  actingAction.value = action;
  try {
    let updated: Job;
    if (action === "start") updated = await otaApi.startJob(job.id);
    else if (action === "advance") updated = await otaApi.advanceJob(job.id);
    else if (action === "cancel") updated = await otaApi.cancelJob(job.id);
    else updated = await otaApi.rollbackJob(job.id);
    if (disposed) return;
    // Replace the row with the authoritative response, never a local guess.
    const index = jobs.value.findIndex((item) => item.id === updated.id);
    if (index >= 0) jobs.value[index] = updated;
    else await loadJobs();
    delete details.value[job.id];
    if (expandedJobId.value === job.id) {
      await loadDetail(job.id, true);
    }
    actionMessage.value = `已${copy.confirm}升级任务 ${updated.name}`;
  } catch (reason) {
    if (isAbortError(reason)) return;
    if (apiErrorStatus(reason) === 409) {
      actionError.value = `${copy.confirm}失败：${errorMessage(reason)}`;
      // The job moved elsewhere; re-read so the row stops advertising a stale
      // state.
      await loadJobs();
    } else {
      actionError.value = `${copy.confirm}失败：${errorMessage(reason)}`;
    }
  } finally {
    if (!disposed) {
      actingJobId.value = null;
      actingAction.value = null;
    }
  }
}

onMounted(() => {
  void loadReferences();
  void loadJobs();
});

onBeforeUnmount(() => {
  disposed = true;
  listController?.abort();
  for (const controller of detailControllers.values()) controller.abort();
  detailControllers.clear();
});
</script>

<style scoped>
.action-banner {
  margin: 0 0 12px;
  padding: 9px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 28%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.action-banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.table-state {
  padding: 18px 16px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.table-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 9px 16px;
  border-bottom: 1px solid color-mix(in srgb, var(--red) 20%, var(--line));
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.id-chip {
  margin-left: 5px;
  padding: 1px 7px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--card);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.id-chip:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.tombstone {
  color: var(--red);
  font-size: 12px;
}

.load-more-row {
  display: flex;
  justify-content: center;
  padding: 12px 17px;
}

.table-scroll {
  overflow-x: auto;
}

.name-cell {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.package-cell {
  max-width: 200px;
  overflow-wrap: anywhere;
}

.counts-cell {
  max-width: 260px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.progress-cell {
  min-width: 120px;
}

.progress-track {
  height: 7px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--muted) 14%, #ffffff);
}

.progress-fill {
  height: 100%;
  border-radius: inherit;
  background: var(--blue);
  transition: width 0.15s ease;
}

.progress-text {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.actions-cell {
  min-width: 300px;
}

.detail-row > td {
  padding: 0;
  background: var(--surface-muted);
}

.target-table-wrap {
  padding: 10px 17px 16px;
}

.detail-summary {
  margin: 0 0 8px;
  color: var(--ink);
  font-size: 12px;
}

.target-table {
  width: 100%;
  border-collapse: collapse;
}

.target-table th {
  padding: 6px 10px;
  border-bottom: 1px solid var(--line);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
}

.target-table td {
  padding: 6px 10px;
  border-bottom: 1px solid color-mix(in srgb, var(--line) 60%, transparent);
  font-size: 12px;
}

.error-cell {
  max-width: 260px;
  color: var(--red);
  overflow-wrap: anywhere;
}

.detail-state {
  padding: 14px 17px;
  color: var(--muted);
  font-size: 12px;
}

.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px 17px;
  color: var(--red);
  font-size: 12px;
}

.ota-form {
  display: grid;
  gap: 14px;
}

.form-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 14px;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.control-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.field-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.field-hint.is-error {
  color: var(--red);
}

.full-select,
.number-input {
  width: 100%;
}

.form-error {
  margin: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: 9px;
  background: color-mix(in srgb, var(--red) 5%, #ffffff);
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  white-space: nowrap;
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
</style>
