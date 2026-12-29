<script setup>
import { computed, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import { useAuthStore } from '../stores/auth.js';
import AccountFields from '../components/AccountFields.vue';
import AccountSecurity from '../components/AccountSecurity.vue';
import UsageCenter from '../components/UsageCenter.vue';
import { accountTime } from '../lib/format.js';
import { request } from '../lib/api.js';
import { jsonBody } from '../lib/http.js';

const route = useRoute();
const auth = useAuthStore();
const tabs = [
  { hash: '', label: '个人资料' },
  { hash: '#usage', label: '用量中心' },
  { hash: '#password', label: '账号安全' },
];
const selected = computed(() => tabs.find(tab => tab.hash === route.hash) ?? tabs[0]);
const profile = reactive({ username: auth.user.username, email: auth.user.email });
const saving = ref(false);
const saved = ref(false);
const error = ref('');

async function save() {
  if (saving.value) return;
  saving.value = true;
  saved.value = false;
  error.value = '';
  try {
    const result = await request('/auth/profile', jsonBody(profile, 'PUT'));
    auth.user = result;
    profile.username = result.username;
    profile.email = result.email;
    saved.value = true;
  } catch (e) {
    error.value = e.message;
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div v-if="auth.user" class="profile">
    <RouterLink class="back-link" to="/">← 返回新研究</RouterLink>
    <h1>个人中心</h1>
    <header class="identity">
      <span class="user-avatar" aria-hidden="true">{{ auth.user.username[0].toUpperCase() }}</span>
      <div class="identity-name">
        <strong>{{ auth.user.username }}</strong>
        <span>{{ auth.user.email }}</span>
      </div>
      <dl>
        <dt>注册时间</dt><dd>{{ accountTime(auth.user.created_at) }}</dd>
        <dt>最近登录</dt><dd>{{ accountTime(auth.user.last_login_at) }}</dd>
      </dl>
    </header>

    <nav class="profile-tabs" aria-label="个人中心">
      <RouterLink v-for="tab in tabs" :key="tab.label" :to="{ path: '/profile', hash: tab.hash }"
                  :class="{ selected: tab === selected }" :aria-current="tab === selected ? 'page' : 'false'">
        {{ tab.label }}
      </RouterLink>
    </nav>

    <UsageCenter v-if="selected.hash === '#usage'" />
    <AccountSecurity v-else-if="selected.hash === '#password'" />
    <form v-else class="card account-form" @submit.prevent="save" @input="saved = false; error = ''">
      <h2 class="card-title">编辑资料</h2>
      <fieldset :disabled="saving">
        <AccountFields v-model:username="profile.username" v-model:email="profile.email" />
      </fieldset>
      <p v-if="error" class="account-error" role="alert">{{ error }}</p>
      <div class="profile-actions">
        <button class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存资料' }}</button>
        <span v-if="saved" class="saved" role="status">个人资料已保存</span>
      </div>
    </form>
  </div>
</template>

<style scoped>
.identity { display: flex; align-items: center; gap: 16px; margin: 22px 0 26px; }
.user-avatar {
  width: 60px; height: 60px; font-size: 25px;
  background: linear-gradient(135deg, #4d6bfe, #7959e9); color: white;
}
.identity-name { min-width: 0; display: grid; gap: 5px; font-size: 14px; color: var(--text-dim); overflow-wrap: anywhere; }
.identity-name strong { font-size: 19px; color: var(--text); }
dl { display: grid; grid-template-columns: auto auto; gap: 7px 16px; margin: 0 0 0 auto; font-size: 13px; flex: none; }
dt { color: var(--text-dim); }
dd { margin: 0; font-variant-numeric: tabular-nums; }
.profile-tabs { display: flex; gap: 26px; border-bottom: 1px solid var(--border); margin-bottom: 22px; }
.profile-tabs a { text-decoration: none; color: var(--text-dim); padding: 10px 2px 12px; font-size: 14px; }
.profile-tabs .selected { color: var(--blue-dark); font-weight: 600; box-shadow: inset 0 -2px var(--blue); }
fieldset { border: 0; padding: 0; margin: 0; display: grid; min-width: 0; gap: 18px; }
.saved { font-size: 14px; color: var(--green); }
@media (max-width: 620px) {
  .identity { flex-wrap: wrap; }
  .identity-name { flex: 1; }
  dl { margin: 0; grid-template-columns: auto 1fr; width: 100%; }
  .profile-tabs { justify-content: space-between; gap: 4px; }
}
</style>
