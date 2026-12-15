<template>
  <div class="sso-callback-page">
    <div class="sso-card">
      <template v-if="error">
        <h1>单点登录失败</h1>
        <p class="sso-error" role="alert" data-testid="sso-callback-error">
          {{ error }}
        </p>
        <RouterLink class="sso-link" to="/login" data-testid="sso-back-login">
          返回登录
        </RouterLink>
      </template>
      <template v-else>
        <span class="spinner" aria-hidden="true"></span>
        <p role="status" data-testid="sso-callback-pending">
          正在完成单点登录…
        </p>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";

/*
 * The backend returns the SPA to `/sso/callback#token=...&next=...`. The
 * fragment is read and scrubbed before any await so the access token never
 * lingers in the address bar, history or Referer headers.
 */
const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
const token = params.get("token") ?? "";
const next = params.get("next") ?? "";

window.history.replaceState(
  null,
  "",
  window.location.pathname + window.location.search,
);

const error = ref("");
const auth = useAuthStore();
const router = useRouter();

/** Only same-origin absolute paths may be used as the post-login target. */
function safeNext(value: string): string {
  if (
    !value.startsWith("/") ||
    value.startsWith("//") ||
    value.includes("\\") ||
    value === "/login"
  ) {
    return "/overview";
  }
  return value;
}

onMounted(async () => {
  if (!token) {
    error.value = "未收到单点登录凭证，请返回登录页重试。";
    return;
  }

  localStorage.setItem("induhub_token", token);
  auth.token = token;

  try {
    await auth.me();
  } catch {
    localStorage.removeItem("induhub_token");
    auth.token = "";
    auth.user = null;
    error.value = "单点登录凭证无效或已过期，请返回登录页重试。";
    return;
  }

  await router.replace(safeNext(next));
});
</script>

<style scoped>
.sso-callback-page {
  display: grid;
  min-height: 100vh;
  place-items: center;
  padding: 24px;
  background:
    radial-gradient(120% 120% at 0% 0%, color-mix(in srgb, var(--blue) 8%, transparent) 0%, transparent 55%),
    var(--bg);
}

.sso-card {
  display: grid;
  width: 100%;
  max-width: 420px;
  justify-items: center;
  gap: 14px;
  padding: 36px 32px;
  border: 1px solid var(--line);
  border-radius: 18px;
  background: var(--card);
  box-shadow: var(--shadow-2);
  text-align: center;
}

.sso-card h1 {
  margin: 0;
  font-size: 20px;
  letter-spacing: -0.02em;
}

.sso-card p {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.6;
}

.sso-error {
  color: var(--red);
}

.sso-link {
  display: inline-flex;
  padding: 7px 16px;
  border: 1px solid var(--blue);
  border-radius: 9px;
  background: var(--blue);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  text-decoration: none;
}

.spinner {
  width: 22px;
  height: 22px;
  border: 2px solid color-mix(in srgb, var(--blue) 24%, #ffffff);
  border-top-color: var(--blue);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .spinner {
    animation: none;
  }
}
</style>
