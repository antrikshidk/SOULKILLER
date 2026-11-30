<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 28 28"
    class="shrink-0 drop-shadow-[0_0_8px_rgba(255,0,60,0.55)]"
    role="img"
    aria-label="SOULKILLER"
  >
    <polygon
      points="4,1 24,1 27,4 27,24 24,27 4,27 1,24 1,4"
      class="fill-[#07070a] stroke-[#ff003c]"
      stroke-width="1.6"
    />
    <path
      d="M7 9h14l-2.5 3.5H11l5.5 4H7l2.5-3.5H16L10.5 9z"
      class="fill-[#ff003c]"
    />
    <path
      d="M7 19.5h14M19 6.5h3v3"
      stroke="#00f0ff"
      stroke-width="1.6"
      stroke-linecap="square"
      fill="none"
    />
  </svg>
</template>

<script setup>
defineProps({ size: { type: Number, default: 28 } })
</script>
