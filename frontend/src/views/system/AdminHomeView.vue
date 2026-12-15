<template>
  <div class="system-page">
    <PageHeader
      title="管理后台"
      description="系统设置与平台运营：身份与访问、通知、数据保留、审计、配额、模板与租户。"
    />

    <section
      v-for="group in visibleGroups"
      :key="group.key"
      class="settings-group"
      :aria-labelledby="`system-group-${group.key}`"
    >
      <h2 :id="`system-group-${group.key}`" class="group-title">{{ group.title }}</h2>
      <ListSurface>
        <RouterLink
          v-for="item in group.items"
          :key="item.key"
          class="settings-row"
          :to="item.to"
          :aria-label="item.title"
          :data-testid="`admin-home-${item.key}`"
        >
          <span class="row-icon" aria-hidden="true">
            <IndustrialIcon :name="item.icon" :size="16" />
          </span>
          <span class="row-text">
            <span class="row-title">{{ item.title }}</span>
            <span class="row-desc">{{ item.description }}</span>
          </span>
          <span class="row-meta">{{ item.meta }}</span>
          <IndustrialIcon name="chevron-right" :size="14" class="row-chevron" aria-hidden="true" />
        </RouterLink>
      </ListSurface>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import IndustrialIcon from "../../components/icons/IndustrialIcon.vue";
import type { IconName } from "../../components/icons/icons";
import { useAuthStore } from "../../stores/auth";

interface SettingsItem {
  key: string;
  title: string;
  description: string;
  to: string;
  icon: IconName;
  meta: string;
  show: boolean;
}

interface SettingsGroup {
  key: string;
  title: string;
  items: SettingsItem[];
}

const auth = useAuthStore();

const isPlatformAdmin = computed(() => auth.isPlatformAdmin);

const canUsers = computed(() => auth.can("iam.user.read"));
const canRoles = computed(() => auth.can("iam.role.read"));

const groups = computed<SettingsGroup[]>(() => [
  {
    key: "identity",
    title: "身份与访问",
    items: [
      {
        key: "users",
        title: "用户管理",
        description: "维护租户内的用户账号，并按角色和授权范围分配权限。",
        to: "/admin/users",
        icon: "system",
        meta: "租户成员",
        show: !isPlatformAdmin.value && canUsers.value,
      },
      {
        key: "roles",
        title: "角色管理",
        description: "查看角色及其权限字符串，创建自定义角色。",
        to: "/admin/roles",
        icon: "group",
        meta: "权限",
        show: !isPlatformAdmin.value && canRoles.value,
      },
      {
        key: "api-keys",
        title: "API Key",
        description: "为自动化客户端签发 API Key，并查看、吊销已有密钥。",
        to: "/admin/api-keys",
        icon: "tag",
        meta: "凭据",
        show: !isPlatformAdmin.value && auth.can("iam.api_key.read"),
      },
      {
        key: "sso",
        title: "单点登录",
        description: "配置租户的 OIDC 提供方，支持自动创建用户与默认角色映射。",
        to: "/admin/sso",
        icon: "gateway",
        meta: "OIDC",
        show: !isPlatformAdmin.value && auth.can("iam.user.write"),
      },
    ],
  },
  {
    key: "notifications",
    title: "通知与数据",
    items: [
      {
        key: "channels",
        title: "通知渠道",
        description: "配置 webhook 或邮件渠道，规则告警和报表按重试与退避策略投递。",
        to: "/admin/channels",
        icon: "bell",
        meta: "投递",
        show: !isPlatformAdmin.value && auth.can("notification.channel.read"),
      },
      {
        key: "retention",
        title: "数据保留",
        description: "配置遥测、报表运行记录与审计事件的保留天数，由 worker 定期清理。",
        to: "/admin/retention",
        icon: "system",
        meta: "清理",
        show: !isPlatformAdmin.value && auth.can("system.settings.read"),
      },
      {
        key: "audit",
        title: "审计日志",
        description: "查看租户内的审计事件并校验哈希链，平台管理员可查看全部租户。",
        to: "/admin/audit",
        icon: "audit",
        meta: "合规",
        show: !isPlatformAdmin.value && auth.can("audit.event.read"),
      },
    ],
  },
  {
    key: "runtime",
    title: "运行与模板",
    items: [
      {
        key: "health",
        title: "平台健康",
        description: "查看 worker 心跳、通知投递、实例状态与告警积压。",
        to: "/admin/health",
        icon: "system",
        meta: "运行",
        show: !isPlatformAdmin.value && auth.can("system.settings.read"),
      },
      {
        key: "quota",
        title: "配额与用量",
        description: "查看设备、用户、看板与每日采集用量，以及平台设置的配额上限。",
        to: "/admin/quota",
        icon: "system",
        meta: "限额",
        show: !isPlatformAdmin.value && auth.can("quota.quota.read"),
      },
      {
        key: "packages",
        title: "设备包",
        description: "把产品、点位、看板与规则打包安装到当前租户，已存在的编码自动跳过。",
        to: "/admin/packages",
        icon: "product",
        meta: "模板",
        show: !isPlatformAdmin.value && auth.can("device.device.read"),
      },
    ],
  },
  {
    key: "platform",
    title: "平台",
    items: [
      {
        key: "tenants",
        title: "租户管理",
        description: "创建和维护平台租户及其管理员账号，仅平台管理员可访问。",
        to: "/admin/tenants",
        icon: "system",
        meta: "平台",
        show: isPlatformAdmin.value,
      },
      {
        key: "platform-audit",
        title: "平台审计",
        description: "查看全部租户的审计事件并校验平台哈希链。",
        to: "/admin/audit?tab=platform",
        icon: "audit",
        meta: "合规",
        show: isPlatformAdmin.value,
      },
    ],
  },
]);


const visibleGroups = computed(() =>
  groups.value
    .map((group) => ({
      ...group,
      items: group.items.filter((item) => item.show),
    }))
    .filter((group) => group.items.length > 0),
);
</script>

<style scoped>
.system-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.settings-group {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.group-title {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.04em;
}

.settings-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 12px 16px;
  border-bottom: 1px solid var(--line-soft);
  color: var(--ink);
}

.settings-row:last-child {
  border-bottom: 0;
}

.settings-row:hover {
  background: var(--surface-hover);
}

.settings-row:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: -2px;
}

.row-icon {
  display: grid;
  width: 30px;
  height: 30px;
  flex: none;
  place-items: center;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
}

.row-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.row-title {
  font-size: var(--text-base);
  font-weight: 600;
  line-height: 1.35;
}

.row-desc {
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.45;
}

.row-meta {
  margin-left: auto;
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.row-chevron {
  flex: none;
  color: var(--faint);
}

@media (max-width: 760px) {
  .settings-row {
    align-items: flex-start;
  }

  .row-meta {
    display: none;
  }

  .row-chevron {
    margin-top: 6px;
  }
}
</style>
