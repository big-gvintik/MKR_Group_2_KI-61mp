<script lang="ts">
  import Icon from "../lib/Icon.svelte";
  import { CLASSES } from "../lib/classes";
  import { num, pct, plural, time } from "../lib/format";
  import { store } from "../lib/store.svelte";

  let open = $state<string | null>(null);
</script>

<div class="page">
  <div class="head">
    <div><h1>Загрози</h1><p class="sub">Схожі небезпечні з'єднання між тими самими комп'ютерами об'єднано в одну загрозу. Поодинокі збіги з масовими атаками сюди не потрапляють.</p></div>
    <button class="btn small" disabled={!store.incidents.length} onclick={() => store.exportCsv()}><Icon name="down" size={15} />Зберегти звіт</button>
  </div>

  {#each store.incidents as i (i.key)}
    {@const c = CLASSES[i.class]}
    {@const active = store.mode !== "idle" && store.now - i.last < 8000}
    <article class="card" class:active>
      <button class="row" aria-expanded={open === i.key} onclick={() => (open = open === i.key ? null : i.key)}>
        <span class="mark"><Icon name="threats" size={20} /></span>
        <span class="what">
          <b>{c.name}</b>
          <span class="sub num">{i.src} <Icon name="arrow" size={13} /> {i.dst}</span>
        </span>
        <span class="facts num">
          <span>{num(i.count)} {plural(i.count, "з'єднання", "з'єднання", "з'єднань")}</span>
          <span class="sub">{active ? "триває зараз" : `останнє о ${time(i.last)}`}</span>
        </span>
        <span class="conf num"><b>{i.count ? pct(i.maxP, 0) : "правило"}</b><span class="sub">{i.count ? "упевненість" : "сканування"}</span></span>
      </button>
      {#if open === i.key}
        <div class="more">
          <div><h2>Що сталося</h2><p class="sub">{c.plain}</p></div>
          <div><h2>Що зробити</h2><ul>{#each c.advice as a (a)}<li>{a}</li>{/each}</ul></div>
          {#if store.settings.developer}
            <div class="tech">
              <h2>Технічно</h2>
              <p class="sub">{c.signs}</p>
              <p class="sub num selectable">
                {time(i.first)}–{time(i.last)} · різних портів: {num(i.ports.size)}{i.byRule ? " · спрацювало правило «≥ 100 портів за хвилину»" : ""}
              </p>
            </div>
          {/if}
        </div>
      {/if}
    </article>
  {:else}
    <div class="card empty"><b>Загроз не виявлено</b>{store.status === "idle" ? "Почніть спостереження або подивіться демонстрацію, щоб побачити, як це виглядає." : "Якщо щось трапиться, воно з'явиться тут із поясненням і порадами."}</div>
  {/each}
</div>

<style>
  .page { gap: 12px; }
  .head { margin-bottom: 8px; }
  article { padding: 0; }
  article.active { border-color: color-mix(in srgb, var(--danger) 55%, var(--line)); }
  .row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto 100px; gap: 18px; align-items: center; width: 100%; text-align: left; padding: 16px 20px; border-radius: var(--r); }
  .row:hover { background: color-mix(in srgb, var(--card-2) 50%, transparent); }
  .mark { color: var(--faint); background: var(--card-2); border-radius: 12px; padding: 10px; }
  .active .mark { color: var(--danger); background: color-mix(in srgb, var(--danger) 14%, transparent); }
  .what, .facts, .conf { display: flex; flex-direction: column; line-height: 1.4; min-width: 0; }
  .what b { font-size: 15px; font-weight: 600; }
  .what .sub { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .facts, .conf { text-align: right; }
  .row .sub { font-size: 13px; }
  .more { display: grid; grid-template-columns: 1fr 1fr; gap: 20px 32px; padding: 4px 20px 20px 80px; }
  .more h2 { margin-bottom: 4px; }
  .tech { grid-column: 1 / -1; }
  ul { margin: 0; padding-left: 18px; color: var(--dim); }
</style>
