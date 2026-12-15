<template>
  <div class="forbidden-page" data-testid="forbidden-page">
    <PageHeader
      title="无权限访问"
      description="当前账号没有访问该页面的权限。如需访问，请联系管理员调整角色或授权范围。"
    />

    <section class="forbidden-surface" role="alert">
      <p class="message">
        请求的页面不在当前账号的权限范围内。页面按钮不是安全边界，服务端会继续拒绝越权请求。
      </p>
      <RouterLink class="back-link" :to="auth.landingPath">返回首页</RouterLink>
    </section>
  </div>
</template>

<script setup lang="ts">
import PageHeader from "../components/common/PageHeader.vue";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
</script>

<style scoped>
.forbidden-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.forbidden-surface {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-4);
  padding: 48px 24px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  text-align: center;
}

.message {
  max-width: 52ch;
  margin: 0;
  color: var(--muted);
  font-size: var(--text-base);
  line-height: 1.7;
}

.back-link {
  display: inline-flex;
  align-items: center;
  padding: 8px 16px;
  border: 1px solid var(--blue);
  border-radius: var(--radius-sm);
  background: var(--blue);
  color: #fff;
  font-size: var(--text-base);
  font-weight: 600;
  text-decoration: none;
}

.back-link:hover {
  background: color-mix(in srgb, var(--blue) 88%, #000);
}
</style>
