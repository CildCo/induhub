<template>
  <section
    v-if="visible"
    class="start-card"
    data-testid="getting-started"
    aria-labelledby="getting-started-title"
  >
    <header class="start-head">
      <div class="start-head-text">
        <h2 id="getting-started-title" class="start-title">开始使用</h2>
        <p class="start-sub">
          按顺序完成下面几步，平台就会开始采集数据。已完成
          {{ doneCount }} / {{ steps.length }}
        </p>
      </div>
      <button type="button" class="start-dismiss" @click="dismiss">
        暂时隐藏
      </button>
    </header>

    <ol class="start-steps">
      <li
        v-for="step in steps"
        :key="step.key"
        class="start-step"
        :class="{ 'is-done': step.done }"
      >
        <span class="step-mark" aria-hidden="true">
          {{ step.done ? "✓" : step.index }}
        </span>
        <span class="step-text">
          <strong>{{ step.title }}</strong>
          <span class="step-hint">{{ step.hint }}</span>
        </span>
        <RouterLink v-if="!step.done" class="step-link" :to="step.to">
          {{ step.action }}
        </RouterLink>
        <span v-else class="step-done-text">已完成</span>
      </li>
    </ol>

    <div v-if="canSeed" class="start-demo">
      <span>没有设备？可以先载入一套示例数据，看看配好之后长什么样。</span>
      <button type="button" class="start-demo-action" @click="seed">
        载入示例数据
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import { api } from "../../api/client";
import { demoApi } from "../../api/demo";
import { useAuthStore } from "../../stores/auth";

const HIDDEN_KEY = "induhub.gettingStarted.hidden";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const hidden = ref(sessionStorage.getItem(HIDDEN_KEY) === "1");
const counts = reactive({
  products: 0,
  devices: 0,
  collectors: 0,
  rules: 0,
  dashboards: 0,
});
const loaded = ref(false);

async function count(path: string): Promise<number> {
  try {
    const { data } = await api.get(path);
    if (Array.isArray(data)) return data.length;
    if (typeof data?.total === "number") return data.total;
    return data?.items?.length ?? 0;
  } catch {
    return 0;
  }
}

const steps = computed(() => {
  const all = [
    {
      key: "product",
      title: "创建产品",
      hint: "定义设备的物模型，也就是这台设备有哪些测点。",
      to: "/products",
      action: "去创建",
      done: counts.products > 0,
      show: auth.can("product.product.read"),
    },
    {
      key: "device",
      title: "注册设备",
      hint: "设备挂在产品下，代表现场的一台真实设备。",
      to: "/devices",
      action: "去注册",
      done: counts.devices > 0,
      show: auth.can("device.device.read"),
    },
    {
      key: "collector",
      title: "接入数据采集",
      hint: "填 PLC 地址、维护点位，部署后平台开始读数。",
      to: "/collectors",
      action: "去接入",
      done: counts.collectors > 0,
      show: auth.can("driver.driver.read"),
    },
    {
      key: "rule",
      title: "配置告警规则",
      hint: "给关心的测点设阈值，触发后进入告警列表。",
      to: "/rules",
      action: "去配置",
      done: counts.rules > 0,
      show: auth.can("rule.rule.read"),
    },
    {
      key: "dashboard",
      title: "做一个看板",
      hint: "把关心的测点放到一屏，值班时一眼能看到。",
      to: "/dashboards",
      action: "去创建",
      done: counts.dashboards > 0,
      show: auth.can("dashboard.dashboard.read"),
    },
  ];
  return all
    .filter((step) => step.show)
    .map((step, index) => ({ ...step, index: index + 1 }));
});

const doneCount = computed(
  () => steps.value.filter((step) => step.done).length,
);
const guideOpen = computed(() => route.query.guide === "1");
const visible = computed(
  () =>
    loaded.value &&
    steps.value.length > 0 &&
    (guideOpen.value ||
      (!hidden.value && doneCount.value < steps.value.length)),
);

function dismiss(): void {
  hidden.value = true;
  sessionStorage.setItem(HIDDEN_KEY, "1");
  if (guideOpen.value) {
    const query = { ...route.query };
    delete query.guide;
    void router.replace({ query });
  }
}

const canSeed = computed(
  () =>
    auth.can("device.device.write") &&
    counts.products === 0 &&
    counts.devices === 0,
);
const seeding = ref(false);

async function seed(): Promise<void> {
  if (seeding.value) return;
  seeding.value = true;
  try {
    await demoApi.seed();
    ElMessage.success("示例数据已载入");
    window.location.reload();
  } catch {
    ElMessage.error("载入示例数据失败，请稍后再试");
  } finally {
    seeding.value = false;
  }
}

onMounted(async () => {
  if (hidden.value && route.query.guide !== "1") return;
  const [products, devices, collectors, rules, dashboards] = await Promise.all([
    auth.can("product.product.read") ? count("/products") : 0,
    auth.can("device.device.read") ? count("/devices?limit=1") : 0,
    auth.can("driver.driver.read") ? count("/driver-instances") : 0,
    auth.can("rule.rule.read") ? count("/rules") : 0,
    auth.can("dashboard.dashboard.read") ? count("/dashboards") : 0,
  ]);
  counts.products = products as number;
  counts.devices = devices as number;
  counts.collectors = collectors as number;
  counts.rules = rules as number;
  counts.dashboards = dashboards as number;
  loaded.value = true;
});
</script>

<style scoped>
.start-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px 18px;
  border: 1px solid color-mix(in srgb, var(--blue) 28%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--blue) 4%, var(--card));
}

.start-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px;
}

.start-head-text {
  min-width: 0;
  flex: 1;
}

.start-title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-md);
  font-weight: 650;
}

.start-sub {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: var(--text-sm);
}

.start-dismiss {
  padding: 2px 8px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  font-size: var(--text-xs);
}

.start-dismiss:hover {
  background: var(--surface-muted);
  color: var(--ink);
}

.start-steps {
  display: grid;
  margin: 0;
  padding: 0;
  gap: 8px;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  list-style: none;
}

.start-step {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
}

.start-step.is-done {
  background: var(--surface-muted);
}

.step-mark {
  display: grid;
  width: 20px;
  height: 20px;
  flex: none;
  place-items: center;
  border-radius: 50%;
  background: color-mix(in srgb, var(--blue) 12%, var(--card));
  color: var(--blue);
  font-size: 11px;
  font-weight: 650;
}

.start-step.is-done .step-mark {
  background: color-mix(in srgb, var(--green) 14%, var(--card));
  color: var(--green);
}

.step-text {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 2px;
}

.step-text strong {
  color: var(--ink);
  font-size: var(--text-sm);
  font-weight: 600;
}

.start-step.is-done .step-text strong {
  color: var(--muted);
}

.step-hint {
  overflow: hidden;
  color: var(--muted);
  font-size: var(--text-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.step-link {
  flex: none;
  padding: 3px 10px;
  border: 1px solid color-mix(in srgb, var(--blue) 40%, var(--line));
  border-radius: var(--radius-sm);
  color: var(--blue);
  font-size: var(--text-xs);
  font-weight: 550;
}

.step-link:hover {
  background: color-mix(in srgb, var(--blue) 8%, transparent);
}

.step-done-text {
  flex: none;
  color: var(--muted);
  font-size: var(--text-xs);
}

.start-demo {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px dashed color-mix(in srgb, var(--blue) 22%, var(--line));
  color: var(--muted);
  font-size: var(--text-xs);
}

.start-demo-action {
  padding: 4px 10px;
  border: 1px solid color-mix(in srgb, var(--blue) 40%, var(--line));
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--blue);
  font-size: var(--text-xs);
  font-weight: 550;
}

.start-demo-action:hover {
  background: color-mix(in srgb, var(--blue) 8%, transparent);
}
</style>
