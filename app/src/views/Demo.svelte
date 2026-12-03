<script lang="ts">
  import Icon from "../lib/Icon.svelte";
  import { CLASSES } from "../lib/classes";
  import { store } from "../lib/store.svelte";

  const running = (id: string) => store.mode === "demo" && store.scenario === id;
</script>

<div class="page">
  <div class="head">
    <div>
      <h1>Демонстрація</h1>
      <p class="sub">Подивіться, як виглядають різні атаки. Це записаний трафік навчальної мережі, тому вашому комп'ютеру нічого не загрожує.</p>
    </div>
  </div>

  <button class="card tour" disabled={store.busy} onclick={() => store.startDemo("tour")}>
    <span class="play"><Icon name="demo" size={22} /></span>
    <span><b>Усі атаки по черзі</b><span class="sub">Сім атак із паузами між ними, близько двох хвилин. Найкраще для знайомства.</span></span>
    {#if running("tour")}<span class="tag normal">Триває</span>{/if}
  </button>

  <div class="grid">
    {#each CLASSES as c, i (c.id)}
      <button class="card" disabled={store.busy} onclick={() => store.startDemo(c.id)}>
        <span class="top"><b>{c.name}</b>{#if running(c.id)}<span class="tag normal">Триває</span>{:else}<span class="go"><Icon name="demo" size={15} /></span>{/if}</span>
        <span class="analogy">{c.analogy}</span>
        <span class="sub">{i ? c.signs : "Подивіться, як працює мережа без атак. Тут видно й рідкісні хибні тривоги."}</span>
      </button>
    {/each}
  </div>
  <p class="sub foot">Кожен приклад складено з випадково обраних з'єднань, яких модель не бачила під час навчання. Якщо вона помиляється, це видно в деталях з'єднання.</p>
</div>

<style>
  button.card { text-align: left; transition: border-color 0.15s, transform 0.2s var(--ease); }
  button.card:hover:not(:disabled) { border-color: var(--safe); }
  .tour { display: flex; align-items: center; gap: 18px; }
  .tour > span:nth-child(2) { display: flex; flex-direction: column; flex: 1; }
  .tour b { font-size: 17px; }
  .play { display: grid; place-items: center; width: 52px; height: 52px; border-radius: 50%; background: var(--safe); color: var(--on-accent); flex-shrink: 0; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(270px, 1fr)); gap: 16px; }
  .grid .card { display: flex; flex-direction: column; gap: 8px; }
  .top { display: flex; justify-content: space-between; align-items: center; min-height: 28px; }
  .top b { font-size: 16px; font-weight: 620; }
  .go { color: var(--dim); background: var(--card-2); padding: 7px; border-radius: 50%; }
  .card:hover .go { color: var(--safe); }
  .grid .sub { font-size: 13px; }
  .foot { font-size: 13px; }
</style>
