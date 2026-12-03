<script lang="ts">
  import { store, type Theme } from "../lib/store.svelte";
  import type { Sensitivity } from "../lib/logic";

  const LEVELS: { id: Sensitivity; label: string; text: string }[] = [
    { id: "low", label: "Низька", text: "Тривога, лише якщо ймовірність атаки від 90 %. Найменше хибних тривог." },
    { id: "medium", label: "Середня", text: "Тривога від 70 %. Підходить більшості." },
    { id: "high", label: "Висока", text: "Тривога щоразу, коли модель обирає клас атаки. Можливі хибні тривоги." },
  ];
  const THEMES: { id: Theme; label: string }[] = [{ id: "dark", label: "Темна" }, { id: "light", label: "Світла" }];
  const level = $derived(LEVELS.find((l) => l.id === store.settings.sensitivity)!);
</script>

<div class="page">
  <div class="head"><h1>Налаштування</h1></div>
  <section class="card">
    <div class="row">
      <div><b>Чутливість</b><p class="sub">{level.text} Діє для нових з'єднань.</p></div>
      <div class="seg" role="group" aria-label="Чутливість">
        {#each LEVELS as l (l.id)}<button class:on={store.settings.sensitivity === l.id} aria-pressed={store.settings.sensitivity === l.id} onclick={() => store.save({ sensitivity: l.id })}>{l.label}</button>{/each}
      </div>
    </div>
    <div class="row">
      <div><b>Мережевий адаптер</b><p class="sub">{store.networkError?.code === "no_driver" ? "Драйвер захоплення не встановлено." : "Через нього йде трафік, який перевіряється. Зміна діє з наступного запуску."}</p></div>
      <select aria-label="Мережевий адаптер" disabled={!store.network?.interfaces.length} value={store.device?.name ?? ""} onchange={(e) => store.save({ device: e.currentTarget.value })}>
        {#each store.network?.interfaces ?? [] as i (i.name)}<option value={i.name}>{i.title} ({i.addresses[0]})</option>{:else}<option value="">Немає</option>{/each}
      </select>
    </div>
    <div class="row">
      <div><b>Вигляд</b><p class="sub">Кольори застосунку.</p></div>
      <div class="seg" role="group" aria-label="Тема">
        {#each THEMES as t (t.id)}<button class:on={store.settings.theme === t.id} aria-pressed={store.settings.theme === t.id} onclick={() => store.save({ theme: t.id })}>{t.label}</button>{/each}
      </div>
    </div>
    <div class="row">
      <div><b>Режим розробника</b><p class="sub">Порти, ймовірності, усі ознаки з'єднання та розділ «Модель».</p></div>
      <button class="switch" role="switch" aria-checked={store.settings.developer} aria-label="Режим розробника" onclick={() => store.save({ developer: !store.settings.developer })}><i></i></button>
    </div>
  </section>

  <section class="card about">
    <b>NetVarta 1.0</b>
    <p class="sub">Навчальний проєкт з дисципліни «Обробка надвеликих масивів даних», Group 2, КІ-61мп: Палашевський І. Т., Поліщук М., Яровіков В., Згуровський В.</p>
    <p class="sub">Усі обчислення виконуються на цьому комп'ютері, дані нікуди не надсилаються. Це навчальний прототип, він не замінює антивірус і брандмауер.</p>
  </section>
</div>

<style>
  .page > * { max-width: 820px; }
  .card { padding: 4px 24px; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 32px; padding: 18px 0; }
  .row + .row { border-top: 1px solid var(--line); }
  .row > div:first-child { min-width: 0; }
  .row > :last-child { flex-shrink: 0; }
  b { font-weight: 600; }
  select { background: var(--card-2); border: 1px solid var(--line); border-radius: 10px; height: 38px; padding: 0 12px; width: 290px; text-overflow: ellipsis; }
  option { background: var(--card); }
  .switch { width: 46px; height: 26px; border-radius: 99px; background: var(--line); position: relative; transition: background 0.2s; }
  .switch i { position: absolute; top: 3px; left: 3px; width: 20px; height: 20px; border-radius: 50%; background: #fff; transition: translate 0.2s var(--ease); }
  .switch[aria-checked="true"] { background: var(--safe); }
  .switch[aria-checked="true"] i { translate: 20px 0; }
  .about { padding: 20px 24px; display: grid; gap: 8px; }
</style>
