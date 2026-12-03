<script lang="ts">
  import Icon from "../lib/Icon.svelte";
  import Radar from "../lib/Radar.svelte";
  import Timeline from "../lib/Timeline.svelte";
  import { CLASSES } from "../lib/classes";
  import { bytes, num, pct, plural, time } from "../lib/format";
  import { store } from "../lib/store.svelte";

  const top = $derived(store.current[0] ?? null);
  const info = $derived(top ? CLASSES[top.class] : null);
  const n = $derived(store.incidents.length);
  const text = $derived.by(() => {
    switch (store.status) {
      case "idle":
        return { title: "Перевірте свою мережу", sub: "NetVarta дивиться, з ким обмінюється даними ваш комп'ютер, і попереджає, якщо це схоже на атаку. Вміст листувань і сторінок не читається." };
      case "danger":
        return { title: info!.name, sub: info!.plain };
      case "warn":
        return { title: "Є підозрілі з'єднання", sub: "Модель не впевнена, що це атака. Зазвичай такі поодинокі з'єднання безпечні." };
      default:
        if (store.finished) {
          return { title: "Сеанс завершено", sub: n ? `Знайдено ${n} ${plural(n, "загрозу", "загрози", "загроз")}. Подробиці – у розділі «Загрози».` : "Підтверджених загроз не знайдено." };
        }
        if (!store.stats.total) return { title: "Слухаю мережу", sub: "Перші результати з'являться за кілька секунд, коли завершиться якесь з'єднання." };
        return { title: "Усе спокійно", sub: n ? `Зараз атак немає. За цей сеанс було: ${n} ${plural(n, "загроза", "загрози", "загроз")}.` : "Атак не виявлено." };
    }
  });
  const recent = $derived(store.incidents.slice(0, 5));
</script>

<div class="page">
  <section class="hero card {store.status}">
    <div class="copy">
      <h1>{text.title}</h1>
      <p class="sub">{text.sub}</p>
      {#if top && info}
        <p class="who num"><b>{top.src}</b><Icon name="arrow" size={16} /><b>{top.dst}</b></p>
        <p class="sub num">Упевненість {pct(top.maxP, 0)} · {num(top.count)} {plural(top.count, "з'єднання", "з'єднання", "з'єднань")}</p>
        <button class="btn" onclick={() => (store.view = "threats")}>Що робити</button>
      {:else if store.mode === "idle"}
        <div class="cta">
          <button class="btn primary" disabled={store.busy} onclick={() => store.startLive()}><Icon name="shield" />Почати спостереження</button>
          <button class="btn" disabled={store.busy} onclick={() => store.startDemo("tour")}><Icon name="demo" size={16} />Показати демо</button>
        </div>
      {/if}
      {#if store.mode === "demo"}
        <p class="note">Демонстрація: записаний трафік із набору CIC-IDS2017, ваша мережа тут не бере участі.</p>
      {:else if store.mode === "live"}
        <p class="note">Адаптер: {store.device?.title}</p>
      {/if}
    </div>
    <div class="radar"><Radar /></div>
  </section>

  <section class="metrics">
    <div class="card"><span class="sub">Перевірено з'єднань</span><b class="num">{num(store.stats.total)}</b></div>
    <div class="card"><span class="sub">Обсяг трафіку</span><b class="num">{bytes(store.stats.bytes)}</b></div>
    <div class="card"><span class="sub">Підозрілих</span><b class="num" class:warn={store.counts.suspicious}>{num(store.counts.suspicious)}</b></div>
    <div class="card"><span class="sub">Загрозливих</span><b class="num" class:danger={store.counts.threat}>{num(store.counts.threat)}</b></div>
  </section>

  <section class="bottom">
    <div class="card">
      <h2>З'єднання за секунду</h2>
      <Timeline />
    </div>
    <div class="card feed">
      <h2>Останні загрози</h2>
      {#each recent as i (i.key)}
        <button onclick={() => (store.view = "threats")}>
          <span class="dot" class:active={store.now - i.last < 8000}></span>
          <span class="what"><b>{CLASSES[i.class].name}</b><span class="sub num">{i.src}</span></span>
          <span class="sub num">{time(i.last)}</span>
        </button>
      {:else}
        <p class="sub none">{store.status === "idle" ? "Тут з'являться знайдені загрози." : "Підтверджених загроз немає."}</p>
      {/each}
    </div>
  </section>
</div>

<style>
  .hero { display: grid; grid-template-columns: minmax(0, 1fr) minmax(260px, 42%); align-items: center; padding: 0; min-height: 330px; overflow: hidden; transition: border-color 0.4s; }
  .hero.danger { border-color: color-mix(in srgb, var(--danger) 55%, var(--line)); }
  .hero.warn { border-color: color-mix(in srgb, var(--warn) 45%, var(--line)); }
  .copy { padding: 32px 8px 32px 36px; display: flex; flex-direction: column; align-items: flex-start; gap: 14px; }
  h1 { font-size: 36px; letter-spacing: -0.03em; }
  .danger h1 { color: var(--danger); }
  .warn h1 { color: var(--warn); }
  .copy > .sub:first-of-type { font-size: 16px; max-width: 48ch; }
  .who { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
  .cta { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 6px; }
  .cta .btn { height: 46px; padding: 0 22px; }
  .note { font-size: 12px; color: var(--faint); }
  .radar { height: 330px; }
  .metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
  .metrics .card { padding: 16px 20px; display: flex; flex-direction: column; gap: 2px; }
  .metrics .sub { font-size: 13px; }
  .metrics b { font-size: 24px; font-weight: 620; letter-spacing: -0.02em; white-space: nowrap; }
  b.warn { color: var(--warn); }
  b.danger { color: var(--danger); }
  .bottom { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(0, 1fr); gap: 16px; flex: 1 0 auto; }
  .bottom .card { display: flex; flex-direction: column; }
  .bottom h2 { margin-bottom: 14px; }
  .feed button { display: flex; align-items: center; gap: 12px; width: 100%; text-align: left; padding: 7px 8px; margin: 0 -8px; border-radius: 10px; }
  .feed button:hover { background: var(--card-2); }
  .what { display: flex; flex-direction: column; flex: 1; min-width: 0; line-height: 1.35; }
  .what b { font-weight: 560; }
  .feed .sub { font-size: 12px; overflow: hidden; text-overflow: ellipsis; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--faint); flex-shrink: 0; }
  .dot.active { background: var(--danger); }
  .none { font-size: 14px !important; }
</style>
