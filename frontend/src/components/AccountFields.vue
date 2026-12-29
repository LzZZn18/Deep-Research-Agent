<script setup>
const username = defineModel('username', { type: String, required: true });
const email = defineModel('email', { type: String, required: true });
</script>

<template>
  <label>用户名
    <input v-model.trim="username" required minlength="2" maxlength="50" autocomplete="username"
           placeholder="2 至 50 个字母、汉字、数字、_ 或 -" />
  </label>
  <label>邮箱
    <input v-model.trim="email" required type="email" maxlength="255" autocomplete="email" placeholder="name@example.com" />
  </label>
</template>
