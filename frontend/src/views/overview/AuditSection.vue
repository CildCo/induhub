<template>
  <BentoCard
    data-testid="card-events"
    title="最近事件"
    icon="audit"
    :span="6"
    :loading="loading"
    :error="error"
    :empty="!loading && !error && rows.length === 0"
    empty-text="暂无审计事件"
    @retry="$emit('retry')"
  >
    <template #actions>
      <span v-if="ready" class="count-chip" data-testid="events-count-chip">
        最近 {{ formatCount(rows.length) }}
      </span>
    </template>
    <ul class="event-list" data-testid="event-list">
      <li v-for="row in rows" :key="row.event.id" class="event-row">
        <div class="event-main">
          <span class="event-action" :title="row.event.action">
            {{ row.event.action }}
          </span>
          <span class="event-object mono">{{ row.objectLabel }}</span>
        </div>
        <div class="event-side">
          <StatusPill :label="row.result.label" :tone="row.result.tone" />
          <time
            class="event-time mono"
            :datetime="row.event.time"
            :title="row.absolute"
          >
            {{ row.relative }}
          </time>
        </div>
      </li>
    </ul>
  </BentoCard>
</template>

<script setup lang="ts">
import BentoCard from "../../components/bento/BentoCard.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import { formatCount, type AuditTableRow } from "./useOverviewData";

defineProps<{
  rows: AuditTableRow[];
  loading: boolean;
  error: string;
  ready: boolean;
}>();

defineEmits<{ (event: "retry"): void }>();
</script>

<style scoped>
.count-chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.event-list {
  display: grid;
  margin: 0;
  padding: 0;
  list-style: none;
}

.event-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 0;
  border-top: 1px solid var(--line);
  font-size: 12px;
}

.event-row:first-child {
  padding-top: 0;
  border-top: 0;
}

.event-main {
  display: grid;
  min-width: 0;
  gap: 2px;
}

.event-action {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.event-object {
  color: var(--muted);
  font-size: 12px;
}

.event-side {
  display: grid;
  flex: none;
  justify-items: end;
  gap: 3px;
}

.event-time {
  color: var(--muted);
  font-size: 12px;
}
</style>
