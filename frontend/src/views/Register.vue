<script setup>
import { reactive, ref } from 'vue';
import AuthLayout from '../components/AuthLayout.vue';
import AccountFields from '../components/AccountFields.vue';
import PasswordField from '../components/PasswordField.vue';
import { useAuthStore } from '../stores/auth.js';

const auth = useAuthStore();
const form = reactive({ username: '', email: '', password: '' });
const confirm = ref('');

function register() {
  if (form.password !== confirm.value) throw new Error('两次输入的密码不一致');
  return auth.session('register', form);
}
</script>

<template>
  <AuthLayout register :submit="register">
    <AccountFields v-model:username="form.username" v-model:email="form.email" />
    <PasswordField v-model="form.password" label="密码" />
    <PasswordField v-model="confirm" label="确认密码" />
  </AuthLayout>
</template>
