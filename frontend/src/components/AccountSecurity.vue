<script setup>
import { reactive, ref } from 'vue';
import { useAuthStore } from '../stores/auth.js';
import PasswordField from './PasswordField.vue';
import { request } from '../lib/api.js';
import { jsonBody } from '../lib/http.js';

const auth = useAuthStore();
const password = reactive({ current_password: '', new_password: '' });
const confirm = ref('');
const busy = ref('');
const error = ref('');
const logoutError = ref('');
const showConfirm = ref(false);

async function updatePassword() {
  if (busy.value) return;
  error.value = '';
  if (confirm.value !== password.new_password) {
    error.value = '两次输入的新密码不一致';
    return;
  }
  busy.value = 'password';
  try {
    await request('/auth/password', jsonBody(password, 'PUT'));
    auth.clear();
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = '';
  }
}

async function signOut(all) {
  if (busy.value) return;
  busy.value = 'logout';
  logoutError.value = '';
  try {
    if (all) {
      await request('/auth/logout-all', jsonBody({}));
      auth.clear();
    } else {
      await auth.logout();
    }
  } catch (e) {
    logoutError.value = e.message;
  } finally {
    busy.value = '';
  }
}
</script>

<template>
  <form id="password" class="card account-form" @submit.prevent="updatePassword">
    <h2 class="card-title">修改密码</h2>
    <p class="account-sub">修改后，所有设备都需要重新登录。</p>
    <PasswordField v-model="password.current_password" label="当前密码" current />
    <PasswordField v-model="password.new_password" label="新密码" />
    <PasswordField v-model="confirm" label="确认新密码" />
    <p v-if="error" class="account-error" role="alert">{{ error }}</p>
    <button class="btn-primary" :disabled="!!busy">{{ busy === 'password' ? '正在修改…' : '修改密码并退出' }}</button>
  </form>
  <section class="card sessions" @keydown.esc="showConfirm = false">
    <h2 class="card-title">登录设备</h2>
    <p class="account-sub">{{ showConfirm ? '确认退出所有设备？当前设备也需要重新登录。' : '退出登录不会中断正在执行的研究。' }}</p>
    <p v-if="logoutError" class="account-error" role="alert">{{ logoutError }}</p>
    <div v-if="showConfirm" class="profile-actions">
      <button class="btn-ghost" :disabled="!!busy" @click="showConfirm = false">取消</button>
      <button class="btn-ghost danger" :disabled="!!busy" @click="signOut(true)">确认退出所有设备</button>
    </div>
    <div v-else class="profile-actions">
      <button class="btn-ghost" :disabled="!!busy" @click="signOut(false)">退出当前设备</button>
      <button class="btn-ghost danger" :disabled="!!busy" @click="showConfirm = true">退出所有设备</button>
    </div>
  </section>
</template>

<style scoped>
.sessions { display: grid; gap: 15px; }
.danger { color: #c53232; border-color: #f5c2c2; }
.danger:hover { background: #fff4f4; }
</style>
