<template>
  <div class="alarms-page" data-testid="alarms-page">
    <PageHeader
      title="告警"
      description="查看规则触发的告警，确认、静默或解决，并跟踪完整事件时间线。"
    >
      <template #actions>
        <AppButton
          type="button"
          size="sm"
          data-testid="alarm-handover-open"
          @click="handoverOpen = true"
        >
          交接视图
        </AppButton>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="banner" role="alert" data-testid="alarms-action-error">
      {{ actionError }}
    </p>

    <section
      v-if="summary"
      class="summary-strip"
      data-testid="alarm-summary"
      aria-label="告警摘要"
    >
      <button
        type="button"
        class="summary-chip"
        data-testid="alarm-summary-active"
        @click="applySummaryFilter('active')"
      >
        活动 <strong>{{ summary.active }}</strong>
      </button>
      <button
        type="button"
        class="summary-chip is-critical"
        data-testid="alarm-summary-critical"
        @click="applySummaryFilter('critical')"
      >
        严重 <strong>{{ summary.critical }}</strong>
      </button>
      <button
        type="button"
        class="summary-chip is-overdue"
        data-testid="alarm-summary-overdue"
        @click="applySummaryFilter('overdue')"
      >
        超时 <strong>{{ summary.overdue }}</strong>
      </button>
      <button
        type="button"
        class="summary-chip"
        data-testid="alarm-summary-unassigned"
        @click="applySummaryFilter('unassigned')"
      >
        未分派 <strong>{{ summary.unassigned }}</strong>
      </button>
      <button
        type="button"
        class="summary-chip"
        data-testid="alarm-summary-mine"
        @click="applySummaryFilter('mine')"
      >
        我的 <strong>{{ summary.mine }}</strong>
      </button>
      <span class="summary-hint">
        最早活动 {{ summary.oldest_active_at ? formatTime(summary.oldest_active_at) : "—" }}
      </span>
    </section>

    <ListSurface>
      <template #toolbar>
        <el-select
          v-model="filterStatus"
          class="toolbar-select"
          aria-label="按状态筛选"
          data-testid="alarm-filter-status"
          @change="applyFilters"
        >
          <el-option label="全部状态" value="" />
          <el-option label="未解决" value="open" />
          <el-option label="活动" value="active" />
          <el-option label="已确认" value="acknowledged" />
          <el-option label="已静默" value="silenced" />
          <el-option label="已解决" value="resolved" />
        </el-select>
        <el-select
          v-model="filterSeverity"
          class="toolbar-select"
          aria-label="按严重级别筛选"
          data-testid="alarm-filter-severity"
          @change="applyFilters"
        >
          <el-option label="全部级别" value="" />
          <el-option label="严重" value="critical" />
          <el-option label="警告" value="warning" />
          <el-option label="提示" value="info" />
        </el-select>
        <el-select
          v-model="filterAssignee"
          class="toolbar-select"
          aria-label="按负责人筛选"
          data-testid="alarm-filter-assignee"
          @change="applyFilters"
        >
          <el-option label="全部负责人" value="" />
          <el-option label="未分派" value="none" />
          <el-option
            v-for="user in users"
            :key="user.id"
            :label="user.username"
            :value="String(user.id)"
          />
        </el-select>
        <el-checkbox
          v-model="filterOverdue"
          data-testid="alarm-filter-overdue"
          @change="applyFilters"
        >
          仅超时
        </el-checkbox>
        <el-select
          v-model="sortMode"
          class="toolbar-select"
          aria-label="排序方式"
          data-testid="alarm-sort"
          @change="applyFilters"
        >
          <el-option label="严重优先" value="severity" />
          <el-option label="最近触发" value="recent" />
          <el-option label="最早触发" value="oldest" />
          <el-option label="临期优先" value="sla" />
        </el-select>
        <el-input
          v-model="filterQ"
          class="toolbar-input"
          placeholder="搜索消息"
          aria-label="搜索告警消息"
          data-testid="alarm-search"
          clearable
          @keydown.enter="applyFilters"
          @clear="applyFilters"
        />
        <el-input
          v-model="filterDevice"
          class="toolbar-input"
          type="number"
          min="1"
          placeholder="搜索设备 ID"
          aria-label="按设备 ID 筛选"
          data-testid="alarm-filter-device"
          @keydown.enter="applyFilters"
        />
        <el-input
          v-model="filterAsset"
          class="toolbar-input"
          type="number"
          min="1"
          placeholder="搜索资产 ID"
          aria-label="按资产 ID 筛选"
          data-testid="alarm-filter-asset"
          @keydown.enter="applyFilters"
        />
        <AppButton
          type="button"
          :disabled="loading"
          @click="applyFilters"
          variant="ghost" size="sm"
        >
          筛选
        </AppButton>
        <AppButton
          type="button"
          :disabled="loading"
          data-testid="alarm-refresh"
          @click="loadAlarms"
          variant="ghost" size="sm"
        >
          刷新
        </AppButton>

        <div class="toolbar-views">
          <span class="toolbar-label">视图</span>
          <el-select
            v-model="selectedViewId"
            class="toolbar-select view-select"
            aria-label="保存的告警视图"
            data-testid="alarm-view-select"
            @change="applySelectedView"
          >
            <el-option label="选择视图" value="" />
            <el-option
              v-for="view in savedViews"
              :key="view.id"
              :label="view.name"
              :value="view.id"
            />
          </el-select>
          <el-input
            v-model="viewName"
            class="toolbar-input view-name"
            maxlength="40"
            placeholder="视图名称"
            aria-label="视图名称"
            data-testid="alarm-view-name"
            @keydown.enter.prevent="saveView"
          />
          <AppButton
            type="button"
            data-testid="alarm-view-save"
            @click="saveView"
            variant="ghost" size="sm"
          >
            保存视图
          </AppButton>
          <AppButton
            type="button"
            data-testid="alarm-view-delete"
            :disabled="!selectedViewId"
            @click="deleteSelectedView"
            variant="ghost" size="sm"
          >
            删除视图
          </AppButton>
          <span v-if="viewMessage" class="view-message" role="status">
            {{ viewMessage }}
          </span>
        </div>
      </template>

      <p v-if="loading" class="surface-status" role="status">正在加载告警…</p>
      <div v-else-if="error" class="surface-status is-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadAlarms" size="sm">重试</AppButton>
      </div>
      <EmptyState
        v-else-if="alarms.length === 0"
        title="暂无告警"
        description="规则命中后会在这里生成去重告警，可确认、静默或解决。"
      />
      <template v-else>
        <div
          v-if="selectedIds.length > 0"
          class="bulk-bar"
          data-testid="alarm-bulk-bar"
        >
          <span class="bulk-count">已选 {{ selectedIds.length }} 条</span>
          <AppButton
            type="button"
            size="sm"
            data-testid="alarm-bulk-ack"
            :disabled="bulkActing"
            @click="bulkRun('ack')"
          >
            批量确认
          </AppButton>
          <AppButton
            type="button"
            size="sm"
            data-testid="alarm-bulk-resolve"
            :disabled="bulkActing"
            @click="bulkRun('resolve')"
          >
            批量解决
          </AppButton>
          <el-select
            v-model="bulkAssignee"
            class="toolbar-select"
            aria-label="批量分派负责人"
            data-testid="alarm-bulk-assignee"
            clearable
            placeholder="选择负责人"
          >
            <el-option
              v-for="user in users"
              :key="user.id"
              :label="user.username"
              :value="user.id"
            />
          </el-select>
          <AppButton
            type="button"
            size="sm"
            data-testid="alarm-bulk-assign"
            :disabled="bulkActing"
            @click="bulkRun('assign')"
          >
            批量分派
          </AppButton>
          <AppButton
            type="button"
            size="sm"
            variant="ghost"
            @click="clearSelection"
          >
            清除选择
          </AppButton>
        </div>
        <div class="table-scroll">
          <table class="data-table alarms-table">
            <caption class="sr-only">告警列表</caption>
            <thead>
              <tr>
                <th scope="col" class="select-cell">
                  <el-checkbox
                    :model-value="allSelected"
                    aria-label="全选当前页告警"
                    data-testid="alarm-select-all"
                    @change="toggleAll"
                  />
                </th>
                <th scope="col">级别</th>
                <th scope="col">状态</th>
                <th scope="col">消息</th>
                <th scope="col">负责人</th>
                <th scope="col">设备</th>
                <th scope="col">资产</th>
                <th scope="col">次数</th>
                <th scope="col">触发时间</th>
                <th scope="col">时限</th>
                <th scope="col" class="actions-head">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="alarm in alarms"
                :key="alarm.id"
                data-testid="alarm-row"
              >
                <td class="select-cell">
                  <el-checkbox
                    :model-value="selectedSet.has(alarm.id)"
                    :aria-label="`选择告警 ${alarm.message}`"
                    data-testid="alarm-select"
                    @change="toggleOne(alarm.id)"
                  />
                </td>
                <td data-testid="alarm-severity">
                  <StatusPill
                    :label="severityLabel(alarm.severity)"
                    :tone="severityTone(alarm.severity)"
                  />
                </td>
                <td data-testid="alarm-status">
                  <StatusText
                    :label="statusLabel(alarm.status)"
                    :tone="statusTone(alarm.status)"
                  />
                </td>
                <td class="message-cell" data-testid="alarm-message">
                  <span v-if="isStorm(alarm)" class="storm-badge">合并告警</span>
                  {{ alarm.message }}
                </td>
                <td data-testid="alarm-assignee">{{ assigneeLabel(alarm) }}</td>
                <td class="mono" data-testid="alarm-device">
                  <RouterLink
                    v-if="alarm.device_code"
                    :to="`/devices/${alarm.device_id}`"
                    class="cell-link"
                  >
                    {{ alarm.device_code }}
                  </RouterLink>
                  <template v-else>#{{ alarm.device_id }}</template>
                </td>
                <td data-testid="alarm-asset">
                  {{ alarm.asset_name ?? "—" }}
                </td>
                <td class="tabular" data-testid="alarm-count">{{ alarm.count }}</td>
                <td class="muted tabular" data-testid="alarm-last">
                  {{ formatTime(alarm.last_triggered_at) }}
                  <span class="cell-sub" data-testid="alarm-first">
                    首次 {{ formatTime(alarm.first_triggered_at) }}
                  </span>
                </td>
                <td class="nowrap" data-testid="alarm-sla">
                  <StatusText
                    v-if="alarm.overdue"
                    label="已超时"
                    tone="error"
                  />
                  <span v-else class="muted">限期内</span>
                  <span class="cell-sub" data-testid="alarm-age">
                    已持续 {{ formatAge(alarm.age_seconds) }}
                  </span>
                </td>
                <td class="actions-cell">
                  <div class="row-actions">
                    <AppButton
                      type="button"
                      data-testid="alarm-detail"
                      @click="openDetail(alarm)"
                      size="sm"
                    >
                      详情
                    </AppButton>
                    <el-dropdown
                      v-if="auth.can('alarm.alarm.write')"
                      trigger="click"
                      @command="onAlarmCommand($event, alarm)"
                    >
                      <button
                        type="button"
                        class="row-more"
                        aria-label="更多操作"
                        data-testid="alarm-more"
                      >
                        ⋯
                      </button>
                      <template #dropdown>
                        <el-dropdown-menu>
                          <el-dropdown-item
                            command="ack"
                            :disabled="!canAck(alarm) || actingId !== null"
                            data-testid="alarm-ack"
                          >
                            确认
                          </el-dropdown-item>
                          <el-dropdown-item
                            command="silence"
                            :disabled="!canSilence(alarm) || actingId !== null"
                            data-testid="alarm-silence"
                          >
                            静默
                          </el-dropdown-item>
                          <el-dropdown-item
                            command="resolve"
                            divided
                            :disabled="!canResolve(alarm) || actingId !== null"
                            class="menu-danger"
                            data-testid="alarm-resolve"
                          >
                            解决
                          </el-dropdown-item>
                        </el-dropdown-menu>
                      </template>
                    </el-dropdown>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <PaginationBar
          :page="page"
          :page-size="pageSize"
          :total="total"
          unit="条告警"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </ListSurface>

    <el-drawer
      v-model="handoverOpen"
      title="交接视图"
      size="560px"
      data-testid="alarm-handover-drawer"
    >
      <p v-if="!summary || summary.by_assignee.length === 0" class="muted">
        暂无未解决告警
      </p>
      <table v-else class="data-table">
        <caption class="sr-only">按负责人交接的未解决告警</caption>
        <thead>
          <tr>
            <th scope="col">负责人</th>
            <th scope="col">未解决</th>
            <th scope="col">严重</th>
            <th scope="col">超时</th>
            <th scope="col">最早</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="group in summary.by_assignee"
            :key="group.assigned_to ?? 'unassigned'"
            data-testid="alarm-handover-row"
          >
            <td>{{ group.assignee_name || (group.assigned_to ? `#${group.assigned_to}` : "未分派") }}</td>
            <td class="tabular">{{ group.total }}</td>
            <td class="tabular">{{ group.critical }}</td>
            <td class="tabular">{{ group.overdue }}</td>
            <td class="muted">{{ group.oldest_at ? formatTime(group.oldest_at) : "—" }}</td>
          </tr>
        </tbody>
      </table>
    </el-drawer>

    <el-drawer
      v-model="detailOpen"
      title="告警详情"
      size="640px"
      data-testid="alarm-detail-drawer"
      @closed="stopDeliveryPolling"
    >
      <div v-if="detailLoading" class="muted" role="status">正在加载告警…</div>
      <p v-else-if="detailError" class="form-error" role="alert">
        {{ detailError }}
      </p>
      <div v-else-if="detail" class="detail-body">
        <div class="detail-head">
          <StatusText
            :label="statusLabel(detail.status)"
            :tone="statusTone(detail.status)"
          />
          <StatusPill
            :label="severityLabel(detail.severity)"
            :tone="severityTone(detail.severity)"
          />
          <span class="mono muted">#{{ detail.id }} · 设备 #{{ detail.device_id }}</span>
        </div>
        <p class="detail-message">{{ detail.message }}</p>
        <dl class="detail-meta">
          <div>
            <dt>规则</dt>
            <dd>
              <RouterLink
                v-if="detail.rule_id"
                :to="`/rules/${detail.rule_id}/edit`"
                class="cell-link"
              >
                {{ detail.rule_name || `#${detail.rule_id}` }}
              </RouterLink>
              <template v-else>—</template>
            </dd>
          </div>
          <div>
            <dt>设备</dt>
            <dd>
              <RouterLink
                :to="`/devices/${detail.device_id}`"
                class="cell-link"
              >
                {{ detail.device_name || detail.device_code || `#${detail.device_id}` }}
              </RouterLink>
            </dd>
          </div>
          <div><dt>负责人</dt><dd>{{ assigneeLabel(detail) }}</dd></div>
          <div><dt>资产</dt><dd>{{ detail.asset_name ?? "—" }}</dd></div>
          <div><dt>触发次数</dt><dd>{{ detail.count }}</dd></div>
          <div><dt>已持续</dt><dd>{{ formatAge(detail.age_seconds) }}</dd></div>
          <div data-testid="alarm-detail-sla">
            <dt>处理时限</dt>
            <dd>
              {{ detail.sla_due_at ? formatTime(detail.sla_due_at) : "—" }}
              <StatusText
                v-if="detail.overdue"
                label="已超时"
                tone="error"
              />
            </dd>
          </div>
          <div><dt>首次触发</dt><dd>{{ formatTime(detail.first_triggered_at) }}</dd></div>
          <div><dt>最近触发</dt><dd>{{ formatTime(detail.last_triggered_at) }}</dd></div>
          <div v-if="detail.acknowledged_at">
            <dt>确认时间</dt><dd>{{ formatTime(detail.acknowledged_at) }}</dd>
          </div>
          <div v-if="detail.silenced_until">
            <dt>静默至</dt><dd>{{ formatTime(detail.silenced_until) }}</dd>
          </div>
          <div v-if="detail.resolved_at">
            <dt>解决时间</dt><dd>{{ formatTime(detail.resolved_at) }}</dd>
          </div>
        </dl>
        <div
          v-if="auth.can('alarm.alarm.write')"
          class="detail-actions"
        >
          <AppButton
            type="button"
            data-testid="alarm-detail-ack"
            :disabled="!canAck(detail) || actingId !== null"
            @click="acknowledge(detail)"
            size="md"
          >
            确认
          </AppButton>
          <AppButton
            type="button"
            data-testid="alarm-detail-silence"
            :disabled="!canSilence(detail) || actingId !== null"
            @click="openSilence(detail)"
            size="md"
          >
            静默
          </AppButton>
          <AppButton
            type="button"
            data-testid="alarm-detail-resolve"
            :disabled="!canResolve(detail) || actingId !== null"
            @click="resolve(detail)"
            variant="primary" size="md"
          >
            解决
          </AppButton>
        </div>

        <section class="assign-section" data-testid="alarm-assign-section">
          <h3>负责人</h3>
          <div class="assign-row">
            <el-select
              v-model="assignUserId"
              class="assign-select"
              aria-label="告警负责人"
              data-testid="alarm-assign-select"
              clearable
              placeholder="未分派"
            >
              <el-option
                v-for="user in users"
                :key="user.id"
                :label="user.username"
                :value="user.id"
              />
            </el-select>
            <AppButton
              type="button"
              size="sm"
              data-testid="alarm-assign-submit"
              :disabled="actingId !== null"
              @click="assignDetail(assignUserId)"
            >
              保存分派
            </AppButton>
          </div>
          <p v-if="detail.assigned_at" class="muted assign-meta">
            分派于 {{ formatTime(detail.assigned_at) }}
          </p>
        </section>

        <section class="notes-section" data-testid="alarm-notes">
          <h3>处理记录</h3>
          <el-input
            v-model="noteText"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            placeholder="记录现场情况、处理动作或交接说明"
            data-testid="alarm-note-input"
          />
          <div class="notes-actions">
            <AppButton
              type="button"
              size="sm"
              data-testid="alarm-note-submit"
              :disabled="noteSaving || !noteText.trim()"
              @click="submitNote"
            >
              保存记录
            </AppButton>
          </div>
        </section>

        <section class="timeline-section">
          <h3>事件时间线</h3>
          <p v-if="eventsLoading" class="muted" role="status">正在加载事件…</p>
          <p v-else-if="eventsError" class="form-error" role="alert">
            {{ eventsError }}
          </p>
          <p v-else-if="events.length === 0" class="muted">暂无事件</p>
          <ol v-else class="timeline">
            <li
              v-for="event in events"
              :key="event.id"
              class="timeline-item"
              data-testid="alarm-event-row"
            >
              <span class="timeline-type">{{ eventTypeLabel(event.type) }}</span>
              <span class="timeline-time">{{ formatTime(event.created_at) }}</span>
              <span v-if="event.message" class="timeline-message">
                {{ event.message }}
              </span>
            </li>
          </ol>
          <PaginationBar
            v-if="eventsTotal > eventsPageSize"
            :page="eventsPage"
            :page-size="eventsPageSize"
            :total="eventsTotal"
            unit="条事件"
            @update:page="changeEventsPage"
            @update:page-size="changeEventsPageSize"
          />
        </section>

        <section class="delivery-section" data-testid="alarm-delivery-section">
          <div class="delivery-head">
            <h3>通知投递</h3>
            <AppButton
              type="button"
              data-testid="alarm-delivery-refresh"
              @click="detail && loadDeliveries(detail.id)"
              size="sm"
            >
              刷新
            </AppButton>
          </div>
          <p
            v-if="deliveriesLoading"
            class="muted"
            role="status"
            data-testid="alarm-delivery-loading"
          >
            正在加载通知投递…
          </p>
          <p
            v-else-if="deliveriesError"
            class="form-error"
            role="alert"
            data-testid="alarm-delivery-error"
          >
            {{ deliveriesError }}
          </p>
          <p
            v-else-if="deliveries.length === 0"
            class="muted"
            data-testid="alarm-delivery-empty"
          >
            未配置通知渠道或尚未投递
          </p>
          <div v-else class="table-scroll">
            <table class="data-table">
              <caption class="sr-only">通知投递</caption>
              <thead>
                <tr>
                  <th scope="col">渠道</th>
                  <th scope="col">状态</th>
                  <th scope="col">尝试次数</th>
                  <th scope="col">发送时间</th>
                  <th scope="col">最近错误</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="delivery in deliveries"
                  :key="delivery.id"
                  data-testid="alarm-delivery-row"
                >
                  <td data-testid="alarm-delivery-channel">
                    {{ delivery.channel_name }}
                  </td>
                  <td data-testid="alarm-delivery-status">
                    <StatusText
                      :label="deliveryStatusLabel(delivery.status)"
                      :tone="deliveryStatusTone(delivery.status)"
                    />
                  </td>
                  <td data-testid="alarm-delivery-attempts">
                    {{ delivery.attempts }}
                  </td>
                  <td class="muted" data-testid="alarm-delivery-sent">
                    {{ formatTime(delivery.sent_at) }}
                  </td>
                  <td class="delivery-error" data-testid="alarm-delivery-last-error">
                    {{ delivery.last_error || "—" }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </el-drawer>

    <el-dialog
      v-model="silenceOpen"
      title="静默告警"
      width="480px"
      :close-on-click-modal="false"
      data-testid="alarm-silence-dialog"
    >
      <div class="silence-form">
        <label class="field">
          <span class="field-label">静默结束时间</span>
          <input
            v-model="silenceUntil"
            class="silence-input"
            type="datetime-local"
            data-testid="alarm-silence-until"
          />
        </label>
        <p class="hint">结束时间必须带时区并晚于当前时间，最长 30 天。</p>
        <p v-if="silenceError" class="form-error" role="alert" data-testid="alarm-silence-error">
          {{ silenceError }}
        </p>
      </div>
      <template #footer>
        <el-button :disabled="actingId !== null" @click="silenceOpen = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="actingId !== null"
          data-testid="alarm-silence-submit"
          @click="submitSilence"
        >
          静默
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { iamApi, type User as IamUser } from "../../api/d3";
import StatusPill from "../../components/bento/StatusPill.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import StatusText from "../../components/common/StatusText.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";
import {
  alarmsApi,
  type Alarm,
  type AlarmDelivery,
  type AlarmDetail,
  type AlarmEvent,
  type AlarmStatus,
  type AlarmStatusFilter,
  type AlarmSummary,
  type DeliveryStatus,
  type Severity,
} from "../../api/rules";
import { useAlarmStore } from "../../stores/alarms";
import { useAuthStore } from "../../stores/auth";
import { useSavedViews } from "../../composables/useSavedViews";

const auth = useAuthStore();

const alarms = ref<Alarm[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const loading = ref(true);
const error = ref("");
const filterStatus = ref<"" | AlarmStatusFilter>("open");
const filterSeverity = ref<"" | Severity>("");
const filterDevice = ref("");
const route = useRoute();
const filterAsset = ref(
  typeof route.query.asset_id === "string" ? route.query.asset_id : "",
);
const filterAssignee = ref("");
const filterOverdue = ref(false);
const filterQ = ref("");
const sortMode = ref<"recent" | "severity" | "oldest" | "sla">("severity");
const summary = ref<AlarmSummary | null>(null);
const users = ref<IamUser[]>([]);
const selectedIds = ref<number[]>([]);
const bulkActing = ref(false);
const bulkAssignee = ref<number | null>(null);
const noteText = ref("");
const noteSaving = ref(false);
const actionMessage = ref("");
const actionError = ref("");
const actingId = ref<number | null>(null);

const selectedSet = computed(() => new Set(selectedIds.value));
const allSelected = computed(
  () =>
    alarms.value.length > 0 &&
    alarms.value.every((alarm) => selectedSet.value.has(alarm.id)),
);

interface AlarmSavedFilters {
  status: string;
  severity: string;
  device: string;
}

const {
  views: savedViews,
  add: addSavedView,
  remove: removeSavedView,
  apply: applySavedView,
} = useSavedViews<AlarmSavedFilters>("alarms");

const selectedViewId = ref("");
const viewName = ref("");
const viewMessage = ref("");

function saveView(): void {
  viewMessage.value = "";
  const result = addSavedView(viewName.value, {
    status: filterStatus.value,
    severity: filterSeverity.value,
    device: String(filterDevice.value ?? "").trim(),
  });
  if (!result.ok) {
    viewMessage.value =
      result.reason === "limit" ? "最多保存 10 个视图" : "请输入视图名称";
    return;
  }
  selectedViewId.value = result.view.id;
  viewName.value = "";
  viewMessage.value = `已保存视图「${result.view.name}」`;
}

function applySelectedView(): void {
  const saved = applySavedView(selectedViewId.value);
  if (!saved) return;
  const status = typeof saved.status === "string" ? saved.status : "";
  const severity = typeof saved.severity === "string" ? saved.severity : "";
  filterStatus.value = (
    ["open", "active", "acknowledged", "silenced", "resolved"] as string[]
  ).includes(status)
    ? (status as AlarmStatusFilter)
    : "";
  filterSeverity.value = (
    ["critical", "warning", "info"] as string[]
  ).includes(severity)
    ? (severity as Severity)
    : "";
  filterDevice.value =
    typeof saved.device === "string" ? saved.device : "";
  applyFilters();
  const view = savedViews.value.find((item) => item.id === selectedViewId.value);
  viewMessage.value = view ? `已应用视图「${view.name}」` : "";
}

function deleteSelectedView(): void {
  const view = savedViews.value.find((item) => item.id === selectedViewId.value);
  if (!view) return;
  removeSavedView(view.id);
  selectedViewId.value = "";
  viewMessage.value = `已删除视图「${view.name}」`;
}

async function loadSummary(): Promise<void> {
  try {
    summary.value = await alarmsApi.summary();
  } catch {
    summary.value = null;
  }
}

async function loadUsers(): Promise<void> {
  try {
    const result = await iamApi.users(1, 100);
    users.value = result.items.filter((item) => item.status === "active");
  } catch {
    users.value = [];
  }
}

function applySummaryFilter(kind: "active" | "critical" | "overdue" | "unassigned" | "mine"): void {
  filterStatus.value = "";
  filterSeverity.value = "";
  filterOverdue.value = false;
  filterAssignee.value = "";
  if (kind === "active") filterStatus.value = "active";
  if (kind === "critical") {
    filterStatus.value = "active";
    filterSeverity.value = "critical";
  }
  if (kind === "overdue") filterOverdue.value = true;
  if (kind === "unassigned") filterAssignee.value = "none";
  if (kind === "mine") {
    filterAssignee.value = auth.user ? String(auth.user.id) : "";
  }
  applyFilters();
}

const detailOpen = ref(false);
const handoverOpen = ref(false);
const detail = ref<AlarmDetail | null>(null);
const detailLoading = ref(false);
const detailError = ref("");
const assignUserId = ref<number | null>(null);
const events = ref<AlarmEvent[]>([]);
const eventsTotal = ref(0);
const eventsPage = ref(1);
const eventsPageSize = ref(20);
const eventsLoading = ref(false);
const eventsError = ref("");

const deliveries = ref<AlarmDelivery[]>([]);
const deliveriesLoading = ref(false);
const deliveriesError = ref("");

const silenceOpen = ref(false);
const silenceTarget = ref<Alarm | null>(null);
const silenceUntil = ref("");
const silenceError = ref("");

const alarmStore = useAlarmStore();

let listController: AbortController | null = null;
let detailController: AbortController | null = null;
let eventsController: AbortController | null = null;
let deliveriesController: AbortController | null = null;

function statusLabel(status: AlarmStatus): string {
  return { active: "活动", acknowledged: "已确认", silenced: "已静默", resolved: "已解决" }[
    status
  ];
}

function statusTone(
  status: AlarmStatus,
): "online" | "offline" | "warning" | "error" | "neutral" {
  if (status === "active") return "error";
  if (status === "acknowledged") return "warning";
  if (status === "resolved") return "online";
  return "neutral";
}

function severityLabel(severity: Severity): string {
  return severity === "critical"
    ? "严重"
    : severity === "warning"
      ? "警告"
      : "提示";
}

function severityTone(severity: Severity): "error" | "warning" | "neutral" {
  if (severity === "critical") return "error";
  if (severity === "warning") return "warning";
  return "neutral";
}

function isStorm(alarm: Alarm): boolean {
  const labels = alarm.labels as Record<string, unknown> | undefined;
  return Boolean(labels?.storm);
}

function eventTypeLabel(type: string): string {
  const labels: Record<string, string> = {
    trigger: "触发",
    acknowledge: "确认",
    silence: "静默",
    resolve: "解决",
    expire: "静默到期",
    notification: "通知",
    comment: "处理记录",
    assign: "分派",
    unassign: "取消分派",
    handover: "交接",
    escalate: "升级",
    escalation_ack: "升级接管",
    merge: "合并",
  };
  return labels[type] ?? type;
}

function deliveryStatusLabel(status: DeliveryStatus): string {
  const labels: Record<DeliveryStatus, string> = {
    pending: "待发送",
    sent: "已发送",
    failed: "失败",
  };
  return labels[status] ?? status;
}

function deliveryStatusTone(
  status: DeliveryStatus,
): "online" | "warning" | "error" | "neutral" {
  if (status === "sent") return "online";
  if (status === "failed") return "error";
  if (status === "pending") return "warning";
  return "neutral";
}

function formatTime(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function canAck(alarm: Alarm): boolean {
  return alarm.status === "active" || alarm.status === "silenced";
}

function canSilence(alarm: Alarm): boolean {
  return ["active", "acknowledged", "silenced"].includes(alarm.status);
}

function canResolve(alarm: Alarm): boolean {
  return alarm.status !== "resolved";
}

/** Overflow menu routes to the same handlers as the former inline buttons. */
function onAlarmCommand(command: unknown, alarm: Alarm): void {
  switch (command) {
    case "ack":
      void acknowledge(alarm);
      break;
    case "silence":
      openSilence(alarm);
      break;
    case "resolve":
      void resolve(alarm);
      break;
  }
}

async function loadAlarms(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    // A numeric number field may hand back a number, so normalize before
    // trimming; the API still receives an integer device_id.
    const deviceText = String(filterDevice.value ?? "").trim();
    const deviceId = Number(deviceText);
    const assetText = String(filterAsset.value ?? "").trim();
    const assetId = Number(assetText);
    const assigneeText = String(filterAssignee.value ?? "").trim();
    const assigneeId = Number(assigneeText);
    const result = await alarmsApi.list(
      {
        status: filterStatus.value || undefined,
        severity: filterSeverity.value || undefined,
        device_id:
          deviceText && Number.isInteger(deviceId) && deviceId > 0
            ? deviceId
            : undefined,
        asset_id:
          assetText && Number.isInteger(assetId) && assetId > 0
            ? assetId
            : undefined,
        assigned_to:
          assigneeText &&
          assigneeText !== "none" &&
          Number.isInteger(assigneeId) &&
          assigneeId > 0
            ? assigneeId
            : undefined,
        unassigned: assigneeText === "none" || undefined,
        overdue: filterOverdue.value || undefined,
        q: filterQ.value.trim() || undefined,
        sort: sortMode.value,
        page: page.value,
        limit: pageSize.value,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    alarms.value = result.items;
    total.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    error.value =
      apiErrorStatus(reason) === 403
        ? "无权访问告警（403）"
        : `告警加载失败：${errorMessage(reason)}`;
  } finally {
    if (listController === controller) loading.value = false;
  }
}

function applyFilters(): void {
  page.value = 1;
  selectedIds.value = [];
  void loadAlarms();
}

function changePage(value: number): void {
  page.value = value;
  selectedIds.value = [];
  void loadAlarms();
}

function changePageSize(value: number): void {
  pageSize.value = value;
  page.value = 1;
  selectedIds.value = [];
  void loadAlarms();
}

async function openDetail(alarm: Alarm): Promise<void> {
  detailOpen.value = true;
  eventsPage.value = 1;
  deliveries.value = [];
  deliveriesError.value = "";
  await loadDetail(alarm.id);
  await loadEvents(alarm.id);
  await loadDeliveries(alarm.id);
  startDeliveryPolling(alarm.id);
}

let deliveryTimer: number | null = null;

function startDeliveryPolling(id: number): void {
  stopDeliveryPolling();
  // Deliveries are sent asynchronously by the worker; keep the drawer fresh
  // while it is open instead of showing a stale "待发送" row.
  deliveryTimer = window.setInterval(() => {
    if (detailOpen.value && detail.value?.id === id) void loadDeliveries(id);
  }, 5000);
}

function stopDeliveryPolling(): void {
  if (deliveryTimer !== null) {
    window.clearInterval(deliveryTimer);
    deliveryTimer = null;
  }
}

async function loadDetail(id: number): Promise<void> {
  detailController?.abort();
  const controller = new AbortController();
  detailController = controller;
  detailLoading.value = true;
  detailError.value = "";
  try {
    const result = await alarmsApi.get(id, controller.signal);
    if (controller.signal.aborted) return;
    detail.value = result;
    assignUserId.value = result.assigned_to ?? null;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    detailError.value = `告警详情加载失败：${errorMessage(reason)}`;
  } finally {
    if (detailController === controller) detailLoading.value = false;
  }
}

async function loadEvents(id: number): Promise<void> {
  eventsController?.abort();
  const controller = new AbortController();
  eventsController = controller;
  eventsLoading.value = true;
  eventsError.value = "";
  try {
    const result = await alarmsApi.events(
      id,
      eventsPage.value,
      eventsPageSize.value,
      controller.signal,
    );
    if (controller.signal.aborted) return;
    events.value = result.items;
    eventsTotal.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    eventsError.value = `事件加载失败：${errorMessage(reason)}`;
  } finally {
    if (eventsController === controller) eventsLoading.value = false;
  }
}

function changeEventsPage(value: number): void {
  eventsPage.value = value;
  if (detail.value) void loadEvents(detail.value.id);
}

function changeEventsPageSize(value: number): void {
  eventsPageSize.value = value;
  eventsPage.value = 1;
  if (detail.value) void loadEvents(detail.value.id);
}

async function loadDeliveries(id: number): Promise<void> {
  deliveriesController?.abort();
  const controller = new AbortController();
  deliveriesController = controller;
  deliveriesLoading.value = true;
  deliveriesError.value = "";
  try {
    const result = await alarmsApi.deliveries(id, controller.signal);
    if (controller.signal.aborted || deliveriesController !== controller) return;
    deliveries.value = result.items;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    deliveriesError.value = `通知投递加载失败：${errorMessage(reason)}`;
  } finally {
    if (deliveriesController === controller) deliveriesLoading.value = false;
  }
}

function toggleAll(): void {
  selectedIds.value = allSelected.value
    ? []
    : alarms.value.map((alarm) => alarm.id);
}

function toggleOne(id: number): void {
  selectedIds.value = selectedSet.value.has(id)
    ? selectedIds.value.filter((item) => item !== id)
    : [...selectedIds.value, id];
}

function clearSelection(): void {
  selectedIds.value = [];
}

function formatAge(seconds: number | undefined): string {
  const value = Math.max(0, seconds ?? 0);
  if (value < 60) return "刚刚";
  if (value < 3600) return `${Math.floor(value / 60)} 分钟`;
  if (value < 86400) return `${Math.floor(value / 3600)} 小时`;
  return `${Math.floor(value / 86400)} 天`;
}

function assigneeLabel(alarm: Alarm): string {
  return alarm.assignee_name || (alarm.assigned_to ? `#${alarm.assigned_to}` : "未分派");
}

async function bulkRun(
  kind: "ack" | "resolve" | "assign",
): Promise<void> {
  if (selectedIds.value.length === 0) return;
  const verb = kind === "ack" ? "确认" : kind === "resolve" ? "解决" : "分派";
  const confirmed = await confirmDestructive(
    `${verb}选中的 ${selectedIds.value.length} 条告警？`,
    `批量${verb}`,
    { confirmButtonText: verb, cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  bulkActing.value = true;
  actionError.value = "";
  try {
    const ids = [...selectedIds.value];
    const result =
      kind === "ack"
        ? await alarmsApi.bulkAck(ids)
        : kind === "resolve"
          ? await alarmsApi.bulkResolve(ids)
          : await alarmsApi.bulkAssign(ids, bulkAssignee.value);
    actionMessage.value =
      `已${verb} ${result.updated} 条` +
      (result.skipped.length > 0
        ? `，跳过 ${result.skipped.length} 条`
        : "");
    clearSelection();
    await refreshAfterAction(0);
  } catch (reason) {
    actionError.value = `批量${verb}失败：${errorMessage(reason)}`;
  } finally {
    bulkActing.value = false;
  }
}

async function assignDetail(userId: number | null): Promise<void> {
  if (!detail.value) return;
  const id = detail.value.id;
  actingId.value = id;
  actionError.value = "";
  try {
    await alarmsApi.assign(id, userId);
    actionMessage.value = userId ? "告警已分派" : "已取消分派";
    await loadAlarms();
    await loadSummary();
    await loadDetail(id);
    await loadEvents(id);
  } catch (reason) {
    actionError.value = `分派失败：${errorMessage(reason)}`;
  } finally {
    actingId.value = null;
  }
}

async function submitNote(): Promise<void> {
  if (!detail.value || !noteText.value.trim()) return;
  noteSaving.value = true;
  actionError.value = "";
  try {
    await alarmsApi.note(detail.value.id, noteText.value.trim());
    noteText.value = "";
    actionMessage.value = "处理记录已保存";
    await loadEvents(detail.value.id);
    await loadDetail(detail.value.id);
    await loadSummary();
  } catch (reason) {
    actionError.value = `保存处理记录失败：${errorMessage(reason)}`;
  } finally {
    noteSaving.value = false;
  }
}

async function refreshAfterAction(alarmId: number): Promise<void> {
  await loadAlarms();
  await loadSummary();
  await alarmStore.refresh();
  if (detailOpen.value && detail.value?.id === alarmId) {
    await loadDetail(alarmId);
    await loadEvents(alarmId);
    await loadDeliveries(alarmId);
  }
}

async function acknowledge(alarm: Alarm): Promise<void> {
  const confirmed = await confirmDestructive(
    `确认告警「${alarm.message}」？`,
    "确认告警",
    { confirmButtonText: "确认", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  actingId.value = alarm.id;
  actionError.value = "";
  try {
    await alarmsApi.ack(alarm.id);
    actionMessage.value = "告警已确认";
    await refreshAfterAction(alarm.id);
  } catch (reason) {
    actionError.value = `确认失败：${errorMessage(reason)}`;
  } finally {
    actingId.value = null;
  }
}

async function resolve(alarm: Alarm): Promise<void> {
  const confirmed = await confirmDestructive(
    `解决告警「${alarm.message}」？解决后同一指纹可再次触发。`,
    "解决告警",
    { confirmButtonText: "解决", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  actingId.value = alarm.id;
  actionError.value = "";
  try {
    await alarmsApi.resolve(alarm.id);
    actionMessage.value = "告警已解决";
    await refreshAfterAction(alarm.id);
  } catch (reason) {
    actionError.value = `解决失败：${errorMessage(reason)}`;
  } finally {
    actingId.value = null;
  }
}

function defaultSilenceUntil(): string {
  const date = new Date(Date.now() + 60 * 60 * 1000);
  const offset = date.getTimezoneOffset();
  const local = new Date(date.getTime() - offset * 60_000);
  return local.toISOString().slice(0, 16);
}

function openSilence(alarm: Alarm): void {
  silenceTarget.value = alarm;
  silenceUntil.value = defaultSilenceUntil();
  silenceError.value = "";
  silenceOpen.value = true;
}

async function submitSilence(): Promise<void> {
  if (!silenceTarget.value) return;
  if (!silenceUntil.value) {
    silenceError.value = "请选择静默结束时间";
    return;
  }
  const parsed = new Date(silenceUntil.value);
  if (Number.isNaN(parsed.getTime())) {
    silenceError.value = "静默结束时间无效";
    return;
  }
  const confirmed = await confirmDestructive(
    `静默告警至 ${parsed.toLocaleString()}？`,
    "静默告警",
    { confirmButtonText: "静默", cancelButtonText: "取消" },
  );
  if (!confirmed || !silenceTarget.value) return;
  actingId.value = silenceTarget.value.id;
  silenceError.value = "";
  actionError.value = "";
  try {
    await alarmsApi.silence(silenceTarget.value.id, parsed.toISOString());
    actionMessage.value = "告警已静默";
    silenceOpen.value = false;
    await refreshAfterAction(silenceTarget.value.id);
  } catch (reason) {
    silenceError.value = `静默失败：${errorMessage(reason)}`;
  } finally {
    actingId.value = null;
  }
}

onMounted(() => {
  void loadAlarms();
  void loadSummary();
  void loadUsers();
  void alarmStore.refresh();
});

onBeforeUnmount(() => {
  listController?.abort();
  detailController?.abort();
  eventsController?.abort();
  deliveriesController?.abort();
});
</script>

<style scoped>
.alarms-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.banner {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.toolbar-select,
.toolbar-input {
  font-size: var(--text-sm);
}

.toolbar-input {
  width: 110px;
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.toolbar-views {
  display: flex;
  flex-basis: 100%;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding-top: 8px;
  border-top: 1px solid var(--line-soft);
}

.toolbar-label {
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
}

.view-select {
  max-width: 150px;
}

.view-name {
  width: 110px;
}

.view-message {
  color: var(--muted);
  font-size: var(--text-xs);
}

.surface-status {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 18px 14px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.surface-status.is-error {
  color: var(--red);
}

.table-scroll {
  overflow-x: auto;
}

.alarms-table {
  min-width: 820px;
}

.message-cell {
  min-width: 180px;
  max-width: 360px;
  white-space: normal;
}
.storm-badge {
  display: inline-block;
  margin-right: 6px;
  padding: 1px 7px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-size: var(--text-xs);
  vertical-align: middle;
}

.cell-sub {
  display: block;
  margin-top: 2px;
  color: var(--faint);
  font-size: 12px;
}

.actions-head,
.actions-cell {
  text-align: right;
}

.actions-cell {
  min-width: 112px;
}

.row-more {
  width: 28px;
  height: 26px;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--muted);
  font-size: 12px;
  line-height: 1;
}

.row-more:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

:deep(.menu-danger) {
  color: var(--red);
}

.detail-body {
  display: grid;
  gap: 14px;
}

.detail-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.detail-message {
  margin: 0;
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
}

.detail-meta {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}

.detail-meta div {
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface-subtle);
}

.detail-meta dt {
  color: var(--muted);
  font-size: 12px;
  text-transform: uppercase;
}

.detail-meta dd {
  margin: 3px 0 0;
  font-size: 12px;
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.timeline-section h3 {
  margin: 0 0 8px;
  font-size: 13px;
}

.delivery-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.delivery-section h3 {
  margin: 0 0 8px;
  font-size: 13px;
}

.delivery-error {
  max-width: 220px;
  word-break: break-word;
}

.timeline {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.timeline-item {
  display: grid;
  grid-template-columns: 90px 160px minmax(0, 1fr);
  gap: 8px;
  padding: 7px 9px;
  border-left: 1px solid var(--line);
  background: var(--surface-subtle);
  font-size: 12px;
}

.timeline-type {
  font-weight: 600;
}

.timeline-time {
  color: var(--muted);
}

.timeline-message {
  word-break: break-word;
}

.silence-form {
  display: grid;
  gap: 10px;
}

.field {
  display: grid;
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.silence-input {
  padding: 7px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.summary-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.summary-chip {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--card);
  color: var(--muted);
  font-size: 12px;
}

.summary-chip strong {
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 13px;
}

.summary-chip.is-critical {
  border-color: color-mix(in srgb, var(--red) 30%, var(--line));
  color: var(--red);
}

.summary-chip.is-overdue {
  border-color: color-mix(in srgb, var(--amber) 35%, var(--line));
  color: var(--amber);
}

.summary-chip:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.summary-hint {
  margin-left: auto;
  color: var(--muted);
  font-size: 12px;
}

.bulk-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 8px 12px;
  border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--blue) 5%, var(--card));
}

.bulk-count {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.select-cell {
  width: 36px;
  padding-right: 0;
}

.cell-link {
  color: var(--blue);
  font-weight: 600;
}

.cell-link:hover {
  text-decoration: underline;
}

.nowrap {
  white-space: nowrap;
}

.assign-section,
.notes-section {
  display: grid;
  gap: 8px;
  padding: 14px 0;
  border-top: 1px solid var(--line);
}

.assign-section h3,
.notes-section h3,
.timeline-section h3,
.delivery-section h3 {
  margin: 0;
  font-size: 13px;
}

.assign-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.assign-select {
  width: 220px;
}

.assign-meta {
  margin: 0;
  font-size: 12px;
}

.notes-actions {
  display: flex;
  justify-content: flex-end;
}

.muted {
  color: var(--muted);
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 760px) {
  .timeline-item {
    grid-template-columns: 1fr;
  }

  .detail-meta {
    grid-template-columns: 1fr;
  }
}

.surface-status .app-button { margin-left: auto; }
</style>
