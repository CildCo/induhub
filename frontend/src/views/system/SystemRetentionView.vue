<template>
  <div data-testid="system-retention">
    <PageHeader
      title="数据保留"
      description="按租户清理过期的遥测原始值、报表运行记录和审计事件；清理任务每小时执行一次。"
    />
    <p v-if="message" class="banner is-success" role="status">{{ message }}</p>
    <p v-if="error" class="banner" role="alert">{{ error }}</p>

    <section class="flat-surface">
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="原始遥测保留天数">
          <el-input-number v-model="form.raw_days" :min="1" :max="3650" />
        </el-form-item>
        <el-form-item label="分钟聚合保留天数">
          <el-input-number v-model="form.aggregate_days" :min="1" :max="3650" />
        </el-form-item>
        <el-form-item label="报表运行记录保留天数">
          <el-input-number v-model="form.report_days" :min="1" :max="3650" />
        </el-form-item>
        <el-form-item label="审计事件保留天数">
          <el-input-number v-model="form.audit_days" :min="1" :max="3650" />
        </el-form-item>
        <el-form-item label="启用自动清理">
          <el-switch v-model="form.enabled" />
        </el-form-item>
        <p class="hint">
          分钟聚合清理在 TimescaleDB 上执行；原始读数、报表运行记录和审计事件按各自天数清理。
          删除不可恢复，请按现场合规要求设置。
        </p>
        <AppButton
          v-if="canWrite"
          variant="primary"
          :loading="saving"
          @click="save"
        >
          保存
        </AppButton>
      </el-form>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import { AppButton } from "../../components/ui";
import { useAuthStore } from "../../stores/auth";
import { errorMessage } from "../../api/errors";
import { systemApi } from "../../api/system";

const auth = useAuthStore();
const canWrite = auth.can("system.settings.write");
const saving = ref(false);
const error = ref("");
const message = ref("");
const form = reactive({
  raw_days: 30,
  aggregate_days: 400,
  report_days: 90,
  audit_days: 365,
  enabled: true,
});

async function load() {
  try {
    const data = await systemApi.retention();
    Object.assign(form, data);
  } catch (err) {
    error.value = errorMessage(err);
  }
}

async function save() {
  saving.value = true;
  error.value = "";
  message.value = "";
  try {
    await systemApi.updateRetention({ ...form });
    message.value = "保留策略已保存";
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.flat-surface {
  max-width: 560px;
  padding: 18px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--card);
}
.hint {
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
  margin: 0 0 16px;
}
.banner {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--surface-muted);
  color: var(--color-danger);
  font-size: var(--text-sm);
}
.banner.is-success {
  color: var(--color-success);
}
</style>
