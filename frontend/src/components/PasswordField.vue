<script setup>
import { ref } from 'vue';
defineProps({ label: String, current: Boolean });
const value = defineModel({ type: String, required: true });
const visible = ref(false);
</script>

<template>
  <label>
    {{ label }}
    <span class="password-field">
      <input v-model="value" :type="visible ? 'text' : 'password'" required
             :autocomplete="current ? 'current-password' : 'new-password'"
             :minlength="current ? 1 : 8" maxlength="128"
             :placeholder="current ? '请输入密码' : '8 至 128 个字符'" />
      <button type="button" :aria-label="(visible ? '隐藏' : '显示') + label" @click="visible = !visible">
        {{ visible ? '隐藏' : '显示' }}
      </button>
    </span>
  </label>
</template>
