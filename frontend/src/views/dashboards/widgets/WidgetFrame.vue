<template>
  <section
    class="widget-frame"
    :class="{ 'is-dense': dense }"
    :aria-label="title"
    data-testid="widget-frame"
  >
    <header class="frame-head">
      <IndustrialIcon
        v-if="icon"
        :name="icon"
        :size="dense ? 13 : 15"
        class="frame-icon"
      />
      <h3 class="frame-title" :title="title">{{ title }}</h3>
      <slot name="actions" />
    </header>

    <div class="frame-body">
      <div v-if="loading" class="state" role="status">
        <span class="spinner" aria-hidden="true" />
        <span>加载中…</span>
      </div>
      <p v-else-if="error" class="state state-error" role="alert">
        {{ error }}
      </p>
      <p v-else-if="empty" class="state state-empty">{{ emptyText }}</p>
      <slot v-else />
    </div>

    <footer v-if="footnote || $slots.footer" class="frame-foot">
      <span v-if="footnote" class="frame-note">{{ footnote }}</span>
      <slot name="footer" />
    </footer>
  </section>
</template>

<script setup lang="ts">
import IndustrialIcon from "../../../components/icons/IndustrialIcon.vue";
import type { IconName } from "../../../components/icons/icons";

withDefaults(
  defineProps<{
    title: string;
    icon?: IconName;
    loading?: boolean;
    error?: string;
    empty?: boolean;
    emptyText?: string;
    footnote?: string;
    dense?: boolean;
  }>(),
  {
    icon: undefined,
    loading: false,
    error: "",
    empty: false,
    emptyText: "暂无数据",
    footnote: "",
    dense: false,
  },
);
</script>

<style scoped>
.widget-frame {
  display: flex;
  min-width: 0;
  min-height: 0;
  height: 100%;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--card);
}

.frame-head {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
  padding: 8px 11px;
  border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--bg) 55%, var(--card));
}

.is-dense .frame-head {
  padding: 5px 8px;
}

.frame-icon {
  flex: none;
  color: var(--sky);
}

.frame-title {
  min-width: 0;
  flex: 1;
  margin: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.01em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.is-dense .frame-title {
  font-size: 12px;
}

.frame-body {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  padding: 10px 12px;
}

.is-dense .frame-body {
  padding: 6px 8px;
}

.state {
  display: flex;
  min-height: 0;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 7px;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
  text-align: center;
}

.state-error {
  color: var(--red);
}

.state-empty {
  color: var(--muted);
}

.spinner {
  width: 13px;
  height: 13px;
  border: 2px solid color-mix(in srgb, var(--muted) 28%, transparent);
  border-top-color: var(--blue);
  border-radius: 50%;
  animation: frame-spin 0.8s linear infinite;
}

@keyframes frame-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .spinner {
    animation-duration: 2s;
  }
}

.frame-foot {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 5px 11px;
  border-top: 1px solid var(--line);
  background: color-mix(in srgb, var(--bg) 38%, var(--card));
}

.is-dense .frame-foot {
  padding: 3px 8px;
}

.frame-note {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  letter-spacing: 0.02em;
}
</style>
