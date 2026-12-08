<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  lines: { type: Array, default: () => ['派易科技AI外呼测试0A1'] },
  fontSize: { type: Number, default: 14 },
  color: { type: String, default: 'rgba(0, 0, 0, 0.06)' },
  rotate: { type: Number, default: -22 },
  gapX: { type: Number, default: 240 },
  gapY: { type: Number, default: 160 }
})

function buildTile() {
  const dpr = window.devicePixelRatio || 1
  const canvas = document.createElement('canvas')
  canvas.width = props.gapX * dpr
  canvas.height = props.gapY * dpr
  const ctx = canvas.getContext('2d')
  ctx.scale(dpr, dpr)
  ctx.translate(props.gapX / 2, props.gapY / 2)
  ctx.rotate((props.rotate * Math.PI) / 180)
  ctx.font = `${props.fontSize}px -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", "Helvetica Neue", Arial, sans-serif`
  ctx.fillStyle = props.color
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'

  const lines = props.lines.filter(Boolean)
  const lineHeight = props.fontSize + 8
  const startY = -((lines.length - 1) * lineHeight) / 2
  lines.forEach((line, index) => {
    ctx.fillText(line, 0, startY + index * lineHeight)
  })
  return canvas.toDataURL('image/png')
}

const background = ref('')

function refresh() {
  background.value = buildTile()
}

refresh()

watch(
  () => [props.lines, props.fontSize, props.color, props.rotate, props.gapX, props.gapY],
  refresh,
  { deep: true }
)

const layerStyle = computed(() => ({
  backgroundImage: background.value ? `url(${background.value})` : 'none',
  backgroundSize: `${props.gapX}px ${props.gapY}px`
}))
</script>

<template>
  <div class="watermark-layer" :style="layerStyle" aria-hidden="true"></div>
</template>

<style scoped>
.watermark-layer {
  position: fixed;
  inset: 0;
  z-index: 1900;
  pointer-events: none;
  background-repeat: repeat;
  user-select: none;
}
</style>
