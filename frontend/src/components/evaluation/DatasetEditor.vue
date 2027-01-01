<script setup>
import { ref } from 'vue';
import { parseQuestions, download, emptyQuestion } from '../../lib/evaluation.js';
import { labels } from '../../lib/strategy.js';

const props = defineProps({ sets: Array, busy: Boolean });
const emit = defineEmits(['save', 'remove', 'run']);
const draft = ref(null), error = ref(''), batch = ref('');
const clone = data => JSON.parse(JSON.stringify(data));

function edit(set) {
  error.value = batch.value = '';
  draft.value = set ? clone(set) : { name: '', questions: [emptyQuestion()] };
}
function append(questions) {
  const list = draft.value.questions;
  if (list.length === 1 && !list[0].question.trim()) list.pop();
  list.push(...questions);
  batch.value = '';
}
async function upload(e) {
  const file = e.target.files[0];
  if (!file) return;
  error.value = '';
  try {
    append(parseQuestions(file.name, await file.text()));
  } catch (err) { error.value = err.message; }
  e.target.value = '';
}
function submit() {
  const { id, ...body } = draft.value;
  emit('save', id, body, () => { draft.value = null; });
}
function csv(set) {
  download(set.name, set.questions.map(q => ({ ...q, key_points: q.key_points.join('\n') })), true);
}
</script>
<template>
  <section v-if="!draft">
    <header class="dataset-header"><h2>我的评测集</h2><button class="primary" @click="edit()">＋ 新建评测集</button></header>
    <article v-for="s in sets" :key="s.id" class="between">
      <div><h3>{{ s.name }}</h3><small>版本 {{ s.version }} · {{ s.questions.length }} 道题</small></div>
      <div class="inline">
        <button @click="edit(s)">编辑</button>
        <button @click="download(s.name,s)">JSON</button><button @click="csv(s)">CSV</button>
        <button :disabled="busy" @click="emit('remove',s)">删除</button>
        <button class="primary" @click="emit('run',s.id)">开始配置</button>
      </div>
    </article>
    <p v-if="!sets.length">创建第一个评测集，或从 JSON、CSV 文件导入问题。</p>
  </section>
  <form v-else @submit.prevent="submit">
    <header><h2>{{ draft.id ? '编辑评测集 · v' + draft.version : '新建评测集' }}</h2>
      <button type="button" @click="draft=null">返回列表</button>
    </header>
    <article>
      <label>评测集名称<input required maxlength="100" v-model.trim="draft.name" placeholder="例如 · 技术选型与对比"></label>
      <details>
        <summary>批量添加或导入</summary>
        <textarea v-model="batch" placeholder="每行一个问题"></textarea>
        <div class="inline">
          <button type="button" :disabled="!batch.trim()" @click="append(batch.split('\n').map(q=>q.trim()).filter(Boolean).map(question=>({...emptyQuestion(), question})))">批量添加</button>
          <input type="file" accept=".json,.csv" aria-label="导入题集" @change="upload">
        </div>
        <small>支持 JSON 数组和带表头的 CSV。必填列 question，key_points 以竖线或换行分隔。可导出已有题集作模板。</small>
        <p v-if="error" role="alert">{{ error }}</p>
      </details>
    </article>
    <article v-for="(q,i) in draft.questions" :key="i">
      <header><h3>问题 {{ i+1 }}</h3><button type="button" @click="draft.questions.splice(i,1)">移除</button></header>
      <label>问题内容<input v-model="q.question" required maxlength="3000"></label>
      <div class="cols">
        <label>题型<input v-model="q.type" maxlength="50"></label>
        <label>难度<select v-model="q.difficulty"><option value="easy">简单</option><option value="medium">中等</option><option value="hard">困难</option></select></label>
        <label>预期行为<select v-model="q.expected">
          <option value="">不限定</option><option value="research">任意研究模式</option>
          <option v-for="k in ['simple','quick','standard','deep']" :key="k" :value="k">{{ labels[k] }}</option>
        </select></label>
      </div>
      <div class="cols">
        <label>参考要点<textarea :value="q.key_points.join('\n')" @input="q.key_points=$event.target.value.split('\n')" placeholder="每行一个要点"></textarea></label>
        <label>参考答案<textarea v-model="q.answer" maxlength="8000"></textarea></label>
      </div>
      <div class="inline"><label><input type="checkbox" v-model="q.web"> 必须联网搜索</label>
        <label><input type="checkbox" v-model="q.citation"> 必须有有效引用</label></div>
    </article>
    <div class="between">
      <button type="button" @click="append([emptyQuestion()])">＋ 添加问题</button>
      <span>{{ draft.questions.length }} / 100 题</span>
      <button class="primary" :disabled="busy || !draft.name || !draft.questions.length || draft.questions.length>100">保存题集</button>
    </div>
  </form>
</template>

<style scoped>
.dataset-header { margin-bottom: 16px; }
</style>
