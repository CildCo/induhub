<template>
  <section class="properties" aria-label="组件属性" data-testid="widget-properties">
    <h2 class="panel-title">组件属性</h2>

    <p v-if="!widget" class="empty-hint">选择一个组件以编辑属性。</p>

    <template v-else>
      <div class="field">
        <span class="field-label">标题</span>
        <el-input
          :model-value="widget.title"
          maxlength="128"
          placeholder="组件标题"
          data-testid="prop-title"
          @update:model-value="setTitle"
        />
      </div>

      <p class="type-hint">
        <IndustrialIcon :name="WIDGET_ICONS[widget.type]" :size="14" />
        <span>{{ WIDGET_LABELS[widget.type] }}</span>
        <span class="mono type-code">{{ widget.type }}</span>
      </p>

      <p v-if="devicesError" class="inline-error" role="alert">
        {{ devicesError }}
      </p>
      <p v-if="pointsError" class="inline-error" role="alert">
        {{ pointsError }}
      </p>

      <div class="field breakpoint-field" data-testid="prop-breakpoints">
        <span class="field-label">断点布局</span>
        <span class="field-hint">
          窄屏用这里的 12 列坐标覆盖组件位置和大小；未开启时沿用主布局。
        </span>
        <div
          v-for="breakpoint in BREAKPOINTS"
          :key="`breakpoint-${breakpoint.key}`"
          class="breakpoint-block"
        >
          <label class="switch-field">
            <span class="field-label">{{ breakpoint.label }}</span>
            <el-switch
              :model-value="hasBreakpoint(breakpoint.key)"
              :data-testid="`prop-breakpoint-${breakpoint.key}`"
              @update:model-value="
                toggleBreakpoint(breakpoint.key, $event === true)
              "
            />
          </label>
          <div
            v-if="widget.breakpoints?.[breakpoint.key]"
            class="breakpoint-grid"
          >
            <label
              v-for="field in BREAKPOINT_FIELDS"
              :key="`${breakpoint.key}-${field}`"
              class="field"
            >
              <span class="field-label">{{ field.toUpperCase() }}</span>
              <el-input
                type="number"
                :model-value="
                  breakpointValue(breakpoint.key, field)
                "
                :data-testid="`prop-breakpoint-${breakpoint.key}-${field}`"
                @change="
                  setBreakpointValue(breakpoint.key, field, $event)
                "
              />
            </label>
          </div>
        </div>
      </div>

      <template v-if="widget.type === 'timeseries'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位（可多选）</span>
          <el-select
            :model-value="stringArray(config.point_codes)"
            multiple
            filterable
            collapse-tags
            placeholder="选择点位"
            data-testid="prop-points"
            @update:model-value="setConfig('point_codes', stringArray($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">时间范围</span>
            <el-select
              :model-value="selectString(config.range, '24h')"
              data-testid="prop-range"
              @update:model-value="setConfig('range', selectString($event, '24h'))"
            >
              <el-option label="最近 1 小时" value="1h" />
              <el-option label="最近 24 小时" value="24h" />
              <el-option label="最近 7 天" value="7d" />
              <el-option label="最近 30 天" value="30d" />
            </el-select>
          </label>
          <label class="field">
            <span class="field-label">聚合</span>
            <el-select
              :model-value="selectString(config.agg, 'avg')"
              data-testid="prop-agg"
              @update:model-value="setConfig('agg', selectString($event, 'avg'))"
            >
              <el-option label="平均" value="avg" />
              <el-option label="最小" value="min" />
              <el-option label="最大" value="max" />
              <el-option label="计数" value="count" />
            </el-select>
          </label>
        </div>
        <label class="switch-field">
          <span class="field-label">实时追加</span>
          <el-switch
            :model-value="config.live === true"
            data-testid="prop-live"
            @update:model-value="setConfig('live', $event === true)"
          />
        </label>
      </template>

      <template v-else-if="widget.type === 'gauge'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">最小值</span>
            <el-input
              type="number"
              :model-value="numberText(config.min)"
              @change="setNumber('min', 0, $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">最大值</span>
            <el-input
              type="number"
              :model-value="numberText(config.max)"
              @change="setNumber('max', 100, $event)"
            />
          </label>
        </div>
        <label class="field">
          <span class="field-label">单位</span>
          <el-input
            :model-value="stringValue(config.unit)"
            maxlength="24"
            placeholder="例如 m³/h"
            @update:model-value="setConfig('unit', $event)"
          />
        </label>
      </template>

      <template v-else-if="widget.type === 'stat'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">单位</span>
            <el-input
              :model-value="stringValue(config.unit)"
              maxlength="24"
              @update:model-value="setConfig('unit', $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">小数位</span>
            <el-input
              type="number"
              :model-value="numberText(config.precision, 1)"
              @change="setPrecision"
            />
          </label>
        </div>
      </template>

      <template v-else-if="widget.type === 'table'">
        <div class="field">
          <span class="field-label">设备（可多选）</span>
          <el-select
            :model-value="refArray(config.device_ids)"
            multiple
            filterable
            collapse-tags
            placeholder="选择设备"
            data-testid="prop-devices"
            @update:model-value="setConfig('device_ids', refArray($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
        </div>
        <div class="field">
          <span class="field-label">点位（可多选）</span>
          <el-select
            :model-value="stringArray(config.point_codes)"
            multiple
            filterable
            collapse-tags
            placeholder="选择点位"
            data-testid="prop-points"
            @update:model-value="setConfig('point_codes', stringArray($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
      </template>

      <template v-else-if="widget.type === 'text'">
        <label class="field">
          <span class="field-label">文本内容</span>
          <el-input
            :model-value="stringValue(config.content)"
            type="textarea"
            :rows="8"
            maxlength="4000"
            show-word-limit
            placeholder="纯文本，换行会原样显示"
            data-testid="prop-text"
            @update:model-value="setConfig('content', $event)"
          />
        </label>
      </template>

      <template v-else-if="widget.type === 'tank'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">最小值</span>
            <el-input
              type="number"
              :model-value="numberText(config.min)"
              @change="setNumber('min', 0, $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">最大值</span>
            <el-input
              type="number"
              :model-value="numberText(config.max)"
              @change="setNumber('max', 100, $event)"
            />
          </label>
        </div>
        <label class="field">
          <span class="field-label">单位</span>
          <el-input
            :model-value="stringValue(config.unit)"
            maxlength="24"
            @update:model-value="setConfig('unit', $event)"
          />
        </label>
      </template>

      <template v-else-if="widget.type === 'pump'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <label class="field">
          <span class="field-label">运行值</span>
          <el-input
            type="number"
            :model-value="numberText(config.on_value, 1)"
            @change="setNumber('on_value', 1, $event)"
          />
          <span class="field-hint">点位值等于该值视为运行。</span>
        </label>
      </template>

      <template v-else-if="widget.type === 'valve'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <label class="field">
          <span class="field-label">开启值</span>
          <el-input
            type="number"
            :model-value="numberText(config.open_value, 1)"
            @change="setNumber('open_value', 1, $event)"
          />
          <span class="field-hint">点位值等于该值视为开启。</span>
        </label>
      </template>

      <template v-else-if="widget.type === 'status'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
      </template>

      <template v-else-if="widget.type === 'alarm-list'">
        <label class="field">
          <span class="field-label">告警状态</span>
          <el-select
            :model-value="alarmStatus(config.status)"
            data-testid="prop-alarm-status"
            @update:model-value="setAlarmStatus"
          >
            <el-option label="全部" value="" />
            <el-option label="活动" value="active" />
            <el-option label="已确认" value="acknowledged" />
            <el-option label="已静默" value="silenced" />
          </el-select>
        </label>
        <label class="field">
          <span class="field-label">条数上限</span>
          <el-input
            type="number"
            :model-value="numberText(config.limit, 20)"
            @change="setLimit"
          />
        </label>
      </template>

      <template v-else-if="widget.type === 'pipe'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">方向</span>
            <el-select
              :model-value="selectString(config.orientation, 'horizontal')"
              data-testid="prop-pipe-orientation"
              @update:model-value="setOrientation"
            >
              <el-option label="水平" value="horizontal" />
              <el-option label="垂直" value="vertical" />
            </el-select>
          </label>
          <label class="field">
            <span class="field-label">粗细 (px)</span>
            <el-input
              type="number"
              :model-value="numberText(config.thickness, 6)"
              data-testid="prop-pipe-thickness"
              @change="setThickness"
            />
          </label>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">颜色</span>
            <el-color-picker
              :model-value="colorValue(config.color)"
              data-testid="prop-pipe-color"
              @change="onColorChange"
            />
          </label>
          <label class="field">
            <span class="field-label">流动值</span>
            <el-input
              type="number"
              :model-value="numberText(config.active_value, 1)"
              @change="setNumber('active_value', 1, $event)"
            />
            <span class="field-hint">点位值等于该值时显示流动。</span>
          </label>
        </div>
      </template>

      <template v-else-if="widget.type === 'connector'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <div class="field">
          <span class="field-label">点位（可选，显示实时值）</span>
          <el-select
            :model-value="stringRef(config.point_code)"
            filterable
            clearable
            placeholder="选择点位"
            data-testid="prop-point"
            @update:model-value="setConfig('point_code', stringRef($event))"
          >
            <el-option
              v-for="variable in pointVariables"
              :key="`point-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="point in pointOptions"
              :key="`${point.device_id}-${point.code}`"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <span v-if="pointsLoading" class="field-hint">正在加载点位…</span>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">样式</span>
            <el-select
              :model-value="selectString(config.variant, 'straight')"
              data-testid="prop-connector-variant"
              @update:model-value="setConnectorVariant"
            >
              <el-option label="直线" value="straight" />
              <el-option label="折线" value="elbow" />
              <el-option label="三通" value="tee" />
              <el-option label="箭头" value="arrow" />
            </el-select>
          </label>
          <label class="field">
            <span class="field-label">方向</span>
            <el-select
              :model-value="selectString(config.orientation, 'horizontal')"
              data-testid="prop-connector-orientation"
              @update:model-value="setOrientation"
            >
              <el-option label="水平" value="horizontal" />
              <el-option label="垂直" value="vertical" />
            </el-select>
          </label>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">粗细 (px)</span>
            <el-input
              type="number"
              :model-value="numberText(config.thickness, 6)"
              data-testid="prop-connector-thickness"
              @change="setThickness"
            />
          </label>
          <label class="field">
            <span class="field-label">颜色</span>
            <el-color-picker
              :model-value="colorValue(config.color)"
              data-testid="prop-connector-color"
              @change="onColorChange"
            />
          </label>
        </div>
        <div class="field-row">
          <label class="field">
            <span class="field-label">标签（可选）</span>
            <el-input
              :model-value="stringValue(config.label)"
              maxlength="32"
              placeholder="例如 进水"
              data-testid="prop-connector-label"
              @update:model-value="setConfig('label', $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">单位（可选）</span>
            <el-input
              :model-value="stringValue(config.unit)"
              maxlength="24"
              placeholder="例如 m³/h"
              @update:model-value="setConfig('unit', $event)"
            />
          </label>
        </div>
      </template>

      <template v-else-if="widget.type === 'command-button'">
        <div class="field">
          <span class="field-label">设备</span>
          <el-select
            :model-value="refValue(config.device_id)"
            filterable
            clearable
            placeholder="选择设备"
            data-testid="prop-device"
            @update:model-value="setConfig('device_id', refValue($event))"
          >
            <el-option
              v-for="variable in deviceVariables"
              :key="`device-var-${variable.key}`"
              :label="`变量：${variable.key}`"
              :value="toPlaceholder(variable.key)"
            />
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="deviceLabel(device.id)"
              :value="device.id"
            />
          </el-select>
          <span v-if="devicesLoading" class="field-hint">正在加载设备…</span>
        </div>
        <label class="field">
          <span class="field-label">服务标识</span>
          <el-input
            :model-value="stringValue(config.service)"
            maxlength="128"
            placeholder="例如 start"
            data-testid="prop-command-service"
            @update:model-value="setConfig('service', $event)"
          />
        </label>
        <div class="field-row">
          <label class="field">
            <span class="field-label">按钮文字</span>
            <el-input
              :model-value="stringValue(config.label)"
              maxlength="32"
              data-testid="prop-command-label"
              @update:model-value="setConfig('label', $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">按住时长 (ms)</span>
            <el-input
              type="number"
              :model-value="numberText(config.hold_ms, 800)"
              data-testid="prop-command-hold"
              @update:model-value="setHoldMs"
            />
          </label>
        </div>
        <label class="field">
          <span class="field-label">命令参数</span>
          <div v-if="!paramsAdvanced" class="param-rows">
            <div
              v-for="(row, index) in paramRows"
              :key="`param-${index}`"
              class="param-row"
            >
              <el-input
                v-model="row.key"
                placeholder="参数名"
                @input="paramsError = ''"
                @blur="commitParamRows"
              />
              <el-input
                v-model="row.value"
                placeholder="值"
                @input="paramsError = ''"
                @blur="commitParamRows"
              />
              <button
                type="button"
                class="param-remove"
                aria-label="删除参数"
                :disabled="paramRows.length === 1"
                @click="removeParamRow(index)"
              >
                ×
              </button>
            </div>
            <button type="button" class="param-add" @click="addParamRow">
              添加参数
            </button>
          </div>
          <el-input
            v-else
            :model-value="paramsText"
            type="textarea"
            :rows="6"
            placeholder='{"mode":"eco"}'
            data-testid="prop-command-params"
            @update:model-value="onParamsDraft"
            @blur="commitParams"
          />
          <AppButton
            type="button"
            data-testid="prop-command-params-advanced"
            @click="toggleParamsAdvanced"
            variant="ghost" size="sm"
            class="form-toggle"
          >
            {{ paramsAdvanced ? "用表填写参数" : "高级：直接编辑 JSON" }}
          </AppButton>
          <span
            v-if="paramsError"
            class="inline-error"
            role="alert"
            data-testid="prop-command-params-error"
          >
            {{ paramsError }}
          </span>
        </label>
      </template>

      <template v-else-if="widget.type === 'alarm-banner'">
        <label class="field">
          <span class="field-label">告警状态</span>
          <el-select
            :model-value="alarmStatus(config.status)"
            data-testid="prop-alarm-status"
            @update:model-value="setAlarmStatus"
          >
            <el-option label="全部" value="" />
            <el-option label="活动" value="active" />
            <el-option label="已确认" value="acknowledged" />
            <el-option label="已静默" value="silenced" />
          </el-select>
        </label>
        <label class="field">
          <span class="field-label">条数上限</span>
          <el-input
            type="number"
            :model-value="numberText(config.limit, 5)"
            data-testid="prop-alarm-limit"
            @change="setBannerLimit"
          />
        </label>
      </template>

      <template v-else-if="widget.type === 'asset-attributes'">
        <label class="field">
          <span class="field-label">资产</span>
          <el-select
            :model-value="numericDeviceId(config.asset_id) ?? ''"
            filterable
            clearable
            placeholder="选择资产"
            data-testid="prop-asset"
            @update:model-value="
              setConfig('asset_id', numericDeviceId($event) ?? '')
            "
          >
            <el-option
              v-for="asset in assets"
              :key="asset.id"
              :label="`${asset.name}（${asset.code}）`"
              :value="asset.id"
            />
          </el-select>
          <span v-if="assetsLoading" class="field-hint">正在加载资产…</span>
          <span v-else-if="assets.length === 0" class="field-hint">
            还没有资产，先到「资产」页创建。
          </span>
        </label>
      </template>

      <button
        type="button"
        class="danger-button"
        data-testid="widget-remove"
        @click="emit('remove', widget.id)"
      >
        删除组件
      </button>
    </template>
  </section>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import IndustrialIcon from "../../../components/icons/IndustrialIcon.vue";
import { devicesApi, type Device, type Point } from "../../../api/d2";
import { assetsApi, type Asset } from "../../../api/d3";
import { errorMessage, isAbortError } from "../../../api/errors";
import {
  WIDGET_ICONS,
  WIDGET_LABELS,
  type DashboardVariable,
  type DashboardWidget,
  type WidgetBreakpoints,
} from "../types";
import { clampRect } from "../grid";

const props = defineProps<{
  widget: DashboardWidget | null;
  variables: DashboardVariable[];
}>();

const emit = defineEmits<{
  (e: "update", widget: DashboardWidget): void;
  (e: "remove", id: string): void;
}>();

const devices = ref<Device[]>([]);
const devicesLoading = ref(false);
const devicesError = ref("");
const assets = ref<Asset[]>([]);
const assetsLoading = ref(false);
const pointOptions = ref<Point[]>([]);
const pointsLoading = ref(false);
const pointsError = ref("");
const paramsText = ref("{}");
const paramsError = ref("");
const paramsAdvanced = ref(false);
const paramRows = ref<Array<{ key: string; value: string }>>([
  { key: "", value: "" },
]);

let deviceController: AbortController | null = null;
let pointsController: AbortController | null = null;

type BreakpointKey = "sm" | "md";
type BreakpointField = "x" | "y" | "w" | "h";

const BREAKPOINTS: Array<{ key: BreakpointKey; label: string }> = [
  { key: "sm", label: "手机 (<720px)" },
  { key: "md", label: "平板 (720-1099px)" },
];
const BREAKPOINT_FIELDS: BreakpointField[] = ["x", "y", "w", "h"];

const config = computed<Record<string, unknown>>(
  () => props.widget?.config ?? {},
);

const deviceVariables = computed(() =>
  props.variables.filter((variable) => variable.type === "device"),
);
const pointVariables = computed(() =>
  props.variables.filter((variable) => variable.type === "point"),
);

function setConfig(key: string, value: unknown): void {
  if (!props.widget) return;
  emit("update", {
    ...props.widget,
    config: { ...props.widget.config, [key]: value },
  });
}

function hasBreakpoint(key: BreakpointKey): boolean {
  return Boolean(props.widget?.breakpoints?.[key]);
}

function updateBreakpoints(next: WidgetBreakpoints): void {
  if (!props.widget) return;
  const widget: DashboardWidget = { ...props.widget };
  if (next.sm || next.md) {
    widget.breakpoints = next;
  } else {
    delete widget.breakpoints;
  }
  emit("update", widget);
}

function toggleBreakpoint(key: BreakpointKey, enabled: boolean): void {
  const widget = props.widget;
  if (!widget) return;
  const next: WidgetBreakpoints = { ...(widget.breakpoints ?? {}) };
  if (enabled) {
    next[key] =
      next[key] ??
      clampRect({ x: widget.x, y: widget.y, w: widget.w, h: widget.h });
  } else {
    delete next[key];
  }
  updateBreakpoints(next);
}

function breakpointValue(
  key: BreakpointKey,
  field: BreakpointField,
): string {
  const rect = props.widget?.breakpoints?.[key];
  return rect ? String(rect[field]) : "";
}

function setBreakpointValue(
  key: BreakpointKey,
  field: BreakpointField,
  raw: unknown,
): void {
  const widget = props.widget;
  const rect = widget?.breakpoints?.[key];
  if (!widget || !rect) return;
  const number = Number(String(raw ?? "").trim());
  if (!Number.isFinite(number)) return;
  const next: WidgetBreakpoints = {
    ...(widget.breakpoints ?? {}),
    [key]: clampRect({ ...rect, [field]: number }),
  };
  updateBreakpoints(next);
}

function setConnectorVariant(value: unknown): void {
  const variant = String(value ?? "");
  setConfig(
    "variant",
    ["straight", "elbow", "tee", "arrow"].includes(variant)
      ? variant
      : "straight",
  );
}

function setTitle(value: string | number): void {
  if (!props.widget) return;
  emit("update", { ...props.widget, title: String(value ?? "") });
}

function stringValue(value: unknown): string {
  return value == null ? "" : String(value);
}

function stringRef(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function refValue(value: unknown): number | string {
  if (typeof value === "number" || typeof value === "string") return value;
  return "";
}

function selectString(value: unknown, fallback: string): string {
  return typeof value === "string" && value ? value : fallback;
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

function refArray(value: unknown): (number | string)[] {
  return Array.isArray(value)
    ? value.filter(
        (item): item is number | string =>
          typeof item === "number" || typeof item === "string",
      )
    : [];
}

function toPlaceholder(key: string): string {
  return "${" + key + "}";
}

function numberText(value: unknown, fallback = 0): string {
  if (value === "" || value == null) return "";
  const number = Number(value);
  return Number.isFinite(number) ? String(number) : String(fallback);
}

function setNumber(key: string, fallback: number, raw: unknown): void {
  const text = String(raw ?? "").trim();
  if (!text) {
    setConfig(key, fallback);
    return;
  }
  const number = Number(text);
  setConfig(key, Number.isFinite(number) ? number : fallback);
}

function setPrecision(raw: unknown): void {
  const text = String(raw ?? "").trim();
  if (!text) {
    setConfig("precision", 1);
    return;
  }
  const number = Number(text);
  setConfig(
    "precision",
    Number.isFinite(number) ? Math.min(6, Math.max(0, Math.round(number))) : 1,
  );
}

function setLimit(raw: unknown): void {
  const text = String(raw ?? "").trim();
  const number = Number(text);
  setConfig(
    "limit",
    Number.isFinite(number) && number > 0
      ? Math.min(200, Math.round(number))
      : 20,
  );
}

function alarmStatus(value: unknown): string {
  return value === "active" ||
    value === "acknowledged" ||
    value === "silenced"
    ? value
    : "";
}

function setAlarmStatus(value: unknown): void {
  setConfig("status", value === "" || value == null ? null : String(value));
}

function setOrientation(value: unknown): void {
  setConfig("orientation", value === "vertical" ? "vertical" : "horizontal");
}

function setThickness(raw: unknown): void {
  const text = String(raw ?? "").trim();
  const number = Number(text);
  setConfig(
    "thickness",
    Number.isFinite(number) && number > 0
      ? Math.min(32, Math.max(2, Math.round(number)))
      : 6,
  );
}

function setHoldMs(raw: unknown): void {
  const text = String(raw ?? "").trim();
  const number = Number(text);
  setConfig(
    "hold_ms",
    Number.isFinite(number) && number > 0
      ? Math.min(10000, Math.max(100, Math.round(number)))
      : 800,
  );
}

function setBannerLimit(raw: unknown): void {
  const text = String(raw ?? "").trim();
  const number = Number(text);
  setConfig(
    "limit",
    Number.isFinite(number) && number > 0
      ? Math.min(50, Math.max(1, Math.round(number)))
      : 5,
  );
}

function colorValue(value: unknown): string {
  return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value)
    ? value
    : "#64748b";
}

function onColorChange(value: string | null): void {
  if (value) setConfig("color", value);
}

function syncParamRows(value: unknown): void {
  const entries =
    value !== null && typeof value === "object" && !Array.isArray(value)
      ? Object.entries(value as Record<string, unknown>)
      : [];
  paramRows.value = entries.length
    ? entries.map(([key, item]) => ({
        key,
        value: typeof item === "string" ? item : JSON.stringify(item),
      }))
    : [{ key: "", value: "" }];
}

function addParamRow(): void {
  paramRows.value.push({ key: "", value: "" });
}

function removeParamRow(index: number): void {
  if (paramRows.value.length <= 1) return;
  paramRows.value.splice(index, 1);
  commitParamRows();
}

function parseParamValue(text: string): unknown {
  if (text === "true") return true;
  if (text === "false") return false;
  if (/^-?\d+(\.\d+)?$/.test(text)) return Number(text);
  return text;
}

function commitParamRows(): void {
  const result: Record<string, unknown> = {};
  for (const row of paramRows.value) {
    const key = row.key.trim();
    if (!key) {
      if (row.value.trim()) {
        paramsError.value = "参数名不能为空";
        return;
      }
      continue;
    }
    if (Object.prototype.hasOwnProperty.call(result, key)) {
      paramsError.value = `参数名重复：${key}`;
      return;
    }
    result[key] = parseParamValue(row.value.trim());
  }
  paramsError.value = "";
  setConfig("params", result);
}

function toggleParamsAdvanced(): void {
  if (paramsAdvanced.value) {
    paramsAdvanced.value = false;
    syncParamRows(props.widget?.config.params);
    return;
  }
  paramsText.value = formatParams(props.widget?.config.params);
  paramsError.value = "";
  paramsAdvanced.value = true;
}

function onParamsDraft(value: string): void {
  paramsText.value = String(value ?? "");
}

function formatParams(value: unknown): string {
  const params =
    value !== null && typeof value === "object" && !Array.isArray(value)
      ? value
      : {};
  return JSON.stringify(params, null, 2);
}

function commitParams(): void {
  const text = paramsText.value.trim();
  if (!text) {
    paramsError.value = "";
    setConfig("params", {});
    return;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch (reason) {
    paramsError.value = `JSON 语法错误：${
      reason instanceof Error ? reason.message : "无法解析"
    }`;
    return;
  }
  if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
    paramsError.value = "命令参数必须是 JSON 对象";
    return;
  }
  paramsError.value = "";
  setConfig("params", parsed);
}

function numericDeviceId(value: unknown): number | null {
  if (typeof value === "number" && Number.isInteger(value) && value > 0) {
    return value;
  }
  if (typeof value === "string" && /^\d+$/.test(value)) {
    return Number(value);
  }
  return null;
}

function deviceLabel(id: number): string {
  const device = devices.value.find((item) => item.id === id);
  return device ? `${device.code} · ${device.name}` : `设备 #${id}`;
}

function pointLabel(point: Point): string {
  const unit = point.unit ? ` (${point.unit})` : "";
  return `${deviceLabel(point.device_id)} · ${point.code} ${point.name}${unit}`;
}

function selectedPointDeviceIds(): number[] {
  const widget = props.widget;
  if (!widget) return [];
  // The command button targets a device but has no point binding.
  if (widget.type === "command-button") return [];
  if (widget.type === "table") {
    return refArray(widget.config.device_ids)
      .map(numericDeviceId)
      .filter((id): id is number => id !== null);
  }
  const id = numericDeviceId(widget.config.device_id);
  return id === null ? [] : [id];
}

async function loadAssets(): Promise<void> {
  assetsLoading.value = true;
  try {
    assets.value = await assetsApi.all();
  } catch {
    assets.value = [];
  } finally {
    assetsLoading.value = false;
  }
}

async function loadDevices(): Promise<void> {
  deviceController?.abort();
  const controller = new AbortController();
  deviceController = controller;
  devicesLoading.value = true;
  devicesError.value = "";
  try {
    devices.value = await devicesApi.list({}, controller.signal);
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    devicesError.value = `设备加载失败：${errorMessage(reason)}`;
  } finally {
    if (deviceController === controller) devicesLoading.value = false;
  }
}

async function loadPoints(ids: number[]): Promise<void> {
  pointsController?.abort();
  const controller = new AbortController();
  pointsController = controller;
  pointOptions.value = [];
  pointsError.value = "";
  if (ids.length === 0) {
    pointsLoading.value = false;
    return;
  }
  pointsLoading.value = true;
  try {
    const pages = await Promise.all(
      ids.map((id) => devicesApi.points(id, controller.signal)),
    );
    if (pointsController !== controller) return;
    const seen = new Set<string>();
    pointOptions.value = pages.flat().filter((point) => {
      if (seen.has(point.code)) return false;
      seen.add(point.code);
      return true;
    });
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    pointsError.value = `点位加载失败：${errorMessage(reason)}`;
  } finally {
    if (pointsController === controller) pointsLoading.value = false;
  }
}

watch(
  () => {
    const widget = props.widget;
    if (!widget) return "none";
    if (widget.type === "table") {
      return `table:${refArray(widget.config.device_ids).join(",")}`;
    }
    return `${widget.id}:${stringValue(widget.config.device_id)}`;
  },
  () => {
    void loadPoints(selectedPointDeviceIds());
  },
  { immediate: true },
);

// Keep the JSON draft in sync when the selected command button (or its stored
// params) changes, e.g. after an undo, without rewriting it on every keystroke.
watch(
  () => {
    const widget = props.widget;
    if (!widget || widget.type !== "command-button") return "";
    return `${widget.id}:${formatParams(widget.config.params)}`;
  },
  () => {
    paramsText.value = formatParams(props.widget?.config.params);
    paramsError.value = "";
    if (!paramsAdvanced.value) {
      syncParamRows(props.widget?.config.params);
    }
  },
  { immediate: true },
);

onMounted(() => {
  void loadDevices();
  void loadAssets();
});

onBeforeUnmount(() => {
  deviceController?.abort();
  pointsController?.abort();
});
</script>

<style scoped>
.properties {
  display: grid;
  gap: 11px;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
}

.panel-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.empty-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.type-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  padding: 6px 9px;
  border-radius: 8px;
  background: color-mix(in srgb, var(--bg) 58%, var(--card));
  color: var(--muted);
  font-size: 12px;
}

.type-code {
  margin-left: auto;
  font-size: 12px;
}

.field {
  display: grid;
  gap: 5px;
  min-width: 0;
}

.field-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 9px;
}

.breakpoint-field {
  padding: 9px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: color-mix(in srgb, var(--bg) 42%, var(--card));
}

.breakpoint-block {
  display: grid;
  gap: 6px;
}

.breakpoint-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.field-hint {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.4;
}

.field :deep(.el-color-picker__trigger) {
  width: 100%;
  height: 32px;
}

.switch-field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.inline-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.danger-button {
  justify-self: start;
  padding: 5px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 34%, var(--line));
  border-radius: 8px;
  background: var(--card);
  color: var(--red);
  font-size: 12px;
}

.danger-button:hover {
  background: color-mix(in srgb, var(--red) 6%, var(--card));
}

.param-rows {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.param-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 26px;
  gap: 6px;
  align-items: center;
}

.param-remove {
  width: 24px;
  height: 24px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--card);
  color: var(--muted);
  font: inherit;
}

.param-remove:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--red) 35%, var(--line));
  color: var(--red);
}

.param-remove:disabled {
  opacity: 0.4;
}

.param-add {
  align-self: flex-start;
  padding: 2px 8px;
  border: 1px dashed var(--line);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 12px;
}

.param-add:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.form-toggle {
  align-self: flex-start;
  margin-top: 4px;
}
</style>
