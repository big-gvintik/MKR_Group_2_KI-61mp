<script lang="ts">
  import Icon from "../lib/Icon.svelte";
  import VerdictTag from "../lib/VerdictTag.svelte";
  import { CLASSES } from "../lib/classes";
  import { bytes, duration, pct, protocol, service, time } from "../lib/format";
  import { attackProbability, type Verdict } from "../lib/logic";
  import { store } from "../lib/store.svelte";
  import type { Flow } from "../lib/types";

  const SHOWN = 200;
  const FILTERS: { id: Verdict | "all"; label: string }[] = [
    { id: "all", label: "Усі" }, { id: "normal", label: "Звичайні" }, { id: "suspicious", label: "Підозрілі" }, { id: "threat", label: "Загрози" },
  ];
  let filter = $state<Verdict | "all">("all");
  let query = $state("");
  let frozen = $state.raw<Flow[] | null>(null);

  const dev = $derived(store.settings.developer);
  const rows = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return (frozen ?? store.flows)
      .filter((f) => (filter === "all" || store.verdictOf(f) === filter)
        && (!q || `${f.src} ${f.dst} ${f.srcPort} ${f.dstPort} ${service(f.dstPort, f.srcPort)} ${CLASSES[f.class].name} ${CLASSES[f.class].short}`.toLowerCase().includes(q)))
      .slice(0, SHOWN);
  });
</script>

<div class="page">
  <div class="head">
    <div><h1>З'єднання</h1><p class="sub">Кожен рядок – один обмін даними між двома комп'ютерами. Натисніть, щоб побачити пояснення.</p></div>
    <button class="btn small" disabled={!store.flows.length} onclick={() => (frozen = frozen ? null : store.flows)}>
      <Icon name={frozen ? "demo" : "pause"} size={15} />{frozen ? "Продовжити" : "Призупинити список"}
    </button>
  </div>
  <div class="tools">
    <div class="seg" role="group" aria-label="Фільтр">
      {#each FILTERS as f (f.id)}<button class:on={filter === f.id} aria-pressed={filter === f.id} onclick={() => (filter = f.id)}>{f.label}</button>{/each}
    </div>
    <label class="search"><Icon name="search" size={16} /><input placeholder="Адреса, порт або тип" aria-label="Пошук" bind:value={query} /></label>
  </div>

  <div class="card table">
    {#if rows.length}
      <table>
        <thead>
          <tr>
            <th>Час</th><th>Висновок</th><th>Звідки</th><th>Куди</th><th>Що це</th>
            {#if dev}<th class="r">Протокол</th><th class="r">Тривалість</th><th class="r">P(атаки)</th>{/if}
            <th class="r">Обсяг</th>
          </tr>
        </thead>
        <tbody>
          {#each rows as f (f.id)}
            {@const v = store.verdictOf(f)}
            <tr class={v} tabindex="0" onclick={() => (store.selected = f)} onkeydown={(e) => e.key === "Enter" && (store.selected = f)}>
              <td class="num dim">{time(f.ts)}</td>
              <td><VerdictTag verdict={v} text={v === "normal" ? undefined : CLASSES[f.class].short} /></td>
              <td class="num" title={f.src}>{f.src}{#if dev}<span class="dim">:{f.srcPort}</span>{/if}</td>
              <td class="num" title={f.dst}>{f.dst}{#if dev}<span class="dim">:{f.dstPort}</span>{/if}</td>
              <td class="dim">{service(f.dstPort, f.srcPort)}</td>
              {#if dev}<td class="r num dim">{protocol(f.protocol)}</td><td class="r num dim">{duration(f.durationMs)}</td><td class="r num">{pct(attackProbability(f))}</td>{/if}
              <td class="r num dim">{bytes(f.bytes)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    {:else if store.flows.length}
      <div class="empty"><b>Нічого не знайдено</b>Змініть фільтр або пошук.</div>
    {:else}
      <div class="empty"><b>З'єднань поки немає</b>Почніть спостереження або запустіть демонстрацію.</div>
    {/if}
  </div>
</div>

<style>
  .page { overflow: hidden; }
  .tools { display: flex; gap: 12px; justify-content: space-between; flex-wrap: wrap; }
  .search { display: flex; align-items: center; gap: 8px; background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 0 14px; height: 38px; width: 260px; color: var(--dim); }
  .search:focus-within { border-color: var(--info); }
  input { border: 0; background: none; outline: 0; width: 100%; color: var(--text); }
  input::placeholder { color: var(--faint); }
  .table { flex: 1 1 0; min-height: 0; overflow: auto; padding: 0; display: flex; flex-direction: column; }
  table { border-collapse: collapse; width: 100%; font-size: 13px; }
  th { position: sticky; top: 0; background: var(--card); text-align: left; font-weight: 550; color: var(--faint); padding: 13px 10px; box-shadow: inset 0 -1px var(--line); white-space: nowrap; z-index: 1; }
  td { padding: 8px 10px; border-bottom: 1px solid color-mix(in srgb, var(--line) 55%, transparent); white-space: nowrap; max-width: 210px; overflow: hidden; text-overflow: ellipsis; }
  th:first-child, td:first-child { padding-left: 20px; }
  th:last-child, td:last-child { padding-right: 20px; }
  .r { text-align: right; }
  .dim { color: var(--dim); }
  tbody tr { cursor: pointer; }
  tbody tr:hover { background: var(--card-2); }
  tbody tr:focus-visible { outline-offset: -2px; }
  tr.threat td:first-child { box-shadow: inset 3px 0 var(--danger); }
  tr.suspicious td:first-child { box-shadow: inset 3px 0 var(--warn); }
</style>
