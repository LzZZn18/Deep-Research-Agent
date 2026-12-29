<script setup>
import { reactive, ref } from 'vue';
import { useAuthStore } from '../stores/auth.js';
import AccountFields from '../components/AccountFields.vue';
import PasswordField from '../components/PasswordField.vue';
import { request } from '../lib/api.js';
import { jsonBody } from '../lib/http.js';

const auth = useAuthStore();
const profile = reactive({ username: auth.user.username, email: auth.user.email });
const password = reactive({ current_password: '', new_password: '' });
const confirm = ref('');
const busy = ref(false);
const message = ref('');
const error = ref('');

async function save(kind) {
  if (busy.value) return;
  busy.value = true;
  error.value = message.value = '';
  try {
    if (kind === 'profile') {
      auth.user = await request('/auth/profile', jsonBody(profile, 'PUT'));
      profile.email = auth.user.email;
      message.value = '个人资料已保存';
    } else {
      if (confirm.value !== password.new_password) throw new Error('两次输入的新密码不一致');
      await request('/auth/password', jsonBody(password, 'PUT'));
      auth.clear();
    }
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="profile">
    <RouterLink class="back-link" to="/">← 返回新研究</RouterLink>
    <h1>个人中心</h1>
    <p class="account-sub">注册于 {{ new Date(auth.user.created_at).toLocaleDateString('zh-CN') }}</p>
    <p v-if="message" class="notice" role="status">{{ message }}</p>
    <p v-if="error" class="account-error" role="alert">{{ error }}</p>
    <form class="card account-form" @submit.prevent="save('profile')">
      <h2 class="card-title">个人资料</h2>
      <AccountFields v-model:username="profile.username" v-model:email="profile.email" />
      <button class="btn-primary" :disabled="busy">保存资料</button>
    </form>
    <form id="password" class="card account-form" @submit.prevent="save('password')">
      <h2 class="card-title">修改密码</h2>
      <p class="account-sub">修改后，所有设备都需要重新登录。</p>
      <PasswordField v-model="password.current_password" label="当前密码" current />
      <PasswordField v-model="password.new_password" label="新密码" />
      <PasswordField v-model="confirm" label="确认新密码" />
      <button class="btn-primary" :disabled="busy">修改密码并退出</button>
    </form>
  </div>
</template>
