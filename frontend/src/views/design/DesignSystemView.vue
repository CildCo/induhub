<template>
  <div class="design-page">
    <PageHeader
      title="组件与页面原型"
      description="所有页面只从这里取零件：按钮、字段、分区、工具栏、表格、抽屉与弹窗。"
    />

    <FormSection title="按钮" description="4 个角色、3 个尺寸；不再新增页面级按钮类。">
      <div class="row">
        <AppButton variant="primary">主要操作</AppButton>
        <AppButton>次要操作</AppButton>
        <AppButton variant="ghost">弱操作</AppButton>
        <AppButton variant="danger">危险操作</AppButton>
        <AppButton variant="primary" disabled>禁用</AppButton>
        <AppButton variant="primary" loading>加载中</AppButton>
      </div>
      <div class="row">
        <AppButton size="sm">小号 28</AppButton>
        <AppButton size="md">中号 32</AppButton>
        <AppButton size="lg">大号 36</AppButton>
      </div>
    </FormSection>

    <FormSection title="表单字段" description="标签在上、36px 控件、错误就地、帮助一行。">
      <div class="form-grid">
        <FormField label="名称" required hint="用于列表与选择器展示">
          <el-input model-value="1 号循环泵" />
        </FormField>
        <FormField label="协议">
          <el-select model-value="modbus" style="width: 100%">
            <el-option label="Modbus TCP" value="modbus" />
          </el-select>
        </FormField>
        <FormField label="地址" error="地址格式不正确">
          <el-input model-value="HR:" />
        </FormField>
        <FormField label="周期" hint="单位毫秒">
          <el-input model-value="1000" />
        </FormField>
      </div>
    </FormSection>

    <FormSection title="工具栏" description="左搜索与筛选，右计数与视图。">
      <div class="surface">
        <ListToolbar count="共 12 条">
          <SearchInput v-model="searchDemo" placeholder="搜索编码或名称" />
          <el-select model-value="" style="width: 140px">
            <el-option label="全部状态" value="" />
          </el-select>
          <template #actions>
            <AppButton size="sm">保存视图</AppButton>
          </template>
        </ListToolbar>
        <table class="data-table">
          <thead>
            <tr>
              <th>名称</th>
              <th>状态</th>
              <th>更新时间</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>1 号循环泵</td>
              <td><StatusText label="在线" tone="online" /></td>
              <td class="muted">11-30 10:20</td>
            </tr>
            <tr>
              <td>2 号循环泵</td>
              <td><StatusText label="离线" tone="offline" /></td>
              <td class="muted">11-30 09:58</td>
            </tr>
          </tbody>
        </table>
      </div>
    </FormSection>

    <FormSection title="抽屉与弹窗" description="记录编辑用抽屉，确认和 ≤7 字段用弹窗。">
      <div class="row">
        <AppButton @click="drawerOpen = true">打开抽屉（640）</AppButton>
        <AppButton @click="dialogOpen = true">打开弹窗（480）</AppButton>
      </div>
    </FormSection>

    <AppDrawer v-model="drawerOpen" title="编辑采集器" :dirty="true">
      <FormField label="名称" required>
        <el-input model-value="S7 演示数据源" />
      </FormField>
      <template #footer>
        <AppButton @click="drawerOpen = false">取消</AppButton>
        <AppButton variant="primary">保存</AppButton>
      </template>
    </AppDrawer>

    <AppDialog v-model="dialogOpen" title="停用设备">
      <p class="dialog-copy">停用后设备不再接收命令，历史数据保留。确定继续吗？</p>
      <template #footer>
        <AppButton @click="dialogOpen = false">取消</AppButton>
        <AppButton variant="danger">停用</AppButton>
      </template>
    </AppDialog>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import StatusText from "../../components/common/StatusText.vue";
import {
  AppButton,
  AppDialog,
  AppDrawer,
  FormField,
  FormSection,
  ListToolbar,
  SearchInput,
} from "../../components/ui";

const drawerOpen = ref(false);
const dialogOpen = ref(false);
const searchDemo = ref("");
</script>

<style scoped>
.design-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
  padding: var(--page-pad);
}

.surface {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius);
}

.row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  max-width: 720px;
}

.dialog-copy {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-base);
  line-height: 1.6;
}
</style>
