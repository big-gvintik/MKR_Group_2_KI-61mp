<script lang="ts">
  /** Стовпці «з'єднань за секунду», складені за вердиктом. */
  import { HISTORY_SECONDS } from "./logic";
  import { store } from "./store.svelte";
  import { num, time } from "./format";

  const total = (s: { normal: number; suspicious: number; threat: number }) => s.normal + s.suspicious + s.threat;
  const bars = $derived.by(() => {
    const h = store.history;
    return [...Array(Math.max(0, HISTORY_SECONDS - h.length)).fill(null), ...h] as ((typeof h)[number] | null)[];
  });
  const max = $derived(Math.max(10, ...store.history.map(total)));
  let hover = $state<number | null>(null);
  const shown = $derived(hover === null ? null : bars[hover]);
</script>

<div class="wrap">
  <div class="top">
    <span class="scale num">{num(max)} за секунду</span>
    <span class="legend">
      {#if shown}
        <span class="num">{time(shown.t * 1000)}</span>
        <span class="num"><i class="n"></i>{num(shown.normal)}</span>
        <span class="num"><i class="s"></i>{num(shown.suspicious)}</span>
        <span class="num"><i class="t"></i>{num(shown.threat)}</span>
      {:else}
        <span><i class="n"></i>звичайні</span><span><i class="s"></i>підозрілі</span><span><i class="t"></i>загрози</span>
      {/if}
    </span>
  </div>
  <div class="bars" role="img" aria-label="Кількість з'єднань за останні {HISTORY_SECONDS} секунд" onmouseleave={() => (hover = null)}>
    {#each bars as b, i (i)}
      <div class="col" role="presentation" class:hover={hover === i} onmouseenter={() => (hover = i)}>
        {#if b}
          <div class="t" style:height="{(b.threat / max) * 100}%"></div>
          <div class="s" style:height="{(b.suspicious / max) * 100}%"></div>
          <div class="n" style:height="{(b.normal / max) * 100}%"></div>
        {/if}
      </div>
    {/each}
  </div>
  <div class="axis"><span>{HISTORY_SECONDS} с тому</span><span>зараз</span></div>
</div>

<style>
  .wrap { flex: 1; display: flex; flex-direction: column; gap: 8px; }
  .top, .axis, .legend { display: flex; justify-content: space-between; gap: 14px; font-size: 12px; color: var(--dim); }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  i { width: 8px; height: 8px; border-radius: 3px; }
  .bars { display: flex; gap: 2px; flex: 1; min-height: 120px; border-bottom: 1px solid var(--line); }
  .col { flex: 1; display: flex; flex-direction: column; justify-content: flex-end; min-width: 0; border-radius: 3px 3px 0 0; overflow: hidden; }
  .col.hover { background: var(--card-2); }
  .n { background: var(--safe); }
  .s { background: var(--warn); }
  .t { background: var(--danger); }
  .col .n { opacity: 0.75; }
</style>
