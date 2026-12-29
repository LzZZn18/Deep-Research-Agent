<script setup>
import { reactive } from 'vue';
import AuthLayout from '../components/AuthLayout.vue';
import PasswordField from '../components/PasswordField.vue';
import { useAuthStore } from '../stores/auth.js';

const auth = useAuthStore();
const form = reactive({ identifier: '', password: '' });
</script>

<template>
  <AuthLayout :submit="() => auth.session('login', form)">
    <label>用户名或邮箱
      <input v-model.trim="form.identifier" required maxlength="255" autocomplete="username" placeholder="请输入用户名或邮箱" />
    </label>
    <PasswordField v-model="form.password" label="密码" current />
  </AuthLayout>
</template>
