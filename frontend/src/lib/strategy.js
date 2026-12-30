export const modes = {
  auto: ['自动模式', '根据问题选择直接回答或研究深度'],
  quick: ['快速研究', '聚焦关键事实，优先速度'],
  standard: ['标准研究', '多角度检索，平衡质量与耗时'],
  deep: ['深度研究', '交叉核对来源，适合复杂调研'],
};
export const labels = {
  ...Object.fromEntries(Object.entries(modes).map(([k, v]) => [k, v[0]])),
  simple: '直接回答', legacy: '历史模式',
};
export const formats = {
  language: ['报告语言', { auto: '跟随问题', zh: '中文', en: '英文' }],
  length: ['报告篇幅', { brief: '精简', standard: '标准', detailed: '详细' }],
  style: ['报告风格', { general: '通用', academic: '学术', business: '商业', technical: '技术' }],
};
export function defaults() {
  return { language: 'auto', length: 'standard', style: 'general' };
}
export function modeName(task) {
  if (task.research_mode === 'auto' && task.resolved_mode) return '自动 → ' + labels[task.resolved_mode];
  return labels[task.research_mode] || labels.legacy;
}
export function sameSettings(task, mode, options) {
  if (!task || task.research_mode !== mode) return false;
  const old = task.options || {};
  return [...Object.keys(defaults()), 'max_sub_questions', 'max_critic_rounds']
    .every(key => old[key] === options[key]);
}
