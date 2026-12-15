<template>
  <div class="collectors-page">
    <PageHeader
      v-if="!isDetail"
      title="数据采集"
      description="平台主动读取 PLC 与设备：支持 S7、Modbus TCP、OPC UA、HTTP Pull、MQTT，填写地址、维护标签、部署采集。"
    >
      <template v-if="canWrite" #actions>
        <el-button data-testid="collector-create-open" type="primary" @click="openCreate">
          新建数据源
        </el-button>
      </template>
    </PageHeader>

    <header v-else class="detail-header">
      <div class="detail-head-text">
        <RouterLink class="back-link" to="/collectors">← 数据采集</RouterLink>
        <h1 class="detail-title">{{ selected ? selected.name : "数据源" }}</h1>
        <p v-if="selected" class="detail-meta">
          <span>{{ protocolLabel(selected) }}</span>
          <span class="mono">{{ addressLabel(selected) }}</span>
          <StatusText :label="statusLabel(selected.status)" :tone="statusTone(selected.status)" />
          <span class="mono">v{{ selected.deploy_revision ?? 0 }}</span>
        </p>
      </div>
      <div v-if="selected" class="detail-head-actions">
        <AppButton
          v-if="canWrite"
          type="button"
          data-testid="collector-deploy"
          :disabled="busyId === selected.id"
          @click="runDeploy(selected)"
          size="sm"
          variant="primary"
        >
          部署
        </AppButton>
        <el-dropdown
          v-if="canWrite"
          trigger="click"
          :persistent="false"
          @command="onCollectorCommand($event, selected)"
        >
          <button type="button" class="row-more" aria-label="更多操作" data-testid="collector-more">
            ⋯
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                command="rotate"
                :disabled="busyId === selected.id"
                data-testid="collector-rotate-token"
              >
                密钥
              </el-dropdown-item>
              <el-dropdown-item
                command="test"
                :disabled="busyId === selected.id"
                data-testid="collector-test"
              >
                测试
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </header>

    <p v-if="actionError" class="action-banner" role="alert">{{ actionError }}</p>

    <p v-if="isDetail && instancesLoading && !selected" class="state-note" role="status">
      正在加载数据源…
    </p>
    <section v-else-if="isDetail && !selected" class="flat-surface detail-missing">
      <h2 class="surface-title">数据源不存在</h2>
      <p class="muted">没有找到这个数据源，它可能已被删除。</p>
      <RouterLink class="back-link" to="/collectors">返回采集列表</RouterLink>
    </section>

    <nav v-if="!isDetail" class="detail-tabs" role="tablist" aria-label="采集分区">
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': listTab === 'instances' }"
        :aria-selected="listTab === 'instances'"
        @click="listTab = 'instances'"
      >
        数据源
      </button>
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': listTab === 'external' }"
        :aria-selected="listTab === 'external'"
        @click="listTab = 'external'"
      >
        外部采集器
      </button>
    </nav>

    <ListSurface v-if="!isDetail" v-show="listTab === 'instances'">
      <template #toolbar>
        <SearchInput
          v-model="searchTerm"
          class="toolbar-search"
          placeholder="搜索名称、协议或地址"
          aria-label="搜索数据源"
          data-testid="collector-search"
        />
        <el-select
          v-model="statusFilter"
          class="toolbar-select"
          aria-label="状态"
          data-testid="collector-status-filter"
        >
          <el-option label="全部状态" value="all" />
          <el-option label="运行中" value="running" />
          <el-option label="异常" value="error" />
          <el-option label="已停止" value="stopped" />
        </el-select>
      </template>

      <p v-if="instancesLoading" class="state-note" role="status">正在加载数据源…</p>
      <p v-else-if="instancesError" class="state-error" role="alert">
        {{ instancesError }}
        <AppButton type="button" @click="loadInstances" size="sm">重试</AppButton>
      </p>
      <template v-else>
        <div v-if="instances.length === 0" class="surface-empty">
          <EmptyState
            :title="canWrite ? '先新建一个数据源' : '暂无数据源'"
            description="数据源描述一个 PLC 连接，部署后才会开始采集。"
          >
            <AppButton v-if="canWrite" type="button" size="sm" @click="openCreate">
              新建数据源
            </AppButton>
          </EmptyState>
        </div>
        <div v-else-if="filteredInstances.length === 0" class="surface-empty">
          <EmptyState title="该筛选条件下暂无数据源" description="换一个关键词或状态。" />
        </div>
        <div v-else class="table-scroll">
          <table class="data-table collector-table">
            <caption class="sr-only">采集数据源列表</caption>
            <thead>
              <tr>
                <th scope="col">名称</th>
                <th scope="col">协议</th>
                <th scope="col">地址</th>
                <th scope="col">设备</th>
                <th scope="col">标签</th>
                <th scope="col">状态</th>
                <th scope="col">修订</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in listRows"
                :key="item.id"
                data-testid="collector-row"
                class="collector-row"
                @click="openDetail(item)"
              >
                <td class="collector-name">{{ item.name }}</td>
                <td class="muted">{{ protocolLabel(item) }}</td>
                <td class="mono address">{{ addressLabel(item) }}</td>
                <td class="mono">{{ item.device_code || "部署时创建" }}</td>
                <td class="muted">{{ tagCounts[item.id] ?? "—" }}</td>
                <td><StatusText :label="statusLabel(item.status)" :tone="statusTone(item.status)" /></td>
                <td class="mono">v{{ item.deploy_revision ?? 0 }}</td>
                <td class="actions-cell" @click.stop>
                  <div class="row-actions">
                    <AppButton type="button" data-testid="collector-tags" @click="openDetail(item)" size="sm">
                      标签
                    </AppButton>
                    <AppButton
                      v-if="canWrite"
                      type="button"
                      data-testid="collector-deploy"
                      :disabled="busyId === item.id"
                      @click="runDeploy(item)"
                      size="sm"
                    >
                      部署
                    </AppButton>
                    <el-dropdown
                      v-if="canWrite"
                      trigger="click"
                      :persistent="false"
                      @command="onCollectorCommand($event, item)"
                    >
                      <button
                        type="button"
                        class="row-more"
                        aria-label="更多操作"
                        data-testid="collector-more"
                      >
                        ⋯
                      </button>
                      <template #dropdown>
                        <el-dropdown-menu>
                          <el-dropdown-item
                            command="rotate"
                            :disabled="busyId === item.id"
                            data-testid="collector-rotate-token"
                          >
                            密钥
                          </el-dropdown-item>
                          <el-dropdown-item
                            command="test"
                            :disabled="busyId === item.id"
                            data-testid="collector-test"
                          >
                            测试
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
      </template>
      <template #footer>
        <span class="footer-count">
          <template v-if="searchTerm.trim() || statusFilter !== 'all'">
            筛选出 {{ filteredInstances.length }} 个（共 {{ instances.length }} 个）
          </template>
          <template v-else>共 {{ instances.length }} 个数据源</template>
        </span>
        <PaginationBar
          v-if="filteredInstances.length > listPageSize"
          class="pager"
          hide-summary
          :page="listPage"
          :page-size="listPageSize"
          :total="filteredInstances.length"
          @update:page="setListPage"
          @update:page-size="setListPageSize"
        />
      </template>
    </ListSurface>

    <div v-if="isDetail && selected" class="detail-actions">
      <AppButton
        type="button"
        data-testid="collector-flow-open"
        @click="flowOpen = true"
        size="sm"
      >
        运行流程
      </AppButton>
      <AppButton
        type="button"
        data-testid="collector-trace-open"
        @click="openTrace"
        size="sm"
      >
        报文追踪
      </AppButton>
      <AppButton
        type="button"
        data-testid="collector-diff-open"
        :disabled="diffLoading"
        @click="openDiff"
        size="sm"
      >
        部署差异
      </AppButton>
      <AppButton
        type="button"
        data-testid="collector-history-open"
        @click="openHistory"
        size="sm"
      >
        部署历史
      </AppButton>
      <AppButton
        v-if="canWrite && selected.runtime !== 'python'"
        type="button"
        data-testid="collector-migrate-python"
        size="sm"
        @click="migrateRuntime"
      >
        迁移到 Python
      </AppButton>
      <AppButton
        v-if="canWrite && selected.runtime === 'python'"
        type="button"
        data-testid="collector-write-lock"
        size="sm"
        @click="toggleWriteLock"
      >
        {{ selected.write_locked ? "解锁写入" : "锁定写入" }}
      </AppButton>
      <AppButton
        v-if="canWrite"
        type="button"
        data-testid="collector-deploy-approval"
        size="sm"
        @click="toggleDeployApproval"
      >
        {{ selected.requires_deploy_approval ? "关闭部署审批" : "开启部署审批" }}
      </AppButton>
      <AppButton
        v-if="selectedProtocol === 'custom' && selected.status === 'running'"
        type="button"
        data-testid="collector-flow-editor"
        size="sm"
        @click="openFlowEditor"
      >
        流程编辑器
      </AppButton>
      <AppButton
        v-if="selectedProtocol === 'custom' && canWrite"
        type="button"
        data-testid="collector-node-packages"
        size="sm"
        @click="openNodePackages"
      >
        节点包
      </AppButton>
      <AppButton
        v-if="selectedProtocol === 'custom' && canWrite"
        type="button"
        data-testid="collector-resources"
        size="sm"
        @click="openResources"
      >
        资源
      </AppButton>
      <AppButton
        v-if="selectedProtocol === 'custom' && canWrite"
        type="button"
        data-testid="collector-flow-template"
        size="sm"
        @click="regenerateCustomFlow"
      >
        重置模板
      </AppButton>
      <AppButton
        v-if="canWrite"
        type="button"
        data-testid="collector-retention-open"
        size="sm"
        @click="openRetention"
      >
        日志保留
      </AppButton>
      <AppButton
        type="button"
        :disabled="diagnosticsLoading"
        @click="loadDiagnostics(selected.id)"
        size="sm"
      >
        刷新
      </AppButton>
    </div>

    <nav v-if="isDetail" class="detail-tabs" role="tablist" aria-label="采集详情分区">
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': activeTab === 'tags' }"
        :aria-selected="activeTab === 'tags'"
        data-testid="tab-tags"
        @click="activeTab = 'tags'"
      >
        标签
      </button>
      <button
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': activeTab === 'diagnostics' }"
        :aria-selected="activeTab === 'diagnostics'"
        data-testid="tab-diagnostics"
        @click="activeTab = 'diagnostics'"
      >
        诊断
      </button>
    </nav>

    <section
      v-if="isDetail && selected"
      v-show="activeTab === 'tags'"
      class="flat-surface"
      aria-labelledby="collector-tags-title"
    >
      <header class="surface-head">
        <div class="surface-head-text">
          <h2 id="collector-tags-title" class="surface-title">标签</h2>
          <span class="surface-meta">{{ tags.length }} 个标签</span>
        </div>
        <div v-if="canWrite" class="surface-actions">
          <AppButton type="button" data-testid="tag-add-open" @click="openTag()" size="sm">
            新增标签
          </AppButton>
          <AppButton type="button" data-testid="tag-import-open" @click="importOpen = true" size="sm">
            导入 CSV
          </AppButton>
          <AppButton
            v-if="
              selectedProtocol === 'modbus-tcp' ||
              selectedProtocol === 'opcua' ||
              selectedProtocol === 's7' ||
              selectedProtocol === 'http-pull' ||
              selectedProtocol === 'mqtt-bridge'
            "
            type="button"
            data-testid="tag-scan-open"
            @click="openScan"
            size="sm"
          >
            扫描点位
          </AppButton>
          <AppButton
            type="button"
            data-testid="tag-export"
            @click="exportTags"
            size="sm"
          >
            导出 CSV
          </AppButton>
        </div>
      </header>

      <div v-if="selectedTagIds.length" class="bulk-bar">
        <span>已选 {{ selectedTagIds.length }} 项</span>
        <el-input-number v-model="bulkCycle" :min="100" :max="3600000" :step="500" size="small" />
        <span class="unit">毫秒</span>
        <AppButton type="button" data-testid="tag-bulk-apply" @click="applyBulkCycle" size="sm">
          应用周期
        </AppButton>
        <el-select
          v-model="bulkAccess"
          placeholder="访问模式"
          clearable
          size="small"
          style="width: 120px"
        >
          <el-option label="只读" value="read" />
          <el-option label="读写" value="readwrite" />
          <el-option label="只写" value="write" />
        </el-select>
        <AppButton
          type="button"
          data-testid="tag-bulk-access"
          :disabled="!bulkAccess"
          @click="applyBulkAccess"
          size="sm"
        >
          应用访问
        </AppButton>
        <AppButton
          type="button"
          data-testid="tag-bulk-delete"
          variant="danger"
          @click="deleteSelectedTags"
          size="sm"
        >
          删除所选
        </AppButton>
        <AppButton type="button" @click="selectedTagIds = []" size="sm">清除</AppButton>
      </div>

      <p v-if="tagsLoading" class="state-note" role="status">正在加载标签…</p>
      <p v-else-if="tagsError" class="state-error" role="alert">
        {{ tagsError }}
        <AppButton type="button" @click="loadTags(selected.id)" size="sm">重试</AppButton>
      </p>
      <div v-else-if="tags.length === 0" class="surface-empty">
        <EmptyState title="还没有标签" description="新增或导入一个标签后部署。" />
      </div>
      <p
        v-if="duplicateAddresses.length"
        class="duplicate-warning"
        role="status"
        data-testid="tag-duplicate-warning"
      >
        重复地址：{{ duplicateAddresses.join("、") }}。部署前建议合并或删除重复项。
      </p>
      <div v-if="tags.length > 0" class="table-scroll">
        <table class="data-table tag-table">
          <caption class="sr-only">标签列表</caption>
          <thead>
            <tr>
              <th scope="col" class="check-col">
                <el-checkbox
                  :model-value="allTagsSelected"
                  :indeterminate="someTagsSelected"
                  aria-label="全选标签"
                  @update:model-value="toggleAllTags"
                />
              </th>
              <th scope="col">名称</th>
              <th scope="col">地址</th>
              <th scope="col">类型</th>
              <th scope="col">周期</th>
              <th scope="col">模式</th>
              <th scope="col">访问</th>
              <th scope="col">点位</th>
              <th scope="col">启用</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="tag in tags"
              :key="tag.id"
              data-testid="tag-row"
              :class="{
                'is-duplicate': duplicateAddressSet.has(
                  (tag.address || '').trim().toUpperCase(),
                ),
              }"
            >
              <td class="check-col">
                <el-checkbox
                  :model-value="selectedTagIds.includes(tag.id)"
                  :aria-label="`选择 ${tag.name}`"
                  @update:model-value="(value: boolean) => toggleTag(tag.id, value)"
                />
              </td>
              <td>
                <span class="tag-name">{{ tag.name }}</span>
                <span v-if="tag.comment" class="tag-comment">{{ tag.comment }}</span>
              </td>
              <td class="mono address">{{ tag.address }}</td>
              <td class="muted">{{ tag.data_type }}</td>
              <td class="muted">{{ tag.cycle_ms }} ms</td>
              <td class="muted">{{ modeLabel(tag.acquisition_mode) }}</td>
              <td class="muted">{{ accessLabel(tag.access) }}</td>
              <td class="mono">{{ tag.point_code }}</td>
              <td>
                <StatusPill :label="tag.enabled ? '启用' : '停用'" :tone="tag.enabled ? 'online' : 'offline'" />
              </td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    v-if="canWrite"
                    type="button"
                    data-testid="tag-edit"
                    @click="openTag(tag)"
                    size="sm"
                  >
                    编辑
                  </AppButton>
                  <el-dropdown
                    v-if="canWrite"
                    trigger="click"
                    :persistent="false"
                    @command="onTagCommand($event, tag)"
                  >
                    <button
                      type="button"
                      class="row-more"
                      aria-label="更多标签操作"
                      data-testid="tag-more"
                    >
                      ⋯
                    </button>
                    <template #dropdown>
                      <el-dropdown-menu>
                        <el-dropdown-item
                          v-if="tag.access !== 'read'"
                          command="write"
                          data-testid="tag-write"
                        >
                          写入
                        </el-dropdown-item>
                        <el-dropdown-item
                          v-if="tag.access !== 'read'"
                          command="interlocks"
                          data-testid="tag-interlocks"
                        >
                          联锁
                        </el-dropdown-item>
                        <el-dropdown-item
                          command="delete"
                          divided
                          data-testid="tag-delete"
                        >
                          删除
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
    </section>

    <section
      v-if="isDetail && selected"
      v-show="activeTab === 'diagnostics'"
      class="flat-surface"
      aria-labelledby="collector-diagnostics-title"
    >
      <header class="surface-head">
        <div class="surface-head-text">
          <h2 id="collector-diagnostics-title" class="surface-title">诊断</h2>
          <span class="surface-meta">扫描组、实时值与连接器日志</span>
        </div>
      </header>

      <p v-if="diagnosticsLoading" class="state-note" role="status">正在加载诊断…</p>
      <p v-else-if="diagnosticsError" class="state-error" role="alert">
        {{ diagnosticsError }}
        <AppButton type="button" @click="loadDiagnostics(selected.id)" size="sm">重试</AppButton>
      </p>
      <dl v-else-if="diagnostics" class="diagnostic-strip">
        <div class="diagnostic-item">
          <dt>设备</dt>
          <dd class="mono">{{ diagnostics.device_code || "—" }}</dd>
        </div>
        <div class="diagnostic-item">
          <dt>状态</dt>
          <dd>
            <StatusText
              :label="statusLabel(diagnostics.instance.status)"
              :tone="statusTone(diagnostics.instance.status)"
            />
          </dd>
        </div>
        <div class="diagnostic-item">
          <dt>标签</dt>
          <dd>{{ diagnostics.enabled_tags }} / {{ diagnostics.tags }}</dd>
        </div>
        <div class="diagnostic-item">
          <dt>部署修订</dt>
          <dd class="mono">v{{ diagnostics.instance.deploy_revision }}</dd>
        </div>
        <div class="diagnostic-item">
          <dt>最近测试</dt>
          <dd>
            <StatusText
              v-if="diagnostics.last_test_ok !== null"
              :label="diagnostics.last_test_ok ? '通过' : '失败'"
              :tone="diagnostics.last_test_ok ? 'online' : 'error'"
            />
            <span v-else>—</span>
          </dd>
        </div>
        <div class="diagnostic-item diagnostic-item--wide">
          <dt>最近错误</dt>
          <dd class="error-text">{{ diagnostics.last_test_error || diagnostics.health?.last_error || "—" }}</dd>
        </div>
      </dl>
      <div v-if="diagnostics && healthGroups.length" class="group-metrics" data-testid="collector-groups">
        <h3>扫描组</h3>
        <table class="data-table">
          <thead>
            <tr>
              <th>周期</th>
              <th>标签</th>
              <th>扫描</th>
              <th>错误</th>
              <th>耗时</th>
              <th>最近成功</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="group in healthGroups" :key="String(group.cycle_ms)">
              <td>{{ Number(group.cycle_ms) === 0 ? "订阅" : `${group.cycle_ms} ms` }}</td>
              <td>{{ group.tags }}</td>
              <td>{{ group.scans }}</td>
              <td>{{ group.errors }}</td>
              <td>{{ group.last_duration_ms ?? "—" }} ms</td>
              <td class="mono">{{ group.last_success_at ? formatTime(String(group.last_success_at)) : "—" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <dl v-if="diagnostics && healthBuffer" class="diagnostic-strip" data-testid="collector-buffer">
        <div class="diagnostic-item">
          <dt>缓冲条数</dt>
          <dd>{{ healthBuffer.depth ?? 0 }}</dd>
        </div>
        <div class="diagnostic-item">
          <dt>缓冲字节</dt>
          <dd>{{ formatBytes(Number(healthBuffer.bytes ?? 0)) }}</dd>
        </div>
        <div class="diagnostic-item">
          <dt>最旧批次</dt>
          <dd>{{ healthBuffer.oldest_age_seconds ?? 0 }} 秒</dd>
        </div>
        <div class="diagnostic-item">
          <dt>已丢弃</dt>
          <dd>{{ healthBuffer.dropped ?? 0 }}</dd>
        </div>
      </dl>
      <div v-if="diagnostics && diagnostics.live?.length" class="group-metrics" data-testid="collector-live">
        <h3>实时值</h3>
        <table class="data-table">
          <thead>
            <tr>
              <th>点位</th>
              <th>值</th>
              <th>质量</th>
              <th>设备时间</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in diagnostics.live" :key="item.point_code">
              <td class="mono">{{ item.point_code }}</td>
              <td>{{ item.value ?? "—" }}{{ item.unit ? ` ${item.unit}` : "" }}</td>
              <td>{{ item.quality === 0 ? "good" : item.quality }}</td>
              <td class="mono">{{ item.device_ts ? formatTime(item.device_ts) : "—" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div
        v-if="diagnostics && (liveLogs.length || logStreaming)"
        class="group-metrics"
        data-testid="collector-logs"
      >
        <h3>
          连接器日志
          <span class="muted">{{ logStreaming ? "实时" : "已暂停" }}</span>
        </h3>
        <ul class="log-list">
          <li v-for="entry in liveLogs" :key="entry.id">
            <span class="mono muted">{{ formatTime(entry.created_at) }}</span>
            <span class="mono">{{ entry.level }}</span>
            <span>{{ entry.message }}</span>
          </li>
        </ul>
      </div>
    </section>

    <ListSurface v-if="!isDetail" v-show="listTab === 'external'">
      <template #toolbar>
        <strong class="surface-title">外部采集器</strong>
        <span class="toolbar-count">{{ external.length }} 个</span>
        <AppButton
          v-if="canWrite"
          type="button"
          data-testid="external-create-open"
          @click="openExternal"
          size="sm" class="push-right"
        >
          新建采集器
        </AppButton>
      </template>

      <p v-if="externalLoading" class="state-note" role="status">正在加载外部采集器…</p>
      <p v-else-if="externalError" class="state-error" role="alert">
        {{ externalError }}
        <AppButton type="button" @click="loadExternal" size="sm">重试</AppButton>
      </p>
      <div v-else-if="external.length === 0" class="surface-empty">
        <EmptyState title="没有外部采集器" description="自有采集器可通过统一契约接入。" />
      </div>
      <div v-else class="table-scroll">
        <table class="data-table external-table">
          <caption class="sr-only">外部采集器列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">状态</th>
              <th scope="col">最后心跳</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in external" :key="item.id" data-testid="external-row">
              <td class="mono">{{ item.code }}</td>
              <td>{{ item.name }}</td>
              <td>
                <StatusPill :label="item.status === 'active' ? '启用' : '停用'" :tone="item.status === 'active' ? 'online' : 'offline'" />
              </td>
              <td class="muted">{{ item.last_seen_at ? formatTime(item.last_seen_at) : "—" }}</td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    v-if="canWrite"
                    type="button"
                    data-testid="external-rotate"
                    @click="rotateExternal(item)"
                    size="sm"
                  >
                    轮换密钥
                  </AppButton>
                  <AppButton
                    v-if="canWrite"
                    type="button"
                    data-testid="external-delete"
                    @click="removeExternal(item)"
                    variant="danger" size="sm"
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

    <!-- Data source drawer -->
    <AppDrawer
      v-model="createOpen"
      title="新建采集数据源"
      size="md"
      data-testid="collector-create-dialog"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="协议">
          <el-select v-model="form.driverCode" data-testid="collector-protocol" style="width: 100%">
            <el-option
              v-for="driver in supportedCatalog"
              :key="driver.code"
              :label="`${driver.name}（${driver.code}）`"
              :value="driver.code"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="采集运行时">
          <el-select v-model="form.runtime" data-testid="collector-runtime" style="width: 100%">
            <el-option
              label="Python Collector（标准驱动）"
              value="python"
              :disabled="form.driverCode === 'custom-node-red'"
            />
            <el-option
              label="Node-RED（自定义驱动）"
              value="node-red"
              :disabled="form.driverCode !== 'custom-node-red'"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="连接通道（可选）">
          <el-select
            v-model="form.channelId"
            clearable
            placeholder="不使用通道，手动填写网络参数"
            data-testid="collector-channel"
            style="width: 100%"
          >
            <el-option
              v-for="channel in channelOptions"
              :key="channel.id"
              :label="`${channel.name}（${channel.protocol}）`"
              :value="channel.id"
            />
          </el-select>
          <p v-if="form.channelId" class="field-hint" data-testid="collector-channel-hint">
            网络参数由通道「{{ selectedChannelName }}」提供；设备编码仍在此填写。
          </p>
          <p v-else-if="channelOptions.length === 0" class="field-hint">
            可在连接页创建通道后复用。
          </p>
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="form.name" placeholder="例如 采集器 01" data-testid="collector-name" />
        </el-form-item>
        <el-form-item label="设备编码">
          <el-input v-model="form.deviceCode" placeholder="读数归属的设备编码" data-testid="collector-device-code" />
        </el-form-item>

        <template v-if="!form.channelId && form.driverCode === 's7'">
          <el-form-item label="IPv4 地址">
            <el-input v-model="form.ipAddress" placeholder="192.168.1.10" data-testid="collector-ip" />
          </el-form-item>
          <el-form-item label="机架 / 槽位">
            <div class="inline-fields">
              <el-input-number v-model="form.rack" :min="0" :max="7" data-testid="collector-rack" />
              <el-input-number v-model="form.slot" :min="0" :max="31" data-testid="collector-slot" />
            </div>
          </el-form-item>
          <el-form-item label="PLC 类型">
            <el-select v-model="form.plcType" data-testid="collector-plc-type" style="width: 100%">
              <el-option label="S7-1200 / S7-1500" value="1200/1500" />
              <el-option label="S7-300 / S7-400" value="300/400" />
            </el-select>
          </el-form-item>
        </template>

        <template v-else-if="!form.channelId && form.driverCode === 'modbus-tcp'">
          <el-form-item label="主机">
            <el-input v-model="form.host" placeholder="192.168.1.20" data-testid="collector-host" />
          </el-form-item>
          <el-form-item label="端口 / 从站">
            <div class="inline-fields">
              <el-input-number v-model="form.port" :min="1" :max="65535" data-testid="collector-port" />
              <el-input-number v-model="form.unitId" :min="0" :max="247" data-testid="collector-unit" />
            </div>
          </el-form-item>
        </template>

        <template v-else-if="!form.channelId && form.driverCode === 'opcua'">
          <el-form-item label="Endpoint">
            <el-input v-model="form.endpoint" placeholder="opc.tcp://192.168.1.30:4840" data-testid="collector-endpoint" />
          </el-form-item>
          <el-form-item label="用户名">
            <el-input v-model="form.opcUsername" placeholder="可选" data-testid="collector-opc-username" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input
              v-model="form.opcPassword"
              type="password"
              show-password
              placeholder="可选"
              data-testid="collector-opc-password"
            />
          </el-form-item>
          <el-form-item label="安全策略">
            <el-select v-model="form.opcSecurityPolicy" data-testid="collector-opc-policy" style="width: 100%">
              <el-option label="None" value="None" />
              <el-option label="Basic256Sha256" value="Basic256Sha256" />
              <el-option label="Basic256" value="Basic256" />
              <el-option label="Basic128Rsa15" value="Basic128Rsa15" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="form.opcSecurityPolicy !== 'None'" label="安全模式">
            <el-select v-model="form.opcSecurityMode" data-testid="collector-opc-mode" style="width: 100%">
              <el-option label="SignAndEncrypt" value="SignAndEncrypt" />
              <el-option label="Sign" value="Sign" />
            </el-select>
          </el-form-item>
          <template v-if="form.opcSecurityPolicy !== 'None'">
            <el-form-item label="客户端证书路径">
              <el-input v-model="form.opcCertificate" placeholder="/certs/client.pem" data-testid="collector-opc-cert" />
            </el-form-item>
            <el-form-item label="客户端私钥路径">
              <el-input v-model="form.opcPrivateKey" placeholder="/certs/client.key" data-testid="collector-opc-key" />
            </el-form-item>
          </template>
        </template>

        <template v-else-if="!form.channelId && form.driverCode === 'http-pull'">
          <el-form-item label="URL">
            <el-input v-model="form.url" placeholder="http://192.168.1.40/data" data-testid="collector-url" />
          </el-form-item>
        </template>

        <template v-else-if="!form.channelId && form.driverCode === 'mqtt-bridge'">
          <el-form-item label="Broker">
            <el-input v-model="form.broker" placeholder="192.168.1.50" data-testid="collector-broker" />
          </el-form-item>
          <el-form-item label="端口">
            <el-input-number v-model="form.mqttPort" :min="1" :max="65535" data-testid="collector-mqtt-port" />
          </el-form-item>
          <el-form-item label="主题">
            <el-input v-model="form.topic" placeholder="factory/line1/telemetry" data-testid="collector-topic" />
          </el-form-item>
          <el-form-item label="TLS">
            <el-switch v-model="form.mqttTls" data-testid="collector-mqtt-tls" />
          </el-form-item>
          <template v-if="form.mqttTls">
            <el-form-item label="CA 证书">
              <el-input v-model="form.mqttCaCert" placeholder="/certs/ca.pem" data-testid="collector-mqtt-ca" />
            </el-form-item>
            <el-form-item label="客户端证书">
              <el-input v-model="form.mqttClientCert" placeholder="/certs/client.pem" data-testid="collector-mqtt-cert" />
            </el-form-item>
            <el-form-item label="客户端私钥">
              <el-input v-model="form.mqttClientKey" placeholder="/certs/client.key" data-testid="collector-mqtt-key" />
            </el-form-item>
            <el-form-item label="跳过主机名校验">
              <el-switch v-model="form.mqttTlsInsecure" data-testid="collector-mqtt-insecure" />
            </el-form-item>
          </template>
          <p class="form-hint">本版支持匿名外部 broker；用户名密码在后续版本提供。</p>
        </template>

        <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="createOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          :loading="saving"
          data-testid="collector-create-submit"
          @click="submitCreate"
        >
          保存
        </AppButton>
      </template>
    </AppDrawer>

    <!-- Tag drawer -->
    <AppDialog
      v-model="tagOpen"
      :title="editingTagId ? '编辑标签' : '新增标签'"
      size="md"
      data-testid="tag-dialog"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="名称">
          <el-input v-model="tagForm.name" placeholder="标签名，例如 T01" data-testid="tag-name" />
        </el-form-item>
        <el-form-item :label="tagAddressLabel">
          <el-input v-model="tagForm.address" :placeholder="tagAddressPlaceholder" data-testid="tag-address" />
          <p class="form-hint">{{ tagAddressHint }}</p>
        </el-form-item>
        <el-form-item label="数据类型">
          <el-select v-model="tagForm.data_type" data-testid="tag-data-type" style="width: 100%">
            <el-option v-for="type in tagDataTypes" :key="type" :label="type" :value="type" />
          </el-select>
        </el-form-item>
        <template
          v-if="selectedProtocol === 'modbus-tcp' || selectedProtocol.endsWith('-modbus')"
        >
          <el-form-item label="缩放 / 偏移">
            <div class="inline-fields">
              <el-input-number v-model="tagForm.scale" :step="0.1" data-testid="tag-scale" />
              <el-input-number v-model="tagForm.offset" :step="0.1" data-testid="tag-offset" />
            </div>
          </el-form-item>
          <el-form-item label="字节序 / 字序">
            <div class="inline-fields">
              <el-select v-model="tagForm.byte_order" data-testid="tag-byte-order">
                <el-option label="大端" value="big" />
                <el-option label="小端" value="little" />
              </el-select>
              <el-select v-model="tagForm.word_order" data-testid="tag-word-order">
                <el-option label="高字在前" value="big" />
                <el-option label="低字在前" value="little" />
              </el-select>
            </div>
          </el-form-item>
          <el-form-item label="位提取（0-31，留空不提取）">
            <el-input-number
              v-model="tagForm.bit"
              :min="0"
              :max="31"
              :value-on-clear="null"
              data-testid="tag-bit"
            />
          </el-form-item>
        </template>
        <el-form-item label="变化死区">
          <el-input-number
            v-model="tagForm.deadband"
            :min="0"
            :step="0.1"
            :value-on-clear="null"
            data-testid="tag-deadband"
            placeholder="仅变化读取生效"
          />
        </el-form-item>
        <el-form-item label="时间戳来源">
          <el-select v-model="tagForm.timestamp_source" data-testid="tag-timestamp-source" style="width: 100%">
            <el-option label="采集器接收时间" value="collector" />
            <el-option label="协议源时间（OPC UA/MQTT/HTTP）" value="source" />
          </el-select>
        </el-form-item>
        <el-form-item label="采集周期">
          <el-input-number v-model="tagForm.cycle_ms" :min="100" :max="3600000" :step="500" data-testid="tag-cycle" />
          <span class="unit">毫秒</span>
        </el-form-item>
        <el-form-item label="采集模式">
          <el-select v-model="tagForm.acquisition_mode" data-testid="tag-mode" style="width: 100%">
            <el-option label="周期读取" value="cyclic" />
            <el-option label="变化读取" value="on_change" />
            <el-option label="周期 + 变化" value="cyclic_on_change" />
            <el-option
              v-if="selectedProtocol === 'opcua' || selectedProtocol === 'mqtt-bridge'"
              label="订阅"
              value="subscribe"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="访问模式">
          <el-select v-model="tagForm.access" data-testid="tag-access" style="width: 100%">
            <el-option label="只读" value="read" />
            <el-option label="读写" value="readwrite" />
            <el-option label="只写" value="write" />
          </el-select>
        </el-form-item>
        <template v-if="tagForm.access !== 'read'">
          <el-form-item label="写入范围">
            <div class="inline-fields">
              <el-input-number v-model="tagForm.write_min" :step="1" data-testid="tag-write-min" placeholder="下限" />
              <el-input-number v-model="tagForm.write_max" :step="1" data-testid="tag-write-max" placeholder="上限" />
            </div>
          </el-form-item>
          <el-form-item label="允许值">
            <el-input
              v-model="tagForm.write_values_text"
              placeholder="逗号分隔，例如 0,1,2；留空表示不限制"
              data-testid="tag-write-values"
            />
          </el-form-item>
          <el-form-item label="写入二次确认">
            <el-switch v-model="tagForm.write_confirm" data-testid="tag-write-confirm" />
          </el-form-item>
          <el-form-item label="写入需要审批">
            <el-switch v-model="tagForm.requires_approval" data-testid="tag-requires-approval" />
          </el-form-item>
        </template>
        <el-form-item label="点位编码">
          <el-input v-model="tagForm.point_code" placeholder="留空则自动生成" data-testid="tag-point-code" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="tagForm.enabled" data-testid="tag-enabled" />
        </el-form-item>
        <p v-if="tagError" class="form-error" role="alert">{{ tagError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="tagOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          :loading="tagSaving"
          data-testid="tag-save"
          @click="submitTag"
        >
          保存
        </AppButton>
      </template>
    </AppDialog>

    <AppDialog
      v-model="historyOpen"
      title="部署历史"
      size="md"
      data-testid="collector-history-dialog"
    >
      <p v-if="historyLoading" class="state-note" role="status">正在加载部署历史…</p>
      <table v-else class="data-table" data-testid="collector-history-table">
        <thead>
          <tr>
            <th>修订</th>
            <th>部署时间</th>
            <th>标签</th>
            <th>来源</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in historyItems" :key="item.id">
            <td class="mono">v{{ item.revision }}</td>
            <td class="mono">{{ formatTime(item.deployed_at) }}</td>
            <td>{{ item.tag_count }}</td>
            <td class="muted">
              {{ item.rolled_back_from !== null ? `回滚自 v${item.rolled_back_from}` : "部署" }}
            </td>
            <td>
              <AppButton
                v-if="canWrite && selected && item.revision !== selected.deploy_revision"
                type="button"
                size="sm"
                :data-testid="`collector-rollback-${item.revision}`"
                @click="rollbackTo(item)"
              >
                回滚
              </AppButton>
              <span v-else class="muted">当前</span>
            </td>
          </tr>
        </tbody>
      </table>
    </AppDialog>

    <AppDialog
      v-model="retentionOpen"
      title="连接器日志保留"
      size="sm"
      data-testid="collector-retention-dialog"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="保留条数">
          <el-input-number
            v-model="retentionRows"
            :min="50"
            :max="5000"
            :step="50"
            data-testid="collector-retention-rows"
          />
          <span class="unit">条 / 实例</span>
        </el-form-item>
        <el-form-item label="保留天数">
          <el-input-number
            v-model="retentionDays"
            :min="1"
            :max="365"
            data-testid="collector-retention-days"
          />
          <span class="unit">天</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <AppButton @click="retentionOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          data-testid="collector-retention-save"
          @click="saveRetention"
        >
          保存
        </AppButton>
      </template>
    </AppDialog>

    <AppDialog
      v-model="customReadyOpen"
      title="自定义驱动已就绪"
      size="md"
      data-testid="custom-flow-ready-dialog"
    >
      <p>
        “{{ customFlowInstanceName }}”的默认流程已生成，包含配置、读数、健康、写入和 trace
        输出节点。添加标签并部署后，可从诊断面板打开该实例的独立编辑器，在“协议读取逻辑”和“协议写入逻辑”中实现协议。
      </p>
      <p class="form-hint">
        编辑器使用平台账号登录，需要 driver.driver.write 权限。
      </p>
      <template #footer>
        <AppButton @click="customReadyOpen = false">稍后</AppButton>
        <AppButton
          variant="primary"
          :disabled="selected?.status !== 'running'"
          data-testid="custom-flow-open-editor"
          @click="openFlowEditor"
        >
          {{ selected?.status === "running" ? "打开流程编辑器" : "部署后可打开" }}
        </AppButton>
      </template>
    </AppDialog>

    <AppDialog
      v-model="nodePackagesOpen"
      title="节点包"
      size="md"
      data-testid="collector-node-packages-dialog"
    >
      <p class="form-hint">
        选择审核通过的离线节点包。保存后实例 Pod 会重启，启动时校验签名并加载这些节点。
      </p>
      <div v-if="nodePackagesLoading" class="table-state" role="status">
        正在加载节点包…
      </div>
      <p v-else-if="nodePackagesError" class="form-error" role="alert">
        {{ nodePackagesError }}
      </p>
      <div v-else class="node-package-list">
        <label
          v-for="item in nodePackageOptions"
          :key="item.id"
          class="node-package-option"
        >
          <input v-model="nodePackageSelection" type="checkbox" :value="item.id" />
          <span>
            <strong>{{ item.name }}@{{ item.version }}</strong>
            <span class="muted">{{ item.manifest.node_packages }} 个节点模块</span>
          </span>
        </label>
        <p v-if="nodePackageOptions.length === 0" class="form-hint">
          暂无已审核通过的节点包，请先在“节点包”页上传并审核。
        </p>
      </div>
      <template #footer>
        <AppButton @click="nodePackagesOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          :loading="nodePackagesSaving"
          data-testid="collector-node-packages-save"
          @click="saveNodePackages"
        >
          保存并重启
        </AppButton>
      </template>
    </AppDialog>

    <AppDialog
      v-model="resourcesOpen"
      title="实例资源配额"
      size="md"
      data-testid="collector-resources-dialog"
    >
      <p class="form-hint">
        仅对每实例自定义驱动 Pod 生效；保存后运行中的实例会滚动重启。
      </p>
      <el-form label-position="top" @submit.prevent>
        <div class="inline-fields">
          <el-form-item label="CPU 请求">
            <el-input v-model="resourcesForm.cpu_request" placeholder="100m" data-testid="resource-cpu-request" />
          </el-form-item>
          <el-form-item label="CPU 限制">
            <el-input v-model="resourcesForm.cpu_limit" placeholder="500m" data-testid="resource-cpu-limit" />
          </el-form-item>
        </div>
        <div class="inline-fields">
          <el-form-item label="内存请求">
            <el-input v-model="resourcesForm.memory_request" placeholder="128Mi" data-testid="resource-memory-request" />
          </el-form-item>
          <el-form-item label="内存限制">
            <el-input v-model="resourcesForm.memory_limit" placeholder="512Mi" data-testid="resource-memory-limit" />
          </el-form-item>
        </div>
        <p v-if="resourcesError" class="form-error" role="alert">{{ resourcesError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="resourcesOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          :loading="resourcesSaving"
          data-testid="collector-resources-save"
          @click="saveResources"
        >
          保存
        </AppButton>
      </template>
    </AppDialog>

    <AppDialog
      v-model="writeOpen"
      title="写入点位"
      size="md"
      data-testid="tag-write-dialog"
    >
      <div v-if="writeTag" class="write-target">
        <strong>{{ writeTag.name }}</strong>
        <span class="mono muted">{{ writeTag.address }} · {{ writeTag.data_type }}</span>
      </div>
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="写入值">
          <el-select
            v-if="writeTag?.data_type === 'bool'"
            v-model="writeValueText"
            data-testid="tag-write-value"
            style="width: 100%"
          >
            <el-option label="true" value="true" />
            <el-option label="false" value="false" />
          </el-select>
          <el-input
            v-else
            v-model="writeValueText"
            data-testid="tag-write-value"
            placeholder="输入后提交，平台会回读校验"
          />
        </el-form-item>
        <el-checkbox
          v-if="writeTag?.write_confirm"
          v-model="writeConfirm"
          data-testid="tag-write-confirm-check"
        >
          我确认对现场设备执行写入
        </el-checkbox>
        <p v-if="writeError" class="form-error" role="alert">{{ writeError }}</p>
        <div v-if="writeApprovalNeeded" class="approval-callout">
          <p>该写入需要审批：{{ writeApprovalReason || "审批通过后才能执行" }}</p>
          <AppButton
            v-if="!writeApprovalCreated"
            size="sm"
            :loading="writeApprovalBusy"
            data-testid="tag-write-request-approval"
            @click="requestWriteApproval"
          >
            提交写入审批
          </AppButton>
          <span v-else class="muted">审批已提交，通过后可在“审批中心”执行。</span>
        </div>
        <div v-if="writeResult" class="write-result" data-testid="tag-write-result">
          <span>状态：{{ writeStatusLabel(writeResult.status) }}</span>
          <span v-if="writeResult.readback !== null && writeResult.readback !== undefined">
            回读：{{ writeResult.readback }}
          </span>
          <span v-if="writeResult.error" class="form-error">{{ writeResult.error }}</span>
        </div>
      </el-form>
      <template #footer>
        <AppButton @click="writeOpen = false">关闭</AppButton>
        <AppButton
          variant="primary"
          :loading="writeBusy"
          data-testid="tag-write-submit"
          @click="submitWrite"
        >
          提交写入
        </AppButton>
      </template>
    </AppDialog>

    <AppDialog
      v-model="interlockOpen"
      :title="`${interlockTag?.name ?? ''} 写入联锁`"
      size="md"
      data-testid="tag-interlock-dialog"
    >
      <p class="muted interlock-hint">
        联锁读取同实例的另一个点位；条件成立时阻断写入，或要求走审批。
      </p>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>源设备</th><th>源点位</th><th>条件</th><th>动作</th><th>说明</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in interlocks" :key="item.id">
              <td class="mono">{{ item.source_device_code || "本实例" }}</td>
              <td class="mono">{{ item.source_point_code }}</td>
              <td class="muted">{{ item.operator }} {{ item.threshold }}</td>
              <td class="muted">{{ item.action === "block" ? "阻断" : "要求审批" }}</td>
              <td class="muted">{{ item.message || "—" }}</td>
              <td>
                <AppButton size="sm" @click="removeInterlock(item)">删除</AppButton>
              </td>
            </tr>
            <tr v-if="interlocks.length === 0"><td colspan="6" class="muted">暂无联锁</td></tr>
          </tbody>
        </table>
      </div>
      <el-form label-position="top" class="interlock-form" @submit.prevent>
        <div class="inline-fields">
          <el-form-item label="源设备编码（留空当前实例）">
            <el-input v-model="interlockForm.source_device_code" placeholder="例如 LINE-2" />
          </el-form-item>
          <el-form-item label="源点位">
            <el-input v-model="interlockForm.source_point_code" placeholder="例如 RUN" />
          </el-form-item>
          <el-form-item label="条件">
            <el-select v-model="interlockForm.operator">
              <el-option label=">" value="gt" />
              <el-option label="≥" value="gte" />
              <el-option label="<" value="lt" />
              <el-option label="≤" value="lte" />
              <el-option label="=" value="eq" />
              <el-option label="≠" value="ne" />
            </el-select>
          </el-form-item>
          <el-form-item label="阈值">
            <el-input-number v-model="interlockForm.threshold" :step="1" />
          </el-form-item>
        </div>
        <div class="inline-fields">
          <el-form-item label="动作">
            <el-select v-model="interlockForm.action">
              <el-option label="阻断写入" value="block" />
              <el-option label="要求审批" value="approval" />
            </el-select>
          </el-form-item>
          <el-form-item label="提示">
            <el-input v-model="interlockForm.message" placeholder="条件触发时显示" />
          </el-form-item>
        </div>
        <p v-if="interlockError" class="form-error" role="alert">{{ interlockError }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="interlockOpen = false">关闭</AppButton>
        <AppButton variant="primary" :loading="interlockBusy" @click="saveInterlock">
          添加联锁
        </AppButton>
      </template>
    </AppDialog>

    <CsvImportDialog
      v-model="importOpen"
      title="导入标签"
      test-id="tag-import"
      :fields="importFields"
      :import-batch="importBatch"
      @imported="onTagsImported"
    />

    <CollectorFlowDialog
      v-model="flowOpen"
      :instance-id="selected?.id ?? null"
      :instance-name="selected?.name"
    />

    <AppDrawer
      v-model="traceOpen"
      title="报文追踪"
      size="lg"
      data-testid="collector-trace-drawer"
    >
      <div class="trace-controls">
        <el-switch
          v-model="traceEnabled"
          data-testid="trace-toggle"
          active-text="开启追踪"
          @change="onTraceToggle"
        />
        <AppButton type="button" size="sm" @click="tracePaused = !tracePaused">
          {{ tracePaused ? "继续" : "暂停" }}
        </AppButton>
        <AppButton type="button" size="sm" @click="loadTrace">刷新</AppButton>
        <AppButton type="button" size="sm" data-testid="trace-export" @click="exportTrace">
          导出
        </AppButton>
        <AppButton
          v-if="selectedProtocol === 'modbus-tcp'"
          type="button"
          size="sm"
          data-testid="trace-export-pcap"
          @click="exportTracePcap"
        >
          导出 pcap
        </AppButton>
        <AppButton type="button" size="sm" variant="danger" @click="clearTrace">
          清空
        </AppButton>
        <el-select
          v-model="traceDirection"
          clearable
          placeholder="方向"
          style="width: 110px"
        >
          <el-option label="上行" value="up" />
          <el-option label="下行" value="down" />
        </el-select>
        <el-select
          v-model="traceKind"
          clearable
          placeholder="类型"
          style="width: 120px"
        >
          <el-option label="读数" value="reading" />
          <el-option label="健康" value="health" />
          <el-option label="原始帧" value="raw" />
          <el-option label="命令" value="command" />
          <el-option label="影子" value="shadow" />
        </el-select>
        <span class="trace-hint">保留 {{ traceRetention }} 分钟 / 最近 200 条</span>
      </div>

      <p v-if="!traceEnabled" class="state-note">
        追踪未开启。开启后记录驱动上行的读数与健康事件，部署并上报后可见。
      </p>
      <p
        v-else-if="traceLoading && traceEvents.length === 0"
        class="state-note"
        role="status"
      >
        正在加载追踪…
      </p>
      <p v-else-if="traceError" class="form-error" role="alert">{{ traceError }}</p>
      <p v-else-if="traceFiltered.length === 0" class="state-note">
        暂无事件；驱动上报或健康心跳后刷新。
      </p>
      <ul v-else class="trace-list">
        <li v-for="event in traceFiltered" :key="event.id" data-testid="trace-event">
          <div class="trace-meta">
            <span class="mono">{{ formatTime(event.created_at) }}</span>
            <StatusPill
              :label="event.direction === 'up' ? '上行' : '下行'"
              :tone="event.direction === 'up' ? 'online' : 'neutral'"
            />
            <span class="trace-kind">{{ traceKindLabel(event.kind) }}</span>
          </div>
          <pre class="trace-payload">{{ prettyTrace(event.payload) }}</pre>
        </li>
      </ul>
      <template #footer>
        <AppButton @click="traceOpen = false">关闭</AppButton>
      </template>
    </AppDrawer>

    <AppDrawer
      v-model="diffOpen"
      title="与已部署版本比较"
      size="md"
      data-testid="collector-deploy-diff"
    >
      <p v-if="diffLoading" class="state-note" role="status">正在比较…</p>
      <p v-else-if="diffError" class="form-error" role="alert">{{ diffError }}</p>
      <template v-else-if="diff">
        <p v-if="!diff.has_snapshot" class="state-note">
          还没有部署基线，部署一次后即可比较后续改动。
        </p>
        <template v-else>
          <p class="test-summary" :class="{ 'is-ok': diffClean }">
            {{
              diffClean
                ? `与已部署 v${diff.baseline_revision} 一致`
                : `有未部署的改动（基线 v${diff.baseline_revision}）`
            }}
          </p>
          <div v-if="diff.config_changes.length" class="diff-block">
            <h3>连接配置</h3>
            <ul class="diff-list">
              <li v-for="change in diff.config_changes" :key="change.key">
                <span class="mono">{{ change.key }}</span>：
                <span class="diff-before">{{ change.before ?? "—" }}</span>
                →
                <span class="diff-after">{{ change.after ?? "—" }}</span>
              </li>
            </ul>
          </div>
          <div v-if="diff.added.length" class="diff-block">
            <h3>新增标签</h3>
            <ul class="diff-list">
              <li v-for="tag in diff.added" :key="`added-${tag.id}`">
                {{ tag.name }} · <span class="mono">{{ tag.address }}</span>
              </li>
            </ul>
          </div>
          <div v-if="diff.removed.length" class="diff-block">
            <h3>移除标签</h3>
            <ul class="diff-list">
              <li v-for="tag in diff.removed" :key="`removed-${tag.id}`">
                {{ tag.name }} · <span class="mono">{{ tag.address }}</span>
              </li>
            </ul>
          </div>
          <div v-if="diff.changed.length" class="diff-block">
            <h3>修改标签</h3>
            <ul class="diff-list">
              <li v-for="tag in diff.changed" :key="`changed-${tag.id}`">
                <strong>{{ tag.name }}</strong>
                <span
                  v-for="field in tag.fields"
                  :key="field.field"
                  class="diff-field"
                >
                  {{ field.field }}：
                  <span class="diff-before">{{ field.before ?? "—" }}</span>
                  →
                  <span class="diff-after">{{ field.after ?? "—" }}</span>
                </span>
              </li>
            </ul>
          </div>
        </template>
      </template>
      <template #footer>
        <AppButton @click="diffOpen = false">关闭</AppButton>
      </template>
    </AppDrawer>

    <AppDrawer
      v-model="testOpen"
      :title="`连接测试 · ${testName}`"
      size="md"
      data-testid="collector-test-drawer"
    >
      <p v-if="!testResult" class="state-note">暂无测试结果。</p>
      <template v-else>
        <p class="test-summary" :class="{ 'is-ok': testResult.ok }">
          {{ testResult.ok ? "测试通过" : "测试未通过" }} ·
          {{ formatTime(testResult.tested_at) }}
        </p>
        <ul class="check-list">
          <li v-for="check in testResult.checks" :key="check.key" class="check-item">
            <StatusPill
              :label="check.label"
              :tone="check.status === 'pass' ? 'online' : check.status === 'fail' ? 'error' : 'neutral'"
            />
            <span class="check-message">{{ check.message }}</span>
          </li>
        </ul>
      </template>
      <template #footer>
        <AppButton @click="testOpen = false">关闭</AppButton>
        <AppButton
          variant="primary"
          :loading="busyId === testInstanceId"
          @click="rerunTest"
        >
          重新测试
        </AppButton>
      </template>
    </AppDrawer>

    <AppDrawer
      v-model="previewOpen"
      title="部署预览"
      size="md"
      data-testid="collector-deploy-preview"
    >
      <p v-if="previewLoading" class="state-note" role="status">正在检查部署内容…</p>
      <p v-else-if="previewError" class="form-error" role="alert">{{ previewError }}</p>
      <template v-else-if="preview">
        <p class="test-summary" :class="{ 'is-ok': preview.ok }">
          {{ preview.ok ? "可以部署" : "存在需要修正的问题" }}
          <span v-if="preview.device_created" class="preview-note">
            · 将自动创建采集设备 {{ preview.device_code }}
          </span>
        </p>
        <dl class="preview-grid">
          <div><dt>启用标签</dt><dd>{{ preview.enabled_tags }}</dd></div>
          <div><dt>停用标签</dt><dd>{{ preview.disabled_tags }}</dd></div>
          <div><dt>新点位</dt><dd>{{ preview.points_created }}</dd></div>
          <div><dt>复用点位</dt><dd>{{ preview.points_reused }}</dd></div>
        </dl>
        <ul v-if="preview.errors.length" class="issue-list">
          <li v-for="issue in preview.errors" :key="`${issue.tag_id}-${issue.message}`">
            <strong>{{ issue.tag_name || "部署" }}</strong>：{{ issue.message }}
          </li>
        </ul>
        <ul v-if="preview.warnings.length" class="warning-list">
          <li v-for="warning in preview.warnings" :key="warning">{{ warning }}</li>
        </ul>
      </template>
      <template #footer>
        <AppButton @click="previewOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          data-testid="collector-deploy-confirm"
          :disabled="!preview?.ok"
          :loading="deployConfirming"
          @click="confirmDeploy"
        >
          部署
        </AppButton>
      </template>
    </AppDrawer>

    <AppDrawer
      v-model="scanOpen"
      :title="
        selectedProtocol === 'opcua'
          ? '浏览 OPC UA 节点'
          : selectedProtocol === 's7'
            ? '扫描 S7 数据块'
            : '扫描 Modbus 点位'
      "
      size="lg"
      data-testid="collector-scan-drawer"
    >
      <div class="scan-form">
        <template v-if="selectedProtocol === 'opcua'">
          <label class="scan-field scan-field--wide">
            <span>起始节点</span>
            <el-input v-model="scanForm.nodeId" placeholder="ns=0;i=85" />
          </label>
          <label class="scan-field">
            <span>深度</span>
            <el-input-number v-model="scanForm.depth" :min="1" :max="3" />
          </label>
        </template>
        <template v-else-if="selectedProtocol === 's7'">
          <label class="scan-field">
            <span>DB 号</span>
            <el-input-number v-model="scanForm.dbNumber" :min="1" :max="65535" />
          </label>
          <label class="scan-field">
            <span>起始字节</span>
            <el-input-number v-model="scanForm.start" :min="0" :max="65534" />
          </label>
          <label class="scan-field">
            <span>字节数</span>
            <el-input-number v-model="scanForm.count" :min="2" :max="256" :step="2" />
          </label>
        </template>
        <template v-else-if="selectedProtocol === 'modbus-tcp'">
          <label class="scan-field">
            <span>起始地址</span>
            <el-input-number v-model="scanForm.start" :min="0" :max="65535" />
          </label>
          <label class="scan-field">
            <span>数量</span>
            <el-input-number v-model="scanForm.count" :min="1" :max="125" />
          </label>
          <label class="scan-field">
            <span>区域</span>
            <el-select v-model="scanForm.area">
              <el-option label="保持寄存器 HR" value="HR" />
              <el-option label="输入寄存器 IR" value="IR" />
            </el-select>
          </label>
        </template>
        <p v-else class="state-note">
          将读取当前 HTTP Pull 响应或 MQTT Bridge 最近一条消息，并把可读字段路径列为候选标签。
        </p>
        <AppButton
          type="button"
          data-testid="collector-scan-run"
          :loading="scanLoading"
          @click="runScan"
          size="sm"
        >
          开始扫描
        </AppButton>
      </div>
      <p v-if="scanError" class="form-error" role="alert">{{ scanError }}</p>
      <p v-else-if="scanPoints.length === 0" class="state-note">
        选择地址范围后开始扫描，结果可勾选导入为标签。
      </p>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th scope="col" class="check-col">
                <el-checkbox
                  :model-value="scanSelected.length === scanPoints.length"
                  :indeterminate="scanSelected.length > 0 && scanSelected.length < scanPoints.length"
                  aria-label="全选扫描结果"
                  @update:model-value="toggleAllScanPoints"
                />
              </th>
              <th scope="col">地址 / 节点</th>
              <th scope="col">名称 / 类型</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="point in scanPoints" :key="pointKey(point)" data-testid="scan-point-row">
              <td class="check-col">
                <el-checkbox
                  :model-value="scanSelected.includes(pointKey(point))"
                  :aria-label="`选择 ${point.label}`"
                  @update:model-value="(value: boolean) => toggleScanPoint(pointKey(point), value)"
                />
              </td>
              <td class="mono">{{ point.node_id || point.label }}</td>
              <td class="mono">
                {{ point.node_id ? `${point.label} · ${point.node_class || '—'}` : point.value }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <template #footer>
        <span class="footer-note">已选 {{ scanSelected.length }} 项</span>
        <AppButton @click="scanOpen = false">关闭</AppButton>
        <AppButton
          variant="primary"
          data-testid="collector-scan-import"
          :disabled="scanSelected.length === 0"
          :loading="scanImporting"
          @click="importScanned"
        >
          导入选中
        </AppButton>
      </template>
    </AppDrawer>

    <!-- External collector drawer -->
    <AppDialog
      v-model="externalOpen"
      title="新建外部采集器"
      size="sm"
      data-testid="external-create-dialog"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="编码">
          <el-input v-model="externalForm.code" placeholder="edge-1" data-testid="external-code" />
        </el-form-item>
        <el-form-item label="名称">
          <el-input v-model="externalForm.name" placeholder="现场采集器" data-testid="external-name" />
        </el-form-item>
        <p v-if="externalError2" class="form-error" role="alert">{{ externalError2 }}</p>
      </el-form>
      <template #footer>
        <AppButton @click="externalOpen = false">取消</AppButton>
        <AppButton
          variant="primary"
          :loading="externalSaving"
          data-testid="external-create-submit"
          @click="submitExternal"
        >
          创建
        </AppButton>
      </template>
    </AppDialog>

    <el-dialog
      v-model="secretOpen"
      title="采集器密钥"
      width="640px"
      :close-on-click-modal="false"
      data-testid="external-secret-dialog"
    >
      <p class="secret-warning">密钥只显示一次，请立即保存到采集器配置中。</p>
      <code class="secret-value" data-testid="external-secret">{{ secretValue }}</code>
      <p class="secret-hint">拉取配置与上报读数都使用该密钥，请求头为 <code>X-Collector-Secret</code>。</p>
      <pre class="contract">{{ contractExample }}</pre>
      <template #footer>
        <el-button type="primary" data-testid="external-secret-saved" @click="secretOpen = false">我已保存</el-button>
      </template>
    </el-dialog>

    <AppDialog
      v-model="tokenOpen"
      title="采集器凭据"
      size="md"
      data-testid="collector-token-dialog"
    >
      <p class="secret-warning">密钥只显示一次，请立即保存到采集器配置中。轮换后旧密钥立即失效。</p>
      <code class="secret-value" data-testid="collector-token-value">{{ tokenValue }}</code>
      <p class="secret-hint">
        运行时的配置拉取与数据面使用该实例密钥，请求头为 <code>X-Collector-Token</code>。
      </p>
      <template #footer>
        <AppButton data-testid="collector-token-copy" @click="copyCollectorToken">复制</AppButton>
        <AppButton variant="primary" data-testid="collector-token-saved" @click="tokenOpen = false">
          我已保存
        </AppButton>
      </template>
    </AppDialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import PageHeader from "../../components/common/PageHeader.vue";
import CollectorFlowDialog from "./CollectorFlowDialog.vue";
import { AppButton, AppDialog, AppDrawer, SearchInput } from "../../components/ui";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusText from "../../components/common/StatusText.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import CsvImportDialog from "../../components/common/CsvImportDialog.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { useWorkspaceStore } from "../../stores/workspace";
import { useClientPager } from "../../composables/useClientPager";
import { api } from "../../api/client";
import { errorMessage } from "../../api/errors";
import { nodePackagesApi, type NodePackage } from "../../api/nodePackages";
import type { ImportBatch } from "../../api/d2";
import type { CsvImportField, CsvImportPayload } from "../../components/common/csvImport";
import {
  collectorsApi,
  type CollectorDiagnostics,
  type CollectorDriver,
  type CollectorTag,
  type DeployDiff,
  type DeployHistoryItem,
  type DeployPreview,
  type DriverChannel,
  type DriverWrite,
  type TraceEvent,
  type DiscoverPoint,
  type ExternalCollector,
  type TestResult,
  type TagInterlock,
} from "../../api/collectors";
import { approvalsApi } from "../../api/approvals";
import type { DriverInstance } from "../../api/client";

type Tone = "online" | "offline" | "warning" | "error" | "neutral";

const auth = useAuthStore();
const canWrite = computed(() => auth.can("driver.driver.write"));
const route = useRoute();
const router = useRouter();
const detailId = computed(() => {
  const id = Number(route.params.id);
  return Number.isInteger(id) && id > 0 ? id : null;
});
const isDetail = computed(() => detailId.value !== null);
const listTab = ref<"instances" | "external">("instances");
const activeTab = ref<"tags" | "diagnostics">(
  route.query.tab === "diagnostics" ? "diagnostics" : "tags",
);

const catalog = ref<CollectorDriver[]>([]);
const supportedCatalog = computed(() => catalog.value);
const instances = ref<DriverInstance[]>([]);
const instancesLoading = ref(false);
const instancesError = ref("");
const actionError = ref("");
const tagCounts = reactive<Record<number, number>>({});
const busyId = ref<number | null>(null);

const selectedId = ref<number | null>(null);
const tags = ref<CollectorTag[]>([]);
const tagsLoading = ref(false);
const tagsError = ref("");
const selectedTagIds = ref<number[]>([]);
const bulkCycle = ref(5000);
const bulkAccess = ref("");
const allTagsSelected = computed(
  () => tags.value.length > 0 && selectedTagIds.value.length === tags.value.length,
);
const someTagsSelected = computed(
  () => selectedTagIds.value.length > 0 && !allTagsSelected.value,
);
const diagnostics = ref<CollectorDiagnostics | null>(null);
const diagnosticsLoading = ref(false);
const diagnosticsError = ref("");
const liveLogs = ref<CollectorDiagnostics["logs"]>([]);
const logStreaming = ref(false);
let logAbort: AbortController | null = null;
const historyOpen = ref(false);
const historyLoading = ref(false);
const historyItems = ref<DeployHistoryItem[]>([]);
const retentionOpen = ref(false);
const retentionRows = ref(500);
const retentionDays = ref(7);
const healthGroups = computed(() => {
  const groups = diagnostics.value?.health?.metrics?.groups;
  return Array.isArray(groups) ? (groups as Array<Record<string, unknown>>) : [];
});
const healthBuffer = computed(() => {
  const buffer = diagnostics.value?.health?.metrics?.buffer;
  return buffer && typeof buffer === "object"
    ? (buffer as Record<string, unknown>)
    : null;
});
const flowOpen = ref(false);

const testOpen = ref(false);
const testResult = ref<TestResult | null>(null);
const testName = ref("");
const testInstanceId = ref<number | null>(null);

const traceOpen = ref(false);
const traceEnabled = ref(false);
const traceEvents = ref<TraceEvent[]>([]);
const traceLoading = ref(false);
const traceError = ref("");
const tracePaused = ref(false);
const traceDirection = ref("");
const traceKind = ref("");
const traceRetention = ref(60);
let traceTimer: ReturnType<typeof setInterval> | null = null;

const traceFiltered = computed(() =>
  traceEvents.value.filter(
    (event) =>
      (!traceDirection.value || event.direction === traceDirection.value) &&
      (!traceKind.value || event.kind === traceKind.value),
  ),
);

const diffOpen = ref(false);
const diff = ref<DeployDiff | null>(null);
const diffLoading = ref(false);
const diffError = ref("");

const previewOpen = ref(false);
const preview = ref<DeployPreview | null>(null);
const previewLoading = ref(false);
const previewError = ref("");
const previewInstance = ref<DriverInstance | null>(null);
const deployConfirming = ref(false);

const scanOpen = ref(false);
const scanLoading = ref(false);
const scanError = ref("");
const scanPoints = ref<DiscoverPoint[]>([]);
const scanSelected = ref<string[]>([]);
const scanImporting = ref(false);
const scanForm = reactive({
  start: 0,
  count: 16,
  area: "HR",
  nodeId: "ns=0;i=85",
  depth: 2,
  dbNumber: 1,
});

const external = ref<ExternalCollector[]>([]);
const externalLoading = ref(false);
const externalError = ref("");

const createOpen = ref(false);
const customReadyOpen = ref(false);
const nodePackagesOpen = ref(false);
const nodePackagesLoading = ref(false);
const nodePackagesSaving = ref(false);
const nodePackagesError = ref("");
const nodePackageOptions = ref<NodePackage[]>([]);
const nodePackageSelection = ref<number[]>([]);
const resourcesOpen = ref(false);
const resourcesSaving = ref(false);
const resourcesError = ref("");
const resourcesForm = reactive({
  cpu_request: "100m",
  cpu_limit: "500m",
  memory_request: "128Mi",
  memory_limit: "512Mi",
});
const customFlowInstanceId = ref<number | null>(null);
const customFlowInstanceName = ref("");
const saving = ref(false);
const formError = ref("");
const channels = ref<DriverChannel[]>([]);
const channelOptions = computed(() => {
  const protocol = catalog.value.find((item) => item.code === form.driverCode)?.protocol;
  return channels.value.filter((channel) => channel.protocol === protocol);
});
const selectedChannelName = computed(
  () => channels.value.find((channel) => channel.id === form.channelId)?.name ?? "",
);

const form = reactive({
  driverCode: "s7",
  runtime: "python" as "node-red" | "python",
  channelId: null as number | null,
  name: "",
  deviceCode: "",
  ipAddress: "",
  rack: 0,
  slot: 1,
  plcType: "1200/1500",
  host: "",
  port: 502,
  unitId: 1,
  mqttPort: 1883,
  endpoint: "",
  opcUsername: "",
  opcPassword: "",
  opcSecurityPolicy: "None",
  opcSecurityMode: "SignAndEncrypt",
  opcCertificate: "",
  opcPrivateKey: "",
  url: "",
  broker: "",
  topic: "",
  mqttTls: false,
  mqttCaCert: "",
  mqttClientCert: "",
  mqttClientKey: "",
  mqttTlsInsecure: false,
  advancedConfig: "",
});

watch(
  () => form.driverCode,
  (code) => {
    form.runtime = code === "custom-node-red" ? "node-red" : "python";
  },
);

const tagOpen = ref(false);
const tagSaving = ref(false);
const tagError = ref("");
const editingTagId = ref<number | null>(null);
const writeOpen = ref(false);
const writeTag = ref<CollectorTag | null>(null);
const writeValueText = ref("");
const writeConfirm = ref(false);
const writeBusy = ref(false);
const writeError = ref("");
const writeResult = ref<DriverWrite | null>(null);
const writeApprovalNeeded = ref(false);
const writeApprovalReason = ref("");
const writeApprovalBusy = ref(false);
const writeApprovalCreated = ref(false);
const interlockOpen = ref(false);
const interlockTag = ref<CollectorTag | null>(null);
const interlocks = ref<TagInterlock[]>([]);
const interlockBusy = ref(false);
const interlockError = ref("");
const interlockForm = reactive({
  source_device_code: "",
  source_point_code: "",
  operator: "gt" as TagInterlock["operator"],
  threshold: 0,
  action: "block" as TagInterlock["action"],
  message: "",
  enabled: true,
});
const tagForm = reactive({
  name: "",
  comment: "",
  address: "",
  data_type: "real",
  cycle_ms: 1000,
  acquisition_mode: "cyclic",
  access: "read",
  point_code: "",
  scale: 1,
  offset: 0,
  byte_order: "big" as "big" | "little",
  word_order: "big" as "big" | "little",
  bit: null as number | null,
  deadband: null as number | null,
  timestamp_source: "collector" as "collector" | "source",
  write_min: null as number | null,
  write_max: null as number | null,
  write_values_text: "",
  write_confirm: false,
  requires_approval: false,
  enabled: true,
});

const importOpen = ref(false);
const importFields: CsvImportField[] = [
  { key: "name", label: "名称", required: true, aliases: ["名称", "tag", "name"] },
  { key: "address", label: "地址", required: true, aliases: ["地址", "address", "addr"] },
  { key: "data_type", label: "数据类型", aliases: ["数据类型", "type", "data_type"] },
  { key: "cycle_ms", label: "采集周期(ms)", aliases: ["周期", "cycle", "cycle_ms"] },
  { key: "comment", label: "注释", aliases: ["注释", "comment"] },
  { key: "point_code", label: "点位编码", aliases: ["点位", "point", "point_code"] },
  { key: "scale", label: "缩放", aliases: ["scale", "系数"] },
  { key: "offset", label: "偏移", aliases: ["offset", "偏移量"] },
];

const externalOpen = ref(false);
const externalSaving = ref(false);
const externalError2 = ref("");
const externalForm = reactive({ code: "", name: "" });
const secretOpen = ref(false);
const secretValue = ref("");
const tokenOpen = ref(false);
const tokenValue = ref("");
const secretCollector = ref<ExternalCollector | null>(null);

const dataTypes = ["bool", "byte", "int", "dint", "word", "dword", "real"];

const selected = computed(
  () => instances.value.find((item) => item.id === selectedId.value) ?? null,
);
const workspace = useWorkspaceStore();
watch(
  selected,
  (value) => {
    if (value) workspace.rename(route.path, `数据采集 · ${value.name}`);
  },
  { immediate: true },
);
const GENERIC_PROTOCOLS = new Set([
  "snmp",
  "ethernet-ip",
  "mitsubishi-modbus",
  "omron-modbus",
  "delta-modbus",
  "bacnet",
  "iec104",
]);
const isGenericProtocol = computed(() =>
  GENERIC_PROTOCOLS.has(
    catalog.value.find((item) => item.code === form.driverCode)?.protocol ?? "",
  ),
);
const selectedProtocol = computed(() => {
  const instance = selected.value;
  if (!instance) return "";
  return catalog.value.find((driver) => driver.id === instance.driver_id)?.code ?? "";
});
const duplicateAddresses = computed(() => {
  const counts = new Map<string, number>();
  for (const tag of tags.value) {
    const key = (tag.address || "").trim().toUpperCase();
    if (key) counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return [...counts.entries()]
    .filter(([, count]) => count > 1)
    .map(([address]) => address)
    .sort();
});
const duplicateAddressSet = computed(() => new Set(duplicateAddresses.value));
const diffClean = computed(
  () =>
    Boolean(diff.value?.has_snapshot) &&
    diff.value!.added.length === 0 &&
    diff.value!.removed.length === 0 &&
    diff.value!.changed.length === 0 &&
    diff.value!.config_changes.length === 0,
);
const tagDataTypes = computed(() => {
  if (
    selectedProtocol.value === "modbus-tcp" ||
    selectedProtocol.value.endsWith("-modbus")
  ) {
    return ["bool", "uint16", "int16", "uint32", "int32", "float32", "float64"];
  }
  if (selectedProtocol.value === "s7") {
    return ["bool", "byte", "int", "dint", "word", "dword", "real"];
  }
  return ["bool", "int", "real", "string"];
});
const tagAddressLabel = computed(() => {
  switch (selectedProtocol.value) {
    case "modbus-tcp":
    case "mitsubishi-modbus":
    case "omron-modbus":
    case "delta-modbus":
      return "寄存器地址";
    case "snmp":
      return "OID";
    case "ethernet-ip":
      return "标签名";
    case "bacnet":
      return "对象:属性";
    case "iec104":
      return "类型:信息对象地址";
    case "opcua":
      return "NodeId";
    case "http-pull":
    case "mqtt-bridge":
      return "JSON 路径";
    default:
      return "PLC 地址";
  }
});
const tagAddressPlaceholder = computed(() => {
  switch (selectedProtocol.value) {
    case "modbus-tcp":
    case "mitsubishi-modbus":
    case "omron-modbus":
    case "delta-modbus":
      return "HR:0 / IR:10 / C:0 / 40001";
    case "snmp":
      return "1.3.6.1.2.1.1.3.0";
    case "ethernet-ip":
      return "Motor1.Speed";
    case "bacnet":
      return "analog-input,1:present-value";
    case "iec104":
      return "M_ME_NC_1:1001";
    case "opcua":
      return "ns=2;s=Channel1.Device1.Tag1";
    case "http-pull":
    case "mqtt-bridge":
      return "data.temperature";
    default:
      return "DB1.DBD0 / M0.0";
  }
});
const tagAddressHint = computed(() => {
  switch (selectedProtocol.value) {
    case "modbus-tcp":
    case "mitsubishi-modbus":
    case "omron-modbus":
    case "delta-modbus":
      return "HR=保持寄存器，IR=输入寄存器，C=线圈，DI=离散输入。";
    case "snmp":
      return "填写 OID；SNMP v2c/v3 GET 读取。";
    case "ethernet-ip":
      return "填写 Logix 标签名，数组用 Tag[0]。";
    case "bacnet":
      return "对象标识:属性，例如 analog-input,1:present-value。";
    case "iec104":
      return "类型:IOA，例如 M_ME_NC_1:1001；省略类型时按数据类型推断。";
    case "opcua":
      return "填写 OPC UA 节点的 NodeId；本版不做在线浏览。";
    case "http-pull":
    case "mqtt-bridge":
      return "从返回 JSON 中取值的点分路径。";
    default:
      return "支持 DB1.DBX0.0、DB1.DBW4、DB1.DBD6、M0.0、I0.0、Q0.0。";
  }
});

const searchTerm = ref("");
const statusFilter = ref<"all" | "running" | "error" | "stopped">("all");
const filteredInstances = computed(() => {
  const term = searchTerm.value.trim().toLowerCase();
  return instances.value.filter((item) => {
    if (statusFilter.value !== "all" && item.status !== statusFilter.value) {
      return false;
    }
    if (!term) return true;
    return [
      item.name,
      protocolLabel(item),
      addressLabel(item),
      item.device_code ?? "",
    ].some((value) => value.toLowerCase().includes(term));
  });
});

const orderedInstances = computed(() =>
  [...filteredInstances.value].sort((left, right) => right.id - left.id),
);
const {
  page: listPage,
  pageSize: listPageSize,
  paged: listRows,
  setPage: setListPage,
  setPageSize: setListPageSize,
} = useClientPager(orderedInstances, 50);

const tenantCode = computed(() => auth.tenantCode ?? "<租户编码>");
const contractExample = computed(() => {
  const code = secretCollector.value?.code ?? "<采集器编码>";
  return `GET  /api/v1/collector-ingest/${tenantCode.value}/${code}/config
POST /api/v1/collector-ingest/${tenantCode.value}/${code}/readings
Header: X-Collector-Secret: <密钥>
{
  "device_code": "PLC-1",
  "readings": [
    {"point": "T01", "ts": "2026-11-26T10:00:00Z", "value": 42.5}
  ]
}`;
});

function protocolLabel(item: DriverInstance): string {
  const driver = catalog.value.find((entry) => entry.id === item.driver_id);
  return driver ? driver.name : `#${item.driver_id}`;
}

function addressLabel(item: DriverInstance): string {
  const config = item.config as Record<string, unknown>;
  if (config.ip_address) {
    return `${config.ip_address} (${config.rack_number ?? 0}/${config.slot_number ?? 1})`;
  }
  return String(config.host || config.endpoint || config.url || config.broker || "—");
}

function statusLabel(status: string): string {
  if (status === "running") return "运行中";
  if (status === "error") return "异常";
  if (status === "stopped") return "已停止";
  return status || "未知";
}

function statusTone(status: string): Tone {
  if (status === "running") return "online";
  if (status === "error") return "error";
  return "offline";
}

function modeLabel(mode: string): string {
  if (mode === "on_change") return "变化";
  if (mode === "cyclic_on_change") return "周期+变化";
  if (mode === "subscribe") return "订阅";
  return "周期";
}

function accessLabel(access: string): string {
  if (access === "read") return "只读";
  if (access === "readwrite") return "读写";
  if (access === "write") return "只写";
  return access;
}

function writeStatusLabel(status: string): string {
  if (status === "pending") return "等待下发";
  if (status === "sent") return "已下发";
  if (status === "verified") return "回读一致";
  if (status === "failed") return "写入失败";
  if (status === "unknown") return "结果未知";
  if (status === "cancelled") return "已取消";
  return status;
}

function formatTime(raw: string): string {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  return Number.isNaN(date.getTime()) ? raw : date.toLocaleString("zh-CN", { hour12: false });
}

function formatBytes(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const index = Math.min(
    units.length - 1,
    Math.floor(Math.log(value) / Math.log(1024)),
  );
  return `${(value / 1024 ** index).toFixed(index ? 1 : 0)} ${units[index]}`;
}

async function loadCatalog() {
  try {
    catalog.value = canWrite.value
      ? await collectorsApi.ensureCatalog()
      : await collectorsApi.catalog();
  } catch (err) {
    actionError.value = `加载协议目录失败：${errorMessage(err)}`;
  }
}

async function loadInstances() {
  instancesLoading.value = true;
  instancesError.value = "";
  try {
    instances.value = await collectorsApi.instances();
    for (const item of instances.value) {
      tagCounts[item.id] = item.tag_count ?? 0;
    }
  } catch (err) {
    instancesError.value = `加载数据源失败：${errorMessage(err)}`;
  } finally {
    instancesLoading.value = false;
  }
}

function toggleTag(id: number, checked: boolean) {
  selectedTagIds.value = checked
    ? [...selectedTagIds.value, id]
    : selectedTagIds.value.filter((item) => item !== id);
}

function toggleAllTags(checked: boolean) {
  selectedTagIds.value = checked ? tags.value.map((tag) => tag.id) : [];
}

async function applyBulkCycle() {
  if (!selected.value || selectedTagIds.value.length === 0) return;
  try {
    await collectorsApi.bulkTags(selected.value.id, {
      ids: selectedTagIds.value,
      cycle_ms: bulkCycle.value,
    });
    selectedTagIds.value = [];
    await loadTags(selected.value.id);
    ElMessage.success("采集周期已更新");
  } catch (err) {
    tagsError.value = `批量更新失败：${errorMessage(err)}`;
  }
}

async function applyBulkAccess() {
  if (!selected.value || selectedTagIds.value.length === 0 || !bulkAccess.value) return;
  try {
    await collectorsApi.bulkTags(selected.value.id, {
      ids: selectedTagIds.value,
      access: bulkAccess.value,
    });
    selectedTagIds.value = [];
    bulkAccess.value = "";
    await loadTags(selected.value.id);
    ElMessage.success("访问模式已更新");
  } catch (err) {
    tagsError.value = `批量更新失败：${errorMessage(err)}`;
  }
}

async function loadTags(instanceId: number) {
  tagsLoading.value = true;
  selectedTagIds.value = [];
  tagsError.value = "";
  try {
    tags.value = await collectorsApi.tags(instanceId);
  } catch (err) {
    tagsError.value = `加载标签失败：${errorMessage(err)}`;
  } finally {
    tagsLoading.value = false;
  }
}

async function loadDiagnostics(instanceId: number | null | undefined) {
  if (!instanceId) return;
  diagnosticsLoading.value = true;
  diagnosticsError.value = "";
  try {
    diagnostics.value = await collectorsApi.diagnostics(instanceId);
    liveLogs.value = [...(diagnostics.value.logs ?? [])];
    const lastId = liveLogs.value.length
      ? liveLogs.value[0].id
      : 0;
    startLogStream(instanceId, lastId);
  } catch (err) {
    diagnosticsError.value = `加载诊断失败：${errorMessage(err)}`;
  } finally {
    diagnosticsLoading.value = false;
  }
}

function stopLogStream() {
  logAbort?.abort();
  logAbort = null;
  logStreaming.value = false;
}

async function startLogStream(instanceId: number, afterId: number) {
  stopLogStream();
  const token = localStorage.getItem("induhub_token");
  if (!token) return;
  const controller = new AbortController();
  logAbort = controller;
  logStreaming.value = true;
  try {
    const response = await fetch(
      `/api/v1/driver-instances/${instanceId}/logs/stream?after_id=${afterId}`,
      {
        headers: { Authorization: `Bearer ${token}` },
        signal: controller.signal,
      },
    );
    if (!response.ok || !response.body) return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() ?? "";
      for (const chunk of chunks) {
        const line = chunk.split("\n").find((item) => item.startsWith("data: "));
        if (!line) continue;
        try {
          const entry = JSON.parse(line.slice(6)) as CollectorDiagnostics["logs"][number];
          if (!liveLogs.value.some((item) => item.id === entry.id)) {
            liveLogs.value = [entry, ...liveLogs.value].slice(0, 200);
          }
        } catch {
          // Ignore keepalive or malformed stream frames.
        }
      }
    }
  } catch (err) {
    if (!(err instanceof DOMException && err.name === "AbortError")) {
      logStreaming.value = false;
    }
  } finally {
    if (logAbort === controller) {
      logStreaming.value = false;
      logAbort = null;
      if (!controller.signal.aborted) {
        window.setTimeout(
          () => startLogStream(instanceId, liveLogs.value[0]?.id ?? afterId),
          2000,
        );
      }
    }
  }
}

async function select(item: DriverInstance) {
  selectedId.value = item.id;
  diagnostics.value = null;
  await Promise.all([loadTags(item.id), loadDiagnostics(item.id)]);
}

function openDetail(item: DriverInstance) {
  void router.push(`/collectors/${item.id}`);
}

async function syncDetail() {
  const id = detailId.value;
  if (id === null) return;
  const item = instances.value.find((entry) => entry.id === id);
  if (!item || selectedId.value === id) return;
  await select(item);
}

async function loadChannels() {
  try {
    channels.value = await collectorsApi.channels();
  } catch {
    channels.value = [];
  }
}

function openCreate() {
  formError.value = "";
  Object.assign(form, {
    driverCode: supportedCatalog.value[0]?.code ?? "s7",
    channelId: null,
    name: "",
    deviceCode: "",
    ipAddress: "",
    rack: 0,
    slot: 1,
    plcType: "1200/1500",
    host: "",
    port: 502,
    unitId: 1,
    mqttPort: 1883,
    endpoint: "",
    url: "",
    broker: "",
    topic: "",
  });
  createOpen.value = true;
}

function buildConfig(): Record<string, unknown> {
  const config: Record<string, unknown> = { device_code: form.deviceCode.trim() };
  if (form.channelId) return config;
  if (form.driverCode === "s7") {
    config.ip_address = form.ipAddress.trim();
    config.rack_number = form.rack;
    config.slot_number = form.slot;
    config.plc_type = form.plcType;
  } else if (form.driverCode === "modbus-tcp") {
    config.host = form.host.trim();
    config.port = form.port;
    config.unit_id = form.unitId;
  } else if (form.driverCode === "opcua") {
    config.endpoint = form.endpoint.trim();
    if (form.opcUsername.trim()) config.username = form.opcUsername.trim();
    if (form.opcPassword) config.password = form.opcPassword;
    config.security_policy = form.opcSecurityPolicy;
    if (form.opcSecurityPolicy !== "None") {
      config.security_mode = form.opcSecurityMode;
      config.certificate = form.opcCertificate.trim();
      config.private_key = form.opcPrivateKey.trim();
    }
  } else if (form.driverCode === "http-pull") {
    config.url = form.url.trim();
  } else if (form.driverCode === "mqtt-bridge") {
    config.broker = form.broker.trim();
    config.port = form.mqttPort;
    config.topic = form.topic.trim();
    config.tls = form.mqttTls;
    if (form.mqttTls) {
      config.ca_cert = form.mqttCaCert.trim();
      config.client_cert = form.mqttClientCert.trim();
      config.client_key = form.mqttClientKey.trim();
      config.tls_insecure = form.mqttTlsInsecure;
    }
  } else if (isGenericProtocol.value) {
    try {
      const parsed = JSON.parse(form.advancedConfig || "{}");
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("协议配置必须是 JSON 对象");
      }
      Object.assign(config, parsed);
    } catch {
      throw new Error("协议配置必须是有效的 JSON 对象");
    }
  }
  return config;
}

async function submitCreate() {
  formError.value = "";
  const driver = catalog.value.find((item) => item.code === form.driverCode);
  if (!driver) {
    formError.value = "请选择协议";
    return;
  }
  if (!form.name.trim() || !form.deviceCode.trim()) {
    formError.value = "名称和设备编码不能为空";
    return;
  }
  if (driver.code === "custom-node-red") {
    if (form.runtime !== "node-red") {
      formError.value = "自定义驱动必须使用 Node-RED 运行时";
      return;
    }
  } else if (
    form.runtime !== "python" ||
    ![
      "modbus-tcp",
      "s7",
      "opcua",
      "http-pull",
      "mqtt-bridge",
      "snmp",
      "ethernet-ip",
      "mitsubishi-modbus",
      "omron-modbus",
      "delta-modbus",
      "bacnet",
      "iec104",
    ].includes(driver.protocol)
  ) {
    formError.value = "标准驱动必须使用 Python Collector";
    return;
  }
  saving.value = true;
  try {
    const instance = await collectorsApi.createInstance({
      driver_id: driver.id,
      name: form.name.trim(),
      device_code: form.deviceCode.trim(),
      channel_id: form.channelId ?? undefined,
      runtime: form.runtime,
      config: buildConfig(),
    });
    createOpen.value = false;
    if (driver.code === "custom-node-red") {
      await collectorsApi.customFlowTemplate(instance.id);
      customFlowInstanceId.value = instance.id;
      customFlowInstanceName.value = instance.name;
      customReadyOpen.value = true;
    }
    await loadInstances();
    await select(instance);
    if (instance.collector_token) {
      showCollectorToken(instance.collector_token);
    }
    ElMessage.success(
      driver.code === "custom-node-red"
        ? "自定义驱动已创建，默认流程已生成"
        : "数据源已创建，请添加标签后部署",
    );
  } catch (err) {
    formError.value = `保存失败：${errorMessage(err)}`;
  } finally {
    saving.value = false;
  }
}

async function regenerateCustomFlow() {
  if (!selected.value) return;
  const confirmed = await confirmDestructive(
    "重置模板会覆盖当前自定义流程，未保存的修改会丢失。",
    "重置流程模板",
    { confirmButtonText: "重置", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.customFlowTemplate(selected.value.id);
    ElMessage.success("默认流程模板已重新生成，请重新部署");
  } catch (err) {
    ElMessage.error(`生成失败：${errorMessage(err)}`);
  }
}

function openFlowEditor() {
  customReadyOpen.value = false;
  const instanceId = selected.value?.id ?? customFlowInstanceId.value;
  if (!instanceId) return;
  window.open(`/red/${instanceId}/`, "_blank", "noopener");
}

async function openNodePackages() {
  if (!selected.value) return;
  nodePackagesOpen.value = true;
  nodePackagesLoading.value = true;
  nodePackagesError.value = "";
  try {
    const data = await nodePackagesApi.instancePackages(selected.value.id);
    nodePackageOptions.value = data.available;
    nodePackageSelection.value = data.assigned;
  } catch (err) {
    nodePackagesError.value = errorMessage(err);
  } finally {
    nodePackagesLoading.value = false;
  }
}

async function saveNodePackages() {
  if (!selected.value) return;
  nodePackagesSaving.value = true;
  nodePackagesError.value = "";
  try {
    await nodePackagesApi.assign(
      selected.value.id,
      nodePackageSelection.value,
    );
    ElMessage.success("节点包已保存；运行中的实例会重启加载");
    nodePackagesOpen.value = false;
    await loadInstances();
  } catch (err) {
    nodePackagesError.value = errorMessage(err);
  } finally {
    nodePackagesSaving.value = false;
  }
}

function openResources() {
  if (!selected.value) return;
  const current = selected.value.resources ?? {};
  Object.assign(resourcesForm, {
    cpu_request: current.cpu_request ?? "100m",
    cpu_limit: current.cpu_limit ?? "500m",
    memory_request: current.memory_request ?? "128Mi",
    memory_limit: current.memory_limit ?? "512Mi",
  });
  resourcesError.value = "";
  resourcesOpen.value = true;
}

async function saveResources() {
  if (!selected.value) return;
  resourcesSaving.value = true;
  resourcesError.value = "";
  try {
    await collectorsApi.setResources(selected.value.id, { ...resourcesForm });
    ElMessage.success("资源配额已保存，实例将滚动重启");
    resourcesOpen.value = false;
    await loadInstances();
  } catch (err) {
    resourcesError.value = errorMessage(err);
  } finally {
    resourcesSaving.value = false;
  }
}

function showCollectorToken(value: string) {
  tokenValue.value = value;
  tokenOpen.value = true;
}

async function copyCollectorToken() {
  try {
    await navigator.clipboard.writeText(tokenValue.value);
    ElMessage.success("密钥已复制");
  } catch {
    ElMessage.error("复制失败，请手动选择密钥");
  }
}

function onCollectorCommand(command: string, item: DriverInstance) {
  if (command === "rotate") void rotateToken(item);
  else if (command === "test") void runTest(item);
}

function onTagCommand(command: string, tag: CollectorTag) {
  if (command === "write") openWrite(tag);
  else if (command === "interlocks") void openInterlocks(tag);
  else if (command === "delete") void removeTag(tag);
}

async function rotateToken(item: DriverInstance) {
  const confirmed = await confirmDestructive(
    `轮换「${item.name}」的采集密钥？旧密钥会立即失效。`,
    "轮换密钥",
    { confirmButtonText: "轮换", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  busyId.value = item.id;
  try {
    const result = await collectorsApi.rotateCollectorToken(item.id);
    showCollectorToken(result.collector_token);
    await loadInstances();
    ElMessage.success("密钥已轮换，请更新采集器配置");
  } catch (err) {
    ElMessage.error(`轮换失败：${errorMessage(err)}`);
  } finally {
    busyId.value = null;
  }
}

function openTag(tag?: CollectorTag) {
  tagError.value = "";
  editingTagId.value = tag?.id ?? null;
  Object.assign(tagForm, {
    name: tag?.name ?? "",
    comment: tag?.comment ?? "",
    address: tag?.address ?? "",
    data_type:
      tag?.data_type ??
      (selectedProtocol.value === "modbus-tcp" ? "uint16" : "real"),
    cycle_ms: tag?.cycle_ms ?? 1000,
    acquisition_mode: tag?.acquisition_mode ?? "cyclic",
    access: tag?.access ?? "read",
    point_code: tag?.point_code ?? "",
    scale: tag?.scale ?? 1,
    offset: tag?.offset ?? 0,
    byte_order: tag?.byte_order ?? "big",
    word_order: tag?.word_order ?? "big",
    bit: tag?.bit ?? null,
    deadband: tag?.deadband ?? null,
    timestamp_source: tag?.timestamp_source ?? "collector",
    write_min: tag?.write_min ?? null,
    write_max: tag?.write_max ?? null,
    write_values_text: Array.isArray(tag?.write_values)
      ? tag.write_values.join(",")
      : "",
    write_confirm: tag?.write_confirm ?? false,
    requires_approval: tag?.requires_approval ?? false,
    enabled: tag?.enabled ?? true,
  });
  tagOpen.value = true;
}

async function submitTag() {
  if (!selected.value) return;
  tagError.value = "";
  if (!tagForm.name.trim() || !tagForm.address.trim()) {
    tagError.value = "名称和地址不能为空";
    return;
  }
  tagSaving.value = true;
  try {
    const { write_values_text, ...rest } = tagForm;
    const values = write_values_text
      .split(",")
      .map((value) => value.trim())
      .filter(Boolean)
      .map((value) => (Number.isNaN(Number(value)) ? value : Number(value)));
    const body = {
      ...rest,
      write_values: values.length ? values : null,
    };
    if (editingTagId.value) {
      await collectorsApi.updateTag(selected.value.id, editingTagId.value, body);
    } else {
      await collectorsApi.createTag(selected.value.id, body);
    }
    tagOpen.value = false;
    await loadTags(selected.value.id);
    await loadDiagnostics(selected.value.id);
    ElMessage.success("标签已保存");
  } catch (err) {
    tagError.value = `保存失败：${errorMessage(err)}`;
  } finally {
    tagSaving.value = false;
  }
}

function openWrite(tag: CollectorTag) {
  writeTag.value = tag;
  writeValueText.value = "";
  writeConfirm.value = false;
  writeResult.value = null;
  writeError.value = "";
  writeApprovalNeeded.value = false;
  writeApprovalReason.value = "";
  writeApprovalCreated.value = false;
  writeOpen.value = true;
}

function parseWriteValue(tag: CollectorTag): unknown {
  const raw = writeValueText.value.trim();
  if (!raw) throw new Error("请输入写入值");
  if (tag.data_type === "bool") return raw === "true";
  const numeric = [
    "int16",
    "uint16",
    "int32",
    "uint32",
    "float32",
    "float64",
    "real",
    "word",
    "dword",
    "int",
  ].includes(tag.data_type);
  if (numeric) {
    const value = Number(raw);
    if (!Number.isFinite(value)) throw new Error("请输入有效数字");
    return value;
  }
  return raw;
}

async function submitWrite() {
  if (!selected.value || !writeTag.value) return;
  writeError.value = "";
  writeApprovalNeeded.value = false;
  writeApprovalReason.value = "";
  writeApprovalCreated.value = false;
  writeBusy.value = true;
  try {
    const value = parseWriteValue(writeTag.value);
    const created = await collectorsApi.createWrite(selected.value.id, {
      tag_id: writeTag.value.id,
      value,
      confirm: writeConfirm.value,
    });
    writeResult.value = created;
    ElMessage.success("写入已提交，等待回读");
    await pollWrite(created.write_id);
  } catch (err) {
    const code = errorCode(err);
    if (code === "APPROVAL_REQUIRED") {
      writeApprovalNeeded.value = true;
      writeApprovalReason.value = errorDetail(err, "reason");
    } else {
      writeError.value = `写入失败：${errorMessage(err)}`;
    }
  } finally {
    writeBusy.value = false;
  }
}

function errorCode(err: unknown): string {
  const data = (err as { response?: { data?: { code?: string } } })?.response
    ?.data;
  return data?.code ?? "";
}

function errorDetail(err: unknown, key: string): string {
  const data = (
    err as {
      response?: { data?: { details?: Record<string, unknown> } };
    }
  )?.response?.data;
  const value = data?.details?.[key];
  return typeof value === "string" ? value : "";
}

async function requestWriteApproval() {
  if (!selected.value || !writeTag.value) return;
  writeApprovalBusy.value = true;
  writeError.value = "";
  try {
    const value = parseWriteValue(writeTag.value);
    await approvalsApi.createWrite({
      instance_id: selected.value.id,
      tag_id: writeTag.value.id,
      value,
      confirm: writeConfirm.value,
      reason: writeApprovalReason.value || "点位写入审批",
    });
    writeApprovalCreated.value = true;
    ElMessage.success("写入审批已提交");
  } catch (err) {
    writeError.value = `提交审批失败：${errorMessage(err)}`;
  } finally {
    writeApprovalBusy.value = false;
  }
}

async function openInterlocks(tag: CollectorTag) {
  if (!selected.value) return;
  interlockTag.value = tag;
  interlockError.value = "";
  Object.assign(interlockForm, {
    source_device_code: "",
    source_point_code: "",
    operator: "gt",
    threshold: 0,
    action: "block",
    message: "",
    enabled: true,
  });
  interlockOpen.value = true;
  await loadInterlocks();
}

async function loadInterlocks() {
  if (!selected.value || !interlockTag.value) return;
  try {
    interlocks.value = await collectorsApi.interlocks(
      selected.value.id,
      interlockTag.value.id,
    );
  } catch (err) {
    interlockError.value = errorMessage(err);
  }
}

async function saveInterlock() {
  if (!selected.value || !interlockTag.value) return;
  if (!interlockForm.source_point_code.trim()) {
    interlockError.value = "请填写源点位";
    return;
  }
  interlockBusy.value = true;
  interlockError.value = "";
  try {
    await collectorsApi.createInterlock(
      selected.value.id,
      interlockTag.value.id,
      { ...interlockForm },
    );
    Object.assign(interlockForm, {
      source_device_code: "",
      source_point_code: "",
      operator: "gt",
      threshold: 0,
      action: "block",
      message: "",
      enabled: true,
    });
    await loadInterlocks();
    ElMessage.success("联锁已添加");
  } catch (err) {
    interlockError.value = errorMessage(err);
  } finally {
    interlockBusy.value = false;
  }
}

async function removeInterlock(item: TagInterlock) {
  if (!selected.value || !interlockTag.value) return;
  try {
    await collectorsApi.deleteInterlock(
      selected.value.id,
      interlockTag.value.id,
      item.id,
    );
    await loadInterlocks();
  } catch (err) {
    interlockError.value = errorMessage(err);
  }
}

async function pollWrite(writeId: string) {
  const terminal = ["verified", "failed", "unknown", "cancelled"];
  for (let attempt = 0; attempt < 15; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1000));
    if (!selected.value) return;
    try {
      const rows = await collectorsApi.writes(selected.value.id);
      const found = rows.find((row) => row.write_id === writeId);
      if (found) {
        writeResult.value = found;
        if (terminal.includes(found.status)) return;
      }
    } catch {
      return;
    }
  }
}

async function removeTag(tag: CollectorTag) {
  if (!selected.value) return;
  try {
    await ElMessageBox.confirm(`删除标签「${tag.name}」？`, "删除标签", {
      type: "warning",
      confirmButtonText: "删除",
      cancelButtonText: "取消",
    });
  } catch {
    return;
  }
  try {
    await collectorsApi.deleteTag(selected.value.id, tag.id);
    await loadTags(selected.value.id);
    ElMessage.success("标签已删除");
  } catch (err) {
    actionError.value = `删除失败：${errorMessage(err)}`;
  }
}

async function importBatch(payload: CsvImportPayload): Promise<ImportBatch> {
  if (!selected.value) {
    throw new Error("请选择数据源");
  }
  const { data } = await api.post(`/driver-instances/${selected.value.id}/tags/import`, {
    csv: payload.csv,
    mapping: payload.mapping,
  });
  return data as ImportBatch;
}

async function onTagsImported(result: ImportBatch) {
  importOpen.value = false;
  if (selected.value) {
    await loadTags(selected.value.id);
    await loadDiagnostics(selected.value.id);
  }
  ElMessage.success(`导入完成：创建 ${result.created}，失败 ${result.failed}`);
}

async function runTest(item: DriverInstance) {
  busyId.value = item.id;
  actionError.value = "";
  testName.value = item.name;
  testInstanceId.value = item.id;
  try {
    const result = await collectorsApi.test(item.id);
    testResult.value = result;
    testOpen.value = true;
    ElMessage[result.ok ? "success" : "warning"](
      result.ok ? "连接测试通过" : "连接测试未通过",
    );
    await loadDiagnostics(item.id);
  } catch (err) {
    actionError.value = `测试失败：${errorMessage(err)}`;
  } finally {
    busyId.value = null;
  }
}

async function rerunTest() {
  const item = instances.value.find((entry) => entry.id === testInstanceId.value);
  if (item) await runTest(item);
}

async function runDeploy(item: DriverInstance) {
  previewInstance.value = item;
  previewOpen.value = true;
  await loadPreview(item);
}

async function openTrace(): Promise<void> {
  traceOpen.value = true;
  tracePaused.value = false;
  await loadTrace();
}

async function loadTrace(): Promise<void> {
  if (!selected.value) return;
  traceLoading.value = true;
  traceError.value = "";
  try {
    const data = await collectorsApi.trace(selected.value.id);
    traceEnabled.value = data.enabled;
    traceEvents.value = data.items;
    traceRetention.value = data.retention_minutes;
  } catch (err) {
    traceError.value = `加载追踪失败：${errorMessage(err)}`;
  } finally {
    traceLoading.value = false;
  }
}

function exportTrace() {
  if (!selected.value) return;
  const payload = {
    instance: selected.value.name,
    exported_at: new Date().toISOString(),
    items: traceEvents.value,
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `trace-${selected.value.id}-${Date.now()}.json`;
  link.click();
  URL.revokeObjectURL(url);
}

async function exportTracePcap() {
  if (!selected.value) return;
  const token = localStorage.getItem("induhub_token");
  if (!token) return;
  try {
    const response = await fetch(
      `/api/v1/driver-instances/${selected.value.id}/trace/export.pcap`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.message || `HTTP ${response.status}`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `trace-${selected.value.id}.pcap`;
    link.click();
    URL.revokeObjectURL(url);
  } catch (err) {
    ElMessage.error(`导出 pcap 失败：${errorMessage(err)}`);
  }
}

async function onTraceToggle(value: boolean | string | number): Promise<void> {
  if (!selected.value) return;
  try {
    traceEnabled.value = await collectorsApi.setTrace(
      selected.value.id,
      Boolean(value),
    );
    if (!traceEnabled.value) traceEvents.value = [];
    ElMessage.success(traceEnabled.value ? "追踪已开启" : "追踪已关闭");
  } catch (err) {
    traceEnabled.value = !Boolean(value);
    traceError.value = `切换追踪失败：${errorMessage(err)}`;
  }
}

async function clearTrace(): Promise<void> {
  if (!selected.value) return;
  const confirmed = await confirmDestructive(
    "清空当前采集器的追踪事件？",
    "清空追踪",
    { confirmButtonText: "清空", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.clearTrace(selected.value.id);
    traceEvents.value = [];
    ElMessage.success("追踪已清空");
  } catch (err) {
    traceError.value = `清空失败：${errorMessage(err)}`;
  }
}

function traceKindLabel(kind: string): string {
  return (
    { reading: "读数", health: "健康", raw: "原始帧", command: "命令", shadow: "影子" }[kind] ??
    kind
  );
}

function prettyTrace(payload: Record<string, unknown>): string {
  try {
    return JSON.stringify(payload, null, 2);
  } catch {
    return String(payload);
  }
}

function restartTraceTimer(): void {
  if (traceTimer) clearInterval(traceTimer);
  traceTimer = null;
  if (traceOpen.value && traceEnabled.value && !tracePaused.value) {
    traceTimer = setInterval(() => void loadTrace(), 2000);
  }
}

watch([traceOpen, traceEnabled, tracePaused], restartTraceTimer);

onUnmounted(() => {
  if (traceTimer) clearInterval(traceTimer);
  stopLogStream();
});

async function openDiff() {
  if (!selected.value) return;
  diffOpen.value = true;
  diffLoading.value = true;
  diffError.value = "";
  diff.value = null;
  try {
    diff.value = await collectorsApi.deployDiff(selected.value.id);
  } catch (err) {
    diffError.value = `加载部署差异失败：${errorMessage(err)}`;
  } finally {
    diffLoading.value = false;
  }
}

async function openHistory() {
  if (!selected.value) return;
  historyOpen.value = true;
  historyLoading.value = true;
  try {
    historyItems.value = await collectorsApi.deployHistory(selected.value.id);
  } catch (err) {
    ElMessage.error(`加载部署历史失败：${errorMessage(err)}`);
  } finally {
    historyLoading.value = false;
  }
}

async function rollbackTo(item: DeployHistoryItem) {
  if (!selected.value) return;
  const confirmed = await confirmDestructive(
    `回滚到修订 v${item.revision}？当前标签和配置会被该版本覆盖。`,
    "回滚部署",
    { confirmButtonText: "回滚", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.rollbackDeploy(selected.value.id, item.revision);
    await loadInstances();
    await loadTags(selected.value.id);
    await loadDiagnostics(selected.value.id);
    await openHistory();
    ElMessage.success(`已回滚到 v${item.revision}`);
  } catch (err) {
    ElMessage.error(`回滚失败：${errorMessage(err)}`);
  }
}

async function migrateRuntime() {
  if (!selected.value) return;
  const confirmed = await confirmDestructive(
    "切换到 Python Collector 会先停止当前实例，之后需要重新部署。",
    "迁移运行时",
    { confirmButtonText: "迁移", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.switchRuntime(selected.value.id, "python");
    await loadInstances();
    ElMessage.success("已切换到 Python Collector，请重新部署");
  } catch (err) {
    ElMessage.error(`迁移失败：${errorMessage(err)}`);
  }
}

async function toggleDeployApproval() {
  if (!selected.value) return;
  try {
    await collectorsApi.setDeployApproval(
      selected.value.id,
      !selected.value.requires_deploy_approval,
    );
    ElMessage.success(
      selected.value.requires_deploy_approval ? "已关闭部署审批" : "已开启部署审批",
    );
    await loadInstances();
  } catch (err) {
    actionError.value = errorMessage(err);
  }
}

async function toggleWriteLock() {
  if (!selected.value) return;
  const next = !selected.value.write_locked;
  const confirmed = await confirmDestructive(
    next
      ? "锁定后该采集器会拒绝所有写入请求。"
      : "解锁后允许对该采集器的可写点位下发写入。",
    next ? "锁定写入" : "解锁写入",
    { confirmButtonText: next ? "锁定" : "解锁", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await collectorsApi.setWriteLock(selected.value.id, next);
    await loadInstances();
    ElMessage.success(next ? "写入已锁定" : "写入已解锁");
  } catch (err) {
    ElMessage.error(`操作失败：${errorMessage(err)}`);
  }
}

function openRetention() {
  retentionRows.value = selected.value?.log_retention_rows ?? 500;
  retentionDays.value = selected.value?.log_retention_days ?? 7;
  retentionOpen.value = true;
}

async function saveRetention() {
  if (!selected.value) return;
  try {
    await collectorsApi.setLogRetention(
      selected.value.id,
      retentionRows.value,
      retentionDays.value,
    );
    retentionOpen.value = false;
    await loadInstances();
    ElMessage.success("日志保留已更新");
  } catch (err) {
    ElMessage.error(`保存失败：${errorMessage(err)}`);
  }
}

async function loadPreview(item: DriverInstance) {
  previewLoading.value = true;
  previewError.value = "";
  preview.value = null;
  try {
    preview.value = await collectorsApi.deployPreview(item.id);
  } catch (err) {
    previewError.value = `加载部署预览失败：${errorMessage(err)}`;
  } finally {
    previewLoading.value = false;
  }
}

async function confirmDeploy() {
  const item = previewInstance.value;
  if (!item || !preview.value?.ok) return;
  deployConfirming.value = true;
  actionError.value = "";
  try {
    const result = await collectorsApi.deploy(item.id);
    ElMessage.success(
      `已部署 v${result.deploy_revision}：${result.tags} 个标签，设备 ${result.device_code}`,
    );
    previewOpen.value = false;
    await loadInstances();
    await loadDiagnostics(item.id);
    if (selectedId.value === item.id) await loadTags(item.id);
  } catch (err) {
    if (errorCode(err) === "APPROVAL_REQUIRED") {
      try {
        await approvalsApi.createDeploy({
          instance_id: item.id,
          action: "deploy",
          reason: "采集器部署审批",
        });
        ElMessage.success("部署审批已提交，通过后可在审批中心执行");
      } catch (requestError) {
        actionError.value = `提交部署审批失败：${errorMessage(requestError)}`;
      }
    } else {
      actionError.value = `部署失败：${errorMessage(err)}`;
    }
  } finally {
    deployConfirming.value = false;
  }
}

function openScan() {
  scanForm.start = 0;
  scanForm.count = 16;
  scanForm.area = "HR";
  scanForm.nodeId = "ns=0;i=85";
  scanForm.depth = 2;
  scanForm.dbNumber = 1;
  scanError.value = "";
  scanPoints.value = [];
  scanSelected.value = [];
  scanOpen.value = true;
}

async function runScan() {
  if (!selected.value) return;
  scanLoading.value = true;
  scanError.value = "";
  scanPoints.value = [];
  scanSelected.value = [];
  try {
    const protocol = selectedProtocol.value;
    const opcua = protocol === "opcua";
    const s7 = protocol === "s7";
    const result = await collectorsApi.discover(selected.value.id, {
      start: opcua ? 0 : scanForm.start,
      count: opcua ? 1 : scanForm.count,
      area: scanForm.area,
      ...(opcua
        ? { node_id: scanForm.nodeId, depth: scanForm.depth }
        : {}),
      ...(s7 ? { db_number: scanForm.dbNumber } : {}),
    });
    if (!result.supported) {
      scanError.value = result.error || "当前协议不支持点位扫描";
      return;
    }
    if (result.error) {
      scanError.value = result.error;
      return;
    }
    scanPoints.value = result.points;
    scanSelected.value = result.points.map((point) => pointKey(point));
  } catch (err) {
    scanError.value = `扫描失败：${errorMessage(err)}`;
  } finally {
    scanLoading.value = false;
  }
}

function pointKey(point: DiscoverPoint): string {
  return point.node_id || point.label || String(point.address);
}

function toggleScanPoint(key: string, value: boolean) {
  if (value) {
    if (!scanSelected.value.includes(key)) {
      scanSelected.value = [...scanSelected.value, key];
    }
  } else {
    scanSelected.value = scanSelected.value.filter((item) => item !== key);
  }
}

function toggleAllScanPoints(value: boolean) {
  scanSelected.value = value ? scanPoints.value.map((point) => pointKey(point)) : [];
}

async function importScanned() {
  if (!selected.value || scanSelected.value.length === 0) return;
  scanImporting.value = true;
  const names = new Set(tags.value.map((tag) => tag.name));
  let created = 0;
  const failures: string[] = [];
  try {
    const opcua = selectedProtocol.value === "opcua";
    const s7 = selectedProtocol.value === "s7";
    const http = selectedProtocol.value === "http-pull";
    const mqtt = selectedProtocol.value === "mqtt-bridge";
    const pathBased = http || mqtt;
    for (const point of scanPoints.value) {
      if (!scanSelected.value.includes(pointKey(point))) continue;
      const base =
        opcua || s7 || pathBased
          ? point.label.replace(/[^A-Za-z0-9_]+/g, "_").replace(/^_+|_+$/g, "") ||
            "Node"
          : `REG_${point.address}`;
      let name = base;
      let suffix = 2;
      while (names.has(name)) {
        name = `${base}_${suffix}`;
        suffix += 1;
      }
      try {
        await collectorsApi.createTag(selected.value.id, {
          name,
          address: opcua || pathBased ? point.node_id || point.label : point.label,
          data_type:
            opcua || pathBased
              ? pathBased && typeof point.value === "string"
                ? "string"
                : "float64"
              : "uint16",
          cycle_ms: 1000,
          acquisition_mode: "cyclic",
          access: "read",
          enabled: true,
          scale: 1,
          offset: 0,
        });
        names.add(name);
        created += 1;
      } catch (err) {
        failures.push(`${point.label}：${errorMessage(err)}`);
      }
    }
    await loadTags(selected.value.id);
    if (failures.length === 0) {
      ElMessage.success(`已导入 ${created} 个标签`);
      scanSelected.value = [];
    } else {
      scanError.value = `导入 ${created} 个，失败 ${failures.length} 个：${failures[0]}`;
    }
  } finally {
    scanImporting.value = false;
  }
}

function exportTags() {
  if (!selected.value || tags.value.length === 0) return;
  const header = [
    "name",
    "address",
    "data_type",
    "cycle_ms",
    "acquisition_mode",
    "access",
    "point_code",
    "scale",
    "offset",
    "enabled",
  ];
  const rows = tags.value.map((tag) =>
    [
      tag.name,
      tag.address,
      tag.data_type,
      tag.cycle_ms,
      tag.acquisition_mode,
      tag.access,
      tag.point_code,
      tag.scale,
      tag.offset,
      tag.enabled,
    ]
      .map((value) => `"${String(value).replaceAll('"', '""')}"`)
      .join(","),
  );
  const blob = new Blob([`﻿${[header.join(","), ...rows].join("\n")}`], {
    type: "text/csv;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `tags-${selected.value.name}.csv`;
  anchor.click();
  URL.revokeObjectURL(url);
}

async function deleteSelectedTags() {
  if (!selected.value || selectedTagIds.value.length === 0) return;
  const count = selectedTagIds.value.length;
  const confirmed = await confirmDestructive(
    `删除 ${count} 个标签？未部署的修改会丢失，已写入的点位不会被删除。`,
    "删除标签",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  const instanceId = selected.value.id;
  try {
    const deleted = await collectorsApi.bulkDeleteTags(instanceId, selectedTagIds.value);
    ElMessage.success(`已删除 ${deleted} 个标签`);
    await loadTags(instanceId);
  } catch (err) {
    tagsError.value = `批量删除失败：${errorMessage(err)}`;
  }
}

async function loadExternal() {
  externalLoading.value = true;
  externalError.value = "";
  try {
    external.value = await collectorsApi.external();
  } catch (err) {
    externalError.value = `加载外部采集器失败：${errorMessage(err)}`;
  } finally {
    externalLoading.value = false;
  }
}

function openExternal() {
  externalError2.value = "";
  externalForm.code = "";
  externalForm.name = "";
  externalOpen.value = true;
}

async function submitExternal() {
  externalError2.value = "";
  if (!externalForm.code.trim() || !externalForm.name.trim()) {
    externalError2.value = "编码和名称不能为空";
    return;
  }
  externalSaving.value = true;
  try {
    const result = await collectorsApi.createExternal({
      code: externalForm.code.trim(),
      name: externalForm.name.trim(),
    });
    externalOpen.value = false;
    secretCollector.value = result.collector;
    secretValue.value = result.secret;
    secretOpen.value = true;
    await loadExternal();
  } catch (err) {
    externalError2.value = `创建失败：${errorMessage(err)}`;
  } finally {
    externalSaving.value = false;
  }
}

async function rotateExternal(item: ExternalCollector) {
  try {
    const result = await collectorsApi.rotateExternal(item.id);
    secretCollector.value = result.collector;
    secretValue.value = result.secret;
    secretOpen.value = true;
    await loadExternal();
  } catch (err) {
    externalError.value = `轮换失败：${errorMessage(err)}`;
  }
}

async function removeExternal(item: ExternalCollector) {
  try {
    await ElMessageBox.confirm(`删除采集器「${item.name}」？`, "删除采集器", {
      type: "warning",
      confirmButtonText: "删除",
      cancelButtonText: "取消",
    });
  } catch {
    return;
  }
  try {
    await collectorsApi.deleteExternal(item.id);
    await loadExternal();
    ElMessage.success("采集器已删除");
  } catch (err) {
    externalError.value = `删除失败：${errorMessage(err)}`;
  }
}

onMounted(async () => {
  await loadCatalog();
  await Promise.all([loadInstances(), loadExternal(), loadChannels()]);
  if (route.query.create === "1" && canWrite.value) createOpen.value = true;
  await syncDetail();
});

watch(
  () => route.params.id,
  async () => {
    selectedTagIds.value = [];
    if (detailId.value === null) {
      selectedId.value = null;
      return;
    }
    await syncDetail();
  },
);
</script>

<style scoped>
.collectors-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.detail-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: var(--space-2);
}

.detail-head-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.detail-title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-xl);
  font-weight: 600;
}

.detail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
}

.detail-head-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.back-link {
  align-self: flex-start;
  color: var(--muted);
  font-size: var(--text-sm);
}

.back-link:hover {
  color: var(--ink);
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}

.detail-missing {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px;
}

.collector-row {
  cursor: pointer;
}

.action-banner {
  margin: 0;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.toolbar-search {
  width: 240px;
}

.toolbar-select {
  width: 140px;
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

.surface-meta {
  color: var(--muted);
  font-size: var(--text-xs);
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
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}
.data-table th,
.data-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--line);
  text-align: left;
}
.data-table th {
  color: var(--muted);
  font-weight: 500;
}
.approval-callout {
  margin: 8px 0;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-muted);
  font-size: var(--text-sm);
}
.approval-callout p {
  margin: 0 0 8px;
}
.interlock-hint {
  margin: 0 0 10px;
  font-size: var(--text-sm);
}
.interlock-form {
  margin-top: 14px;
}

.check-col {
  width: 42px;
}

.bulk-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--line-soft);
  background: var(--surface-muted);
  font-size: var(--text-sm);
}

.collector-table {
  min-width: 920px;
}

.tag-table {
  min-width: 980px;
}

.external-table {
  min-width: 720px;
}

.collector-table tbody tr[data-testid="collector-row"] {
  cursor: pointer;
}

.collector-table tbody tr.selected td {
  background: var(--blue-soft);
}

.collector-name {
  color: var(--ink);
  font-weight: 600;
}

.address {
  color: var(--muted);
}

.tag-name {
  display: block;
  font-weight: 600;
}

.tag-comment {
  display: block;
  margin-top: 2px;
  color: var(--muted);
  font-size: var(--text-xs);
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

.diagnostic-strip {
  display: flex;
  flex-wrap: wrap;
  margin: 0;
  padding: 0;
}

.diagnostic-item {
  min-width: 150px;
  flex: 1 1 150px;
  padding: 12px 14px;
  border-right: 1px solid var(--line-soft);
  border-bottom: 1px solid var(--line-soft);
}

.diagnostic-item--wide {
  flex: 2 1 260px;
}

.diagnostic-item dt {
  color: var(--muted);
  font-size: var(--text-xs);
}

.diagnostic-item dd {
  margin: 4px 0 0;
  color: var(--ink);
  font-size: var(--text-sm);
}

.error-text {
  color: var(--red);
  word-break: break-all;
}

.inline-fields {
  display: flex;
  gap: 10px;
}

.unit {
  margin-left: 8px;
  color: var(--muted);
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: var(--text-sm);
}

.secret-warning {
  margin: 0 0 10px;
  color: var(--amber);
  font-weight: 600;
}

.secret-value {
  display: block;
  padding: 12px;
  border-radius: var(--radius);
  background: var(--surface-muted);
  font-size: var(--text-sm);
  word-break: break-all;
}

.secret-hint {
  color: var(--muted);
  font-size: var(--text-sm);
}

.contract {
  padding: 12px;
  border-radius: var(--radius);
  background: var(--surface-muted);
  font-size: var(--text-sm);
  overflow-x: auto;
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
  .toolbar-search {
    width: 100%;
  }

  .toolbar-select {
    width: 100%;
  }

  .toolbar-count,
  .push-right,
  .surface-actions {
    margin-left: 0;
  }
}

.state-error .app-button { margin-left: 8px; }
.duplicate-warning {
  margin: 0;
  padding: 8px 12px;
  border: 1px solid color-mix(in srgb, var(--amber, #d97706) 35%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber, #d97706) 6%, var(--card));
  color: var(--ink);
  font-size: var(--text-xs);
}

.tag-table tr.is-duplicate td {
  background: color-mix(in srgb, var(--amber, #d97706) 6%, var(--card));
}

.test-summary {
  margin: 0 0 12px;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 28%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.test-summary.is-ok {
  border-color: color-mix(in srgb, var(--green, #12805c) 28%, var(--line));
  background: color-mix(in srgb, var(--green, #12805c) 5%, var(--card));
  color: var(--green, #12805c);
}

.check-list,
.issue-list,
.warning-list {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.check-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
}

.check-message {
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.preview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0 0 12px;
}

.preview-grid div {
  padding: 9px 11px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
}

.preview-grid dt {
  color: var(--muted);
  font-size: var(--text-xs);
}

.preview-grid dd {
  margin: 4px 0 0;
  color: var(--ink);
  font-size: var(--text-lg);
  font-weight: 650;
}

.issue-list li,
.warning-list li {
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.issue-list li {
  border: 1px solid color-mix(in srgb, var(--red) 28%, var(--line));
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
}

.warning-list li {
  border: 1px solid color-mix(in srgb, var(--amber, #d97706) 32%, var(--line));
  background: color-mix(in srgb, var(--amber, #d97706) 6%, var(--card));
  color: var(--ink);
}

.preview-note {
  font-weight: 400;
}

.scan-form {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  margin-bottom: 14px;
}

.scan-field--wide {
  flex: 1 1 260px;
}

.scan-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  color: var(--muted);
  font-size: var(--text-xs);
}
.diff-block {
  margin-top: 14px;
}

.diff-block h3 {
  margin: 0 0 8px;
  color: var(--ink);
  font-size: var(--text-sm);
  font-weight: 650;
}

.diff-list {
  display: grid;
  gap: 7px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.diff-list li {
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.diff-field {
  display: inline-block;
  margin-left: 10px;
  color: var(--muted);
}

.diff-before {
  color: var(--red);
  text-decoration: line-through;
}

.diff-after {
  color: var(--green, #12805c);
  font-weight: 600;
}
.trace-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
}

.trace-hint {
  color: var(--muted);
  font-size: var(--text-xs);
}

.trace-list {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.log-list {
  display: grid;
  gap: 6px;
  max-height: 260px;
  margin: 0;
  padding: 0;
  overflow: auto;
  list-style: none;
}

.log-list li {
  display: grid;
  grid-template-columns: auto auto 1fr;
  gap: 10px;
  padding: 6px 8px;
  border-bottom: 1px solid var(--line);
  font-size: var(--text-xs);
}

.trace-list li {
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
}

.trace-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--muted);
  font-size: var(--text-xs);
}

.trace-kind {
  color: var(--ink);
  font-weight: 600;
}

.trace-payload {
  margin: 8px 0 0;
  padding: 8px 10px;
  overflow-x: auto;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}

.node-package-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.node-package-option {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.node-package-option span {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
</style>
