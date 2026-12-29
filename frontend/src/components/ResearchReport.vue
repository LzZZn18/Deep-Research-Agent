<script setup>
import { ref } from 'vue';
import { fmtElapsed } from '../lib/format.js';
import { exportWord, exportPdf } from '../lib/export.js';
import MarkdownView from './MarkdownView.vue';

defineProps({ report: String, sources: Array, streaming: Boolean, elapsed: Number });
const reportEl = ref(null);
</script>

<template>
  <section class="card report-card">
    <div class="report-header">
      <h2 class="card-title">
        <span class="icon">📄</span> {{ streaming ? '正在生成报告' : '最终报告' }}
        <span v-if="!streaming && elapsed" class="elapsed-final">· ⏱ {{ fmtElapsed(elapsed) }}</span>
      </h2>
      <div v-if="!streaming" class="export-actions">
        <button class="btn-export" @click="exportWord(report, 'deep-research-report.docx')">
          导出 Word
        </button>
        <button class="btn-export" @click="exportPdf(reportEl, 'deep-research-report.pdf')">
          导出 PDF
        </button>
      </div>
    </div>
    <div ref="reportEl">
      <MarkdownView :source="report" />
    </div>
  </section>

  <section v-if="sources?.length" class="card">
    <h2 class="card-title"><span class="icon">🔗</span> 引用来源</h2>
    <ol class="sources-list">
      <li v-for="s in sources" :key="s.citation_id">
        <a :href="s.url" target="_blank" rel="noopener">{{ s.title || s.url }}</a>
      </li>
    </ol>
  </section>
</template>
