<template>
  <AppShell admin>
    <router-view />
  </AppShell>
</template>

<script setup lang="ts">
import { onMounted } from "vue";
import AppShell from "../components/shell/AppShell.vue";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();

onMounted(() => {
  auth.restore();
});
</script>
