<script lang="ts" module>
  const PATHS = {
    home: "M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z",
    flows: "M4 7h13M14 4l3 3-3 3M20 17H7M10 14l-3 3 3 3",
    threats: "M12 3l9 16H3zM12 10v4M12 16.5v.5",
    map: "M6 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 6.5l8 3M16.5 11.5l-7 5",
    demo: "M7 4l13 8-13 8z",
    dev: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
    settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM9 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
    shield: "M12 3l8 3v6c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V6z",
    check: "M8 12l3 3 5-6",
    stop: "M7 7h10v10H7z",
    close: "M6 6l12 12M18 6L6 18",
    arrow: "M5 12h14M13 6l6 6-6 6",
    down: "M12 4v11M7 11l5 5 5-5M5 20h14",
    pause: "M8 5v14M16 5v14",
    search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4 4",
  };
  export type IconName = keyof typeof PATHS;
</script>

<script lang="ts">
  let { name, size = 18 }: { name: IconName; size?: number } = $props();
</script>

<svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <path d={PATHS[name]} />
</svg>

<style>
  svg { flex-shrink: 0; display: block; }
</style>
