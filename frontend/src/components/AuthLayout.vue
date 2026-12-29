<script setup>
import { ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../stores/auth.js';
import { destination } from '../router/index.js';

const props = defineProps({ register: Boolean, submit: { type: Function, required: true } });
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const busy = ref(false);
const error = ref('');

async function handleSubmit() {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try {
    await props.submit();
    await router.replace(destination(route.query.redirect));
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-shell">
      <div class="auth-intro">
        <div class="auth-brand">Deep<span class="grad">Research</span></div>
        <svg class="research-map" viewBox="0 0 380 222" fill="none" aria-hidden="true">
          <defs>
            <linearGradient id="core" x1="0" y1="0" x2="1" y2="1">
              <stop stop-color="#376dff"/><stop offset="1" stop-color="#8246e9"/>
            </linearGradient>
            <pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse">
              <circle cx="8" cy="8" r="1" fill="#96a7df" opacity=".42"/>
            </pattern>
          </defs>
          <rect width="380" height="222" fill="url(#dots)"/>
          <g stroke="#99afff" stroke-width="1.3">
            <ellipse cx="190" cy="111" rx="152" ry="56" transform="rotate(-22 190 111)"/>
            <ellipse cx="190" cy="111" rx="152" ry="56" transform="rotate(22 190 111)"/>
            <circle cx="190" cy="111" r="89" stroke-dasharray="4 6"/>
          </g>
          <g stroke="white" stroke-width="4">
            <circle cx="49" cy="54" r="8" fill="#8257ed"/>
            <circle cx="112" cy="153" r="7" fill="#4873f9"/>
            <circle cx="294" cy="35" r="7" fill="#517aff"/>
            <circle cx="328" cy="174" r="10" fill="#8964fa"/>
          </g>
          <circle cx="190" cy="111" r="58" fill="#d9e3ff" opacity=".72"/>
          <circle cx="190" cy="111" r="47" fill="url(#core)"/>
          <g stroke="white" stroke-width="3.6" stroke-linecap="round">
            <circle cx="185" cy="106" r="18"/>
            <path d="m198 119 14 14M177 110l6-7 5 4 6-8"/>
          </g>
        </svg>
        <h2>从一个问题，到一份研究报告</h2>
        <p>拆解问题、并行检索、交叉审核。<br>随时回到你的研究，查看每一条引用。</p>
      </div>
      <form class="account-form auth-form" @submit.prevent="handleSubmit">
        <h1>{{ register ? '创建账号' : '欢迎回来' }}</h1>
        <p class="account-sub">{{ register ? '保存研究进度，建立个人报告库。' : '登录后继续你的研究。' }}</p>
        <p v-if="auth.restoreError || error" class="account-error" role="alert">
          {{ error || auth.restoreError }}
        </p>
        <slot />
        <button class="btn-primary" :disabled="busy">
          {{ busy ? '正在提交…' : register ? '注册并登录' : '登录' }}
        </button>
        <p class="account-switch">
          {{ register ? '已有账号？' : '还没有账号？' }}
          <RouterLink :to="{ path: register ? '/login' : '/register', query: route.query }">
            {{ register ? '去登录' : '立即注册' }}
          </RouterLink>
        </p>
      </form>
    </section>
  </main>
</template>
