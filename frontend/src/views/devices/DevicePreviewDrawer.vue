<template>
  <el-drawer
    :model-value="isOpen"
    title="设备预览"
    direction="rtl"
    size="420px"
    @update:model-value="onVisibility"
  >
    <div v-if="device" class="preview" data-testid="device-preview">
      <h3 class="preview-name">{{ device.name }}</h3>
      <p class="preview-code">{{ device.code }}</p>

      <dl class="preview-meta">
        <div class="meta-row">
          <dt>生命周期</dt>
          <dd>
            <StatusPill
              :label="lifecycleLabel(device.lifecycle_status)"
              :tone="lifecycleTone(device.lifecycle_status)"
            />
          </dd>
        </div>
        <div class="meta-row">
          <dt>连接状态</dt>
          <dd>
            <StatusPill
              :label="connectivityLabel(device.connectivity_status)"
              :tone="connectivityTone(device.connectivity_status)"
            />
          </dd>
        </div>
        <div class="meta-row">
          <dt>产品</dt>
          <dd>{{ productName }}</dd>
        </div>
        <div class="meta-row">
          <dt>站点</dt>
          <dd>{{ siteName }}</dd>
        </div>
      </dl>
    </div>

    <template #footer>
      <div class="drawer-actions">
        <el-button @click="close">关闭</el-button>
        <el-button type="primary" @click="openDetail">完整详情</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import StatusPill from "../../components/bento/StatusPill.vue";
import type { Device, Product, Site } from "../../api/d2";
import {
  connectivityLabel,
  connectivityTone,
  lifecycleLabel,
  lifecycleTone,
} from "./useDevices";

const props = defineProps<{
  device: Device | null;
  product?: Product | null;
  site?: Site | null;
}>();

const emit = defineEmits<{ (event: "close"): void }>();

const router = useRouter();

const isOpen = computed(() => props.device !== null);
const productName = computed(() => props.product?.name ?? "—");
const siteName = computed(() => props.site?.name ?? "—");

function onVisibility(value: boolean): void {
  if (!value) emit("close");
}

function close(): void {
  emit("close");
}

function openDetail(): void {
  if (!props.device) return;
  void router.push(`/devices/${props.device.id}`);
  close();
}
</script>

<style scoped>
.preview {
  display: grid;
  gap: 6px;
}

.preview-eyebrow {
  margin: 0;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.preview-name {
  margin: 0;
  color: var(--ink);
  font-size: 18px;
  font-weight: 650;
  line-height: 1.3;
}

.preview-code {
  margin: 0 0 8px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.preview-meta {
  display: grid;
  gap: 12px;
  margin: 8px 0 0;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}

.meta-row {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr);
  align-items: center;
  gap: 10px;
}

.meta-row dt {
  color: var(--muted);
  font-size: 12px;
}

.meta-row dd {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.drawer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
