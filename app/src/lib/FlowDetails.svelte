<script lang="ts">
  import { fade, fly } from "svelte/transition";
  import Icon from "./Icon.svelte";
  import VerdictTag from "./VerdictTag.svelte";
  import { CLASSES } from "./classes";
  import { bytes, duration, isLocal, num, pct, protocol, service, time } from "./format";
  import { attackProbability, type Verdict } from "./logic";
  import { store } from "./store.svelte";
  import type { Flow } from "./types";

  let { flow }: { flow: Flow } = $props();
  const v = $derived(store.verdictOf(flow));
  const info = $derived(CLASSES[flow.class]);
  const ranked = $derived(flow.probs.map((p, i) => ({ p, i })).sort((a, b) => b.p - a.p).filter((x) => x.p >= 0.005));
  const TITLE: Record<Verdict, string> = { normal: "Звичайне з'єднання", suspicious: "Підозріле з'єднання", threat: "Загроза" };
  const explain = $derived(
    v === "normal" ? "Схоже на звичайну роботу мережі. Нічого робити не потрібно."
      : v === "suspicious" ? `Трохи схоже на «${info.name.toLowerCase()}», але впевненості недостатньо. Одиничні такі з'єднання зазвичай безпечні.`
        : info.plain,
  );
  const owner = (ip: string) => (isLocal(ip) ? "локальна мережа" : "інтернет");
  const close = () => (store.selected = null);
</script>

<div class="veil" role="presentation" onclick={close} transition:fade={{ duration: 120 }}></div>
<aside class="drawer" aria-label="Деталі з'єднання" transition:fly={{ x: 60, duration: 200 }}>
  <header>
    <VerdictTag verdict={v} text={v === "normal" ? undefined : info.short} />
    <button class="x" aria-label="Закрити" onclick={close}><Icon name="close" /></button>
  </header>
  <h1>{TITLE[v]}</h1>
  <p class="sub">{explain}</p>

  {#if v === "threat"}
    <section>
      <h2>Що зробити</h2>
      <ul>{#each info.advice as a (a)}<li>{a}</li>{/each}</ul>
    </section>
  {/if}

  <section class="route">
    <div><span class="sub">Звідки</span><b class="selectable num">{flow.src}</b><span class="sub">{owner(flow.src)}</span></div>
    <Icon name="arrow" />
    <div><span class="sub">Куди</span><b class="selectable num">{flow.dst}</b><span class="sub">{service(flow.dstPort, flow.srcPort)}</span></div>
  </section>

  <dl>
    <dt>Час</dt><dd class="num">{time(flow.ts)}</dd>
    <dt>Тривалість</dt><dd class="num">{duration(flow.durationMs)}</dd>
    <dt>Обсяг</dt><dd class="num">{bytes(flow.bytes)} · пакетів: {num(flow.packets)}</dd>
    <dt>Протокол</dt><dd class="num">{protocol(flow.protocol)}, порти {flow.srcPort} → {flow.dstPort}</dd>
    <dt>Імовірність атаки</dt><dd class="num">{pct(attackProbability(flow))}</dd>
    {#if flow.truth !== null}
      <dt>Насправді</dt>
      <dd>{CLASSES[flow.truth].name} {#if flow.truth === flow.class}<span class="ok">(модель вгадала)</span>{:else}<span class="bad">(модель помилилась)</span>{/if}</dd>
    {/if}
  </dl>

  <section>
    <h2>Думка моделі</h2>
    {#each ranked as { p, i } (i)}
      <div class="prob">
        <span>{CLASSES[i].short}</span>
        <div class="track"><div style:width="{p * 100}%" class:bad={i !== 0}></div></div>
        <span class="num">{pct(p, 0)}</span>
      </div>
    {/each}
  </section>

  {#if store.settings.developer && store.model}
    <section>
      <h2>Ознаки ({store.model.features.length})</h2>
      {#await store.features(flow.id) then values}
        {#if values}
          <div class="features selectable">
            {#each store.model.features as name, i (name)}<span>{name}</span><span class="num">{Number(values[i].toPrecision(7))}</span>{/each}
          </div>
        {:else}
          <p class="sub">Ознаки старих з'єднань уже не зберігаються.</p>
        {/if}
      {/await}
    </section>
  {/if}
</aside>

<style>
  .veil { position: fixed; inset: 0; background: rgb(5 8 12 / 0.5); z-index: 20; }
  .drawer { position: fixed; inset: 0 0 0 auto; width: 420px; background: var(--card); border-left: 1px solid var(--line); z-index: 21; padding: 24px; overflow-y: auto; display: flex; flex-direction: column; gap: 18px; box-shadow: var(--shadow); }
  .drawer > * { flex-shrink: 0; }
  header { display: flex; justify-content: space-between; align-items: center; }
  .x { padding: 8px; margin: -8px; color: var(--dim); border-radius: 9px; }
  .x:hover { color: var(--text); }
  h1 { font-size: 22px; margin-bottom: -10px; }
  h2 { margin-bottom: 10px; }
  ul { margin: 0; padding-left: 18px; color: var(--dim); }
  .route { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 14px; background: var(--card-2); border-radius: 12px; padding: 14px 16px; }
  .route div { display: flex; flex-direction: column; min-width: 0; font-size: 12px; }
  .route b { font-size: 14px; overflow-wrap: anywhere; }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 8px 16px; margin: 0; }
  dt { color: var(--dim); }
  dd { margin: 0; text-align: right; }
  .ok { color: var(--safe); }
  .bad { color: var(--danger); }
  .prob { display: grid; grid-template-columns: 110px 1fr 48px; gap: 10px; align-items: center; font-size: 13px; padding: 3px 0; }
  .prob .num { text-align: right; }
  .track { height: 6px; border-radius: 9px; background: var(--card-2); overflow: hidden; }
  .track div { height: 100%; background: var(--safe); border-radius: 9px; }
  .track div.bad { background: var(--danger); }
  .features { display: grid; grid-template-columns: 1fr auto; gap: 3px 12px; font-size: 12px; color: var(--dim); }
  .features .num { color: var(--text); text-align: right; }
</style>
