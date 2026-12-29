import { agentLabel } from './format.js';

export const money = n => '¥' + Number(n).toFixed(6).replace(/(\.\d{2,}?)0+$/, '$1');
export const percent = n => n == null ? '—' : (100 * n).toFixed(2) + '%';
export const tokens = n => Number(n).toLocaleString('zh-CN');
export function duration(ms) {
  if (ms == null) return '—';
  if (ms < 1000) return Math.round(ms) + ' 毫秒';
  const seconds = Math.round(ms / 1000);
  return seconds < 60 ? seconds + ' 秒' : Math.floor(seconds / 60) + ' 分 ' + seconds % 60 + ' 秒';
}

const base = {
  color: ['#4d6bfe', '#14ae98', '#f6ab50', '#9975ed', '#60bdfa'],
  legend: { bottom: 0, icon: 'circle', itemWidth: 9, textStyle: { color: '#53617a' } },
  textStyle: { fontFamily: 'system-ui, sans-serif', color: '#697791' },
};
const tip = { confine: true, renderMode: 'richText' };

export function trendOption(rows, mode) {
  const bars = mode === 'duration';
  const fields = bars ? [['平均耗时', 'avg_ms'], ['最长耗时', 'max_ms']]
    : mode === 'cost' ? [['预估费用', 'cost']] : [['输入', 'prompt_tokens'], ['输出', 'completion_tokens']];
  return {
    ...base,
    tooltip: { ...tip, trigger: 'axis', valueFormatter: bars ? duration : mode === 'cost' ? money : tokens },
    grid: { left: 8, right: 16, bottom: 42, top: 22, outerBoundsMode: 'same' },
    xAxis: {
      type: 'category', data: rows.map(r => r.day), axisTick: { show: false },
      axisLabel: { hideOverlap: true, formatter: d => d.slice(5) },
      axisLine: { lineStyle: { color: '#e4e9f3' } },
    },
    yAxis: {
      type: 'value', splitLine: { lineStyle: { color: '#edf1f7', type: 'dashed' } },
      axisLabel: { formatter: n => bars ? n / 1000 + 's' : mode === 'cost' ? '¥' + n : n >= 1000 ? n / 1000 + 'k' : n },
    },
    series: fields.map(([name, key]) => ({
      name, type: bars ? 'bar' : 'line', data: rows.map(r => r[key]),
      barMaxWidth: 32, symbolSize: 7, showSymbol: rows.length < 15,
      areaStyle: bars ? undefined : { opacity: 0.09 },
      itemStyle: bars ? { borderRadius: [5, 5, 0, 0] } : {},
    })),
  };
}

export function agentOption(agents, key) {
  return {
    ...base,
    tooltip: { ...tip, trigger: 'item', formatter: p => p.name + '  ' + p.percent + '%\n' +
      ({ tokens, cost: money, ms: duration })[key](p.value) },
    series: [{
      type: 'pie', radius: ['45%', '67%'], center: ['50%', '43%'],
      itemStyle: { borderColor: '#fff', borderWidth: 3, borderRadius: 6 },
      label: { position: 'inside', formatter: p => p.percent >= 8 ? Math.round(p.percent) + '%' : '', color: '#fff' },
      data: agents.filter(a => a[key] > 0).map(a => ({
        name: a.agent === 'researcher' ? '研究员' : agentLabel(a.agent), value: a[key],
      })),
    }],
  };
}
