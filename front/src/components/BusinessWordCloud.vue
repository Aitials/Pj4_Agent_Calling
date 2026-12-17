<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  items: { type: Array, default: () => [] }
})

const PALETTE = [
  '#1378f0', '#36cfc9', '#f6bd16', '#7262fd', '#9661bc',
  '#f6903d', '#5ad8a6', '#f08bb4', '#4ea8de', '#b37feb'
]

const boxRef = ref(null)
const size = ref({ width: 520, height: 380 })
let observer = null
let resizeFrame = 0

const words = computed(() => {
  const list = (props.items || [])
    .filter((item) => item && item.name)
    .map((item) => ({ name: String(item.name), value: Number(item.value) || 0 }))
    .sort((a, b) => b.value - a.value)
  if (!list.length) return []

  const width = Math.max(220, size.value.width)
  const height = Math.max(220, size.value.height)
  const maxVal = Math.max(...list.map((item) => item.value), 0)
  const minVal = Math.min(...list.map((item) => item.value), maxVal)
  const span = maxVal - minVal
  const boxes = []
  const placed = []

  list.forEach((item, index) => {
    const ratio = span > 0 ? (item.value - minVal) / span : 0.6
    const fontSize = Math.round(12 + ratio * 18)
    const w = Math.max(24, item.name.length * fontSize * 1.02)
    const h = fontSize * 1.35
    let angle = -Math.PI / 2 + index * 0.7
    let radius = 0
    for (let step = 0; step < 1600; step += 1) {
      const cx = width / 2 + radius * Math.cos(angle) * 1.35
      const cy = height / 2 + radius * Math.sin(angle)
      const insideX = cx - w / 2 >= 0 && cx + w / 2 <= width
      const insideY = cy - h / 2 >= 0 && cy + h / 2 <= height
      if (insideX && insideY) {
        const collide = boxes.some(
          (box) =>
            !(
              cx + w / 2 < box.x - box.w / 2 - 4 ||
              cx - w / 2 > box.x + box.w / 2 + 4 ||
              cy + h / 2 < box.y - box.h / 2 - 2 ||
              cy - h / 2 > box.y + box.h / 2 + 2
            )
        )
        if (!collide) {
          boxes.push({ x: cx, y: cy, w, h })
          placed.push({
            name: item.name,
            value: item.value,
            x: Math.round(cx),
            y: Math.round(cy),
            fontSize,
            color: PALETTE[index % PALETTE.length]
          })
          break
        }
      }
      angle += 0.3
      radius += 0.95
    }
  })
  return placed
})

function measure() {
  const el = boxRef.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  if (rect.width > 0 && rect.height > 0) {
    size.value = { width: rect.width, height: rect.height }
  }
}

function scheduleMeasure() {
  if (resizeFrame) cancelAnimationFrame(resizeFrame)
  resizeFrame = requestAnimationFrame(() => {
    resizeFrame = 0
    measure()
  })
}

onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined' && boxRef.value) {
    observer = new ResizeObserver(scheduleMeasure)
    observer.observe(boxRef.value)
  }
})

watch(
  () => props.items,
  () => measure(),
  { deep: true }
)

onBeforeUnmount(() => {
  if (resizeFrame) cancelAnimationFrame(resizeFrame)
  if (observer) {
    observer.disconnect()
    observer = null
  }
})
</script>

<template>
  <div ref="boxRef" class="biz-wordcloud">
    <span
      v-for="(item, index) in words"
      :key="`${item.name}-${index}`"
      class="cloud-word"
      :style="{
        left: `${item.x}px`,
        top: `${item.y}px`,
        fontSize: `${item.fontSize}px`,
        color: item.color
      }"
    >
      {{ item.name }}
    </span>
  </div>
</template>
