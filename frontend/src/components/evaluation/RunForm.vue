<script setup>
import { computed, reactive } from 'vue';
import { modes } from '../../lib/strategy.js';
const props = defineProps({ catalog: Object, selected: Number, busy: Boolean });
const emit = defineEmits(['start','datasets']);
const form = reactive({
  name: '', dataset_id: props.selected || props.catalog.datasets[0]?.id,
  judge: true, concurrency: 1, repeats: 1, mode: 'auto', options: {},
});
const set = computed(() => props.catalog.datasets.find(d=>d.id===form.dataset_id));
</script>
<template>
  <form v-if="set" @submit.prevent="emit('start',{...form,version:set.version})">
    <article>
      <h2>创建评测任务</h2>
      <div class="cols">
        <label>实验名称<input v-model.trim="form.name" maxlength="100" required placeholder="例如 · 标准模式基线"></label>
        <label>评测集<select v-model="form.dataset_id">
          <option v-for="s in catalog.datasets" :key="s.id" :value="s.id">{{ s.name }} · v{{ s.version }} · {{ s.questions.length }} 题</option>
        </select></label>
      </div>
      <h3>研究模式</h3>
      <div class="mode-grid">
        <button type="button" v-for="([title,note],k) in modes" :key="k" :aria-pressed="form.mode===k" @click="form.mode=k">
          <strong>{{ title }}</strong><small>{{ note }}</small>
        </button>
      </div>
      <div class="cols">
        <label>并行题数<input type="number" required min="1" max="4" v-model.number="form.concurrency"></label>
        <label>重复轮次<input type="number" required min="1" max="5" v-model.number="form.repeats"></label>
        <label>审核上限<select v-model="form.options.max_critic_rounds"><option :value="undefined">跟随模式</option>
          <option v-for="n in [0,1,2,3]" :key="n" :value="n">{{ n }} 轮</option></select></label>
      </div>
      <label><input type="checkbox" v-model="form.judge"> 开启模型评分与扣分说明</label>
      <p>研究模型 {{ catalog.model }} · 裁判模型 {{ form.judge ? catalog.judge_model : '关闭' }}</p>
      <small>自动记录模式命中、检索、引用、耗时与费用。{{ form.judge && catalog.model===catalog.judge_model ? '同模型评分可能有偏好，结果仅供参考。':'' }}</small>
      <details><summary>预览评测问题</summary><ol><li v-for="(q,i) in set.questions" :key="i">{{ q.question }}</li></ol></details>
    </article>
    <article class="between">
      <div><strong>共 {{ set.questions.length * form.repeats }} 次研究</strong>
        <small>将调用真实模型与搜索服务，可能产生费用。参考答案仅供评分。</small></div>
      <button class="primary" :disabled="busy || !form.name">开始评测</button>
    </article>
  </form>
  <article v-else><button @click="emit('datasets')">先创建评测集</button></article>
</template>
