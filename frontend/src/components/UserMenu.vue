<script setup>
import { ref } from 'vue';
import { useAuthStore } from '../stores/auth.js';

const auth = useAuthStore();
const open = ref(false);
const busy = ref(false);
const error = ref('');

async function logout() {
  busy.value = true;
  try {
    await auth.logout();
  } catch {
    error.value = '退出失败，请检查网络并重试';
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div v-if="auth.user" class="user-menu" @keydown.esc="open = false"
       @focusout="!$event.currentTarget.contains($event.relatedTarget) && (open = false)">
    <nav v-if="open" aria-label="账号操作">
      <RouterLink to="/profile" @click="open = false">个人中心</RouterLink>
      <RouterLink to="/profile#usage" @click="open = false">用量中心</RouterLink>
      <RouterLink to="/profile#password" @click="open = false">账号安全</RouterLink>
      <button :disabled="busy" @click="logout">退出登录</button>
      <span v-if="error" role="alert" class="account-error">{{ error }}</span>
    </nav>
    <button class="user-trigger" :aria-expanded="open" @click="open = !open">
      <span class="user-avatar">{{ auth.user.username[0].toUpperCase() }}</span>
      <span class="user-meta"><strong>{{ auth.user.username }}</strong><small>{{ auth.user.email }}</small></span>
      <span aria-hidden="true">•••</span>
    </button>
  </div>
</template>
