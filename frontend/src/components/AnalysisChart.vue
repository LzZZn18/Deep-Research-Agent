<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import { init, use } from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { SVGRenderer } from 'echarts/renderers';

use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, SVGRenderer]);
const props = defineProps({ option: Object });
const root = ref(null);
let chart, observer;
function render() {
  chart?.setOption(props.option, { notMerge: true });
}
onMounted(() => {
  chart = init(root.value, null, { renderer: 'svg' });
  render();
  observer = new ResizeObserver(() => chart.resize());
  observer.observe(root.value);
});
watch(() => props.option, render);
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template><div ref="root" class="plot" role="img"></div></template>
<style scoped>.plot { width: 100%; height: 256px; }</style>
