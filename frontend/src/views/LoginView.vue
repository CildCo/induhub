<template>
  <div class="login-page">
    <div class="login-shell">
      <aside class="login-brand">
        <div class="brand-row">
          <span class="brand-tile" aria-hidden="true">
            <IndustrialIcon name="gateway" :size="18" />
          </span>
          <span class="brand-name">InduHub</span>
        </div>
        <p class="brand-copy">工业物联网平台</p>
        <p class="brand-foot">InduHub 控制台</p>
      </aside>

      <main class="login-panel">
        <form class="login-card" novalidate @submit.prevent="submit">
          <div class="login-heading">
            <h1>登录</h1>
            <p class="muted">使用管理员账号进入控制台</p>
          </div>

          <label class="field">
            <span>用户名</span>
            <el-input
              v-model="username"
              size="large"
              placeholder="用户名"
              autocomplete="username"
            />
          </label>

          <label class="field">
            <span>密码</span>
            <el-input
              v-model="password"
              size="large"
              type="password"
              show-password
              placeholder="密码"
              autocomplete="current-password"
            />
          </label>

          <p v-if="error" class="login-error" role="alert">{{ error }}</p>

          <AppButton
            type="submit"
            variant="primary"
            size="lg"
            block
            :loading="loading"
          >
            登录
          </AppButton>

          <template v-if="ssoProviders.length">
            <div class="sso-divider">
              <span>或使用单点登录</span>
            </div>
            <div class="sso-providers">
              <button
                v-for="provider in ssoProviders"
                :key="provider.id"
                type="button"
                class="sso-provider"
                :data-testid="`sso-provider-${provider.code}`"
                :disabled="ssoLoading !== null || loading"
                @click="startSso(provider)"
              >
                <span
                  v-if="ssoLoading === provider.id"
                  class="spinner spinner-blue"
                  aria-hidden="true"
                ></span>
                <span>{{ provider.name }}</span>
              </button>
            </div>
            <p
              v-if="ssoError"
              class="login-error"
              role="alert"
              data-testid="sso-login-error"
            >
              {{ ssoError }}
            </p>
          </template>
        </form>
      </main>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import IndustrialIcon from "../components/icons/IndustrialIcon.vue";
import { AppButton } from "../components/ui";
import { errorMessage } from "../api/errors";
import { ssoApi, type SsoProviderSummary } from "../api/sso";
import { useAuthStore } from "../stores/auth";

const username = ref("");
const password = ref("");
const error = ref("");
const loading = ref(false);
const ssoProviders = ref<SsoProviderSummary[]>([]);
const ssoLoading = ref<number | null>(null);
const ssoError = ref("");
const auth = useAuthStore();
const router = useRouter();

// The provider directory is optional: a failure leaves the password form the
// only visible option instead of turning the login screen into an error page.
onMounted(async () => {
  try {
    ssoProviders.value = await ssoApi.publicProviders();
  } catch {
    ssoProviders.value = [];
  }
});

async function startSso(provider: SsoProviderSummary) {
  ssoError.value = "";
  ssoLoading.value = provider.id;
  try {
    const url = await ssoApi.loginUrl(provider.id, "/overview");
    window.location.assign(url);
  } catch (reason: unknown) {
    ssoError.value = `单点登录暂不可用：${errorMessage(reason)}`;
    ssoLoading.value = null;
  }
}

async function submit() {
  error.value = "";
  loading.value = true;
  try {
    await auth.login(username.value, password.value);
    await router.push(auth.landingPath);
  } catch (reason: unknown) {
    error.value = loginErrorMessage(reason);
  } finally {
    loading.value = false;
  }
}

function loginErrorMessage(reason: unknown): string {
  if (typeof reason === "object" && reason !== null) {
    const data = (reason as { response?: { data?: { message?: unknown } } })
      .response?.data;
    const message = data?.message;
    if (typeof message === "string" && message) return message;
  }
  return "登录失败，请检查用户名和密码";
}
</script>

<style scoped>
.login-page {
  display: grid;
  min-height: 100vh;
  place-items: center;
  padding: 24px;
  background: var(--bg);
}

.login-shell {
  display: flex;
  width: 100%;
  max-width: 420px;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--card);
}

.login-brand {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 18px 24px;
  background: var(--blue);
  color: #fff;
}

.brand-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.brand-tile {
  display: grid;
  width: 28px;
  height: 28px;
  place-items: center;
  border-radius: var(--radius-sm);
  background: rgba(255, 255, 255, 0.16);
  color: #fff;
}

.brand-name {
  font-size: var(--text-lg);
  font-weight: 700;
  letter-spacing: -0.02em;
}

.brand-copy {
  margin: 2px 0 0;
  color: rgba(255, 255, 255, 0.82);
  font-size: var(--text-sm);
}

.brand-foot {
  margin: 0;
  color: rgba(255, 255, 255, 0.88);
  font-size: var(--text-xs);
  letter-spacing: 0.04em;
}

.login-panel {
  padding: 24px;
}

.login-card {
  display: grid;
  gap: 16px;
}

.login-heading {
  margin-bottom: 2px;
}

.login-heading h1 {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-xl);
  font-weight: 650;
  letter-spacing: -0.02em;
}

.login-heading p {
  margin: 4px 0 0;
  font-size: var(--text-sm);
}

.field {
  display: grid;
  gap: 6px;
}

.field span {
  color: var(--muted);
  font-size: var(--text-sm);
}

.login-error {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 8%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.sso-divider {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--muted);
  font-size: var(--text-xs);
}

.sso-divider::before,
.sso-divider::after {
  height: 1px;
  flex: 1;
  background: var(--line);
  content: "";
}

.sso-providers {
  display: grid;
  gap: 8px;
}

.sso-provider {
  display: flex;
  height: 38px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 0 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 550;
  transition: border-color 0.15s ease, color 0.15s ease;
}

.sso-provider:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
  color: var(--blue);
}

.sso-provider:disabled {
  opacity: 0.7;
}

.spinner.spinner-blue {
  border-color: color-mix(in srgb, var(--blue) 24%, var(--card));
  border-top-color: var(--blue);
}

.spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.4);
  border-top-color: #fff;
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

@media (max-width: 480px) {
  .login-page {
    padding: 16px;
  }

  .login-brand,
  .login-panel {
    padding: 18px;
  }
}
</style>
