<script setup>
import { ref } from 'vue';
import { defaults, formats, modes } from '../lib/strategy.js';

const mode = defineModel('mode');
const options = defineModel('options');
defineProps({ disabled: Boolean });
const menu = ref(false), advanced = ref(false);
const limits = { auto: ['自动', '自动'], quick: [2, 0], standard: [4, 1], deep: [8, 3] };
function choose(key) {
  if (key !== mode.value) {
    mode.value = key;
    const { max_sub_questions, max_critic_rounds, ...format } = options.value;
    options.value = format;
  }
  menu.value = false;
}
</script>

<template>
  <fieldset :disabled="disabled" class="strategy">
    <div class="picker" @keydown.esc="menu = false"
         @focusout="e => { if (!e.currentTarget.contains(e.relatedTarget)) menu = false }">
      <button type="button" class="choose" :aria-expanded="menu" @click="menu = !menu">
        <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
          <path d="M10 2l8 4-8 4-8-4zM2 10l8 4 8-4M2 14l8 4 8-4"/>
        </svg>{{ modes[mode][0] }} ▾
      </button>
      <div v-if="menu" class="mode-menu">
        <button v-for="([title, note], key) in modes" :key="key" type="button"
                :aria-pressed="mode === key" @mousedown.prevent @click="choose(key)">
          <b>{{ title }}</b><span v-if="mode === key">✓</span>
          <small>{{ note }}</small>
        </button>
      </div>
    </div>
    <button type="button" class="advanced-toggle" :aria-expanded="advanced" @click="advanced = !advanced">
      高级设置 {{ advanced ? '⌃' : '⌄' }}
    </button>
    <slot/>
    <div v-if="advanced" class="advanced">
      <label v-for="([title, values], key) in formats" :key="key">{{ title }}
        <select v-model="options[key]"><option v-for="(v,k) in values" :key="k" :value="k">{{ v }}</option></select>
      </label>
      <label>子问题上限
        <select v-model="options.max_sub_questions">
          <option :value="undefined">默认（{{ limits[mode][0] }}）</option>
          <option v-for="n in 8" :key="n" :value="n">{{ n }} 个</option>
        </select>
      </label>
      <label>审核轮数上限
        <select v-model="options.max_critic_rounds">
          <option :value="undefined">默认（{{ limits[mode][1] }}）</option>
          <option v-for="n in [0,1,2,3]" :key="n" :value="n">{{ n ? n + ' 轮' : '不审核' }}</option>
        </select>
      </label>
      <button type="button" class="reset" @click="options = defaults()">恢复默认设置</button>
      <small>切换模式会重置子问题和审核上限，保留报告格式。{{ mode === 'auto' ? '直接回答时不拆题、不审核。' : '' }}</small>
    </div>
  </fieldset>
</template>
<style scoped>
.strategy { min-width: 0; margin: 14px 0 0; padding: 0; border: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.picker { position: relative; }
button { font: inherit; font-size: 14px; cursor: pointer; background: transparent; color: #56627b; border: 0; padding: 9px 10px; border-radius: 9px; }
button:hover, .choose, button[aria-pressed=true] { background: var(--blue-soft); color: var(--blue-dark); }
.choose { display: flex; align-items: center; gap: 7px; font-weight: 600; }
.mode-menu { position: absolute; top: calc(100% + 6px); left: 0; z-index: 5; background: white; box-shadow: 0 10px 32px #1730691c; padding: 6px; width: min(272px, 75vw); border: 1px solid var(--border); border-radius: 14px; }
.mode-menu button { text-align: left; width: 100%; padding: 11px 12px; }
.mode-menu span { float: right; }
small { display: block; font-size: 12px; color: var(--text-dim); margin-top: 4px; line-height: 1.6; }
.advanced { width: 100%; border-top: 1px solid var(--border); padding-top: 16px; display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,136px),1fr)); gap: 12px; }
.advanced label { font-size: 13px; color: #53617a; }
.advanced select { display: block; width: 100%; padding: 8px; margin-top: 6px; border: 1px solid var(--border); border-radius: 8px; color: var(--text); background: white; }
.reset { color: var(--blue-dark); align-self: end; font-size: 13px; }
.advanced small { grid-column: 1 / -1; }
@media(max-width:520px) { .strategy { gap: 4px; } button { font-size: 13px; padding: 9px 6px; } }
</style>
