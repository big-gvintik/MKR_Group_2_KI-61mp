<script lang="ts">
  import { CLASSES } from "../lib/classes";
  import { dec, num, pct } from "../lib/format";
  import { store } from "../lib/store.svelte";

  const m = $derived(store.model);
  const s = $derived(store.stats);
  const rate = $derived(store.history.length > 1 ? store.history.slice(-11, -1).reduce((a, x) => a + x.normal + x.suspicious + x.threat, 0) / Math.min(10, store.history.length - 1) : 0);
  const maxClass = $derived(Math.max(1, ...store.classCounts));
  const maxImp = $derived(m ? m.importance[0][1] : 1);
  const runtime = $derived([
    ["Швидкість", `${dec(rate, 1)} з'єднань/с`],
    ["Класифікація одного", s.inferUs ? `${dec(s.inferUs, 1)} мкс` : "–"],
    ["Пакетів", num(s.packets)],
    ["Втрачено пакетів", num(s.dropped)],
    ["Відкритих з'єднань", num(s.openFlows)],
    ["Збіг з міткою (демо)", s.withTruth ? `${pct(s.agree / s.withTruth, 2)} з ${num(s.withTruth)}` : "–"],
  ]);
</script>

<div class="page">
  <div class="head"><div><h1>Модель</h1><p class="sub">Стан обробки зараз і якість моделі на тестових даних CIC-IDS2017.</p></div></div>

  <section class="card runtime">
    {#each runtime as [k, v] (k)}<div><span class="sub">{k}</span><b class="num">{v}</b></div>{/each}
  </section>

  {#if m}
    <div class="two">
      <section class="card">
        <h2>Класи в цьому сеансі</h2>
        {#each CLASSES as c, i (c.id)}
          <div class="barrow"><span>{c.id}</span><div class="track"><div class:bad={i} style:width="{(store.classCounts[i] / maxClass) * 100}%"></div></div><span class="num">{num(store.classCounts[i])}</span></div>
        {/each}
      </section>
      <section class="card">
        <h2>Найважливіші ознаки</h2>
        {#each m.importance.slice(0, 8) as [name, v] (name)}
          <div class="barrow imp"><span title={name}>{name}</span><div class="track"><div class="info" style:width="{(v / maxImp) * 100}%"></div></div><span class="num">{dec(v, 3)}</span></div>
        {/each}
      </section>
    </div>

    <section class="card">
      <h2>Random Forest: {m.trees} дерев, {num(m.nodes)} вузлів, {m.features.length} ознак</h2>
      <p class="sub">
        Тест: {num(m.n_test)} з'єднань · macro-F1 {dec(m.macro_f1, 3)} · accuracy {dec(m.accuracy, 4)} · знайдено атак {pct(m.attack_recall, 2)} · хибних тривог {pct(m.fpr, 2)}
      </p>
      <div class="scroll">
        <table class="selectable">
          <thead><tr><th>Справжній клас ↓ / модель →</th>{#each m.classes as c (c)}<th class="r">{c}</th>{/each}<th class="r">Precision</th><th class="r">Recall</th><th class="r">F1</th></tr></thead>
          <tbody>
            {#each m.confusion as row, i (i)}
              {@const total = row.reduce((a, b) => a + b, 0)}
              <tr>
                <th>{m.classes[i]}</th>
                {#each row as v, j (j)}
                  <td class="r num" class:zero={!v} style:background={v ? `color-mix(in srgb, var(${i === j ? "--safe" : "--danger"}) ${i === j ? 22 : Math.max(6, Math.round((v / total) * 90))}%, transparent)` : ""}>{num(v)}</td>
                {/each}
                <td class="r num">{dec(m.precision[i], 3)}</td><td class="r num">{dec(m.recall[i], 3)}</td><td class="r num">{dec(m.f1[i], 3)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    </section>

    <section class="card limits">
      <h2>Обмеження</h2>
      <ul>
        <li>Навчальні й тестові дані взято з тих самих п'яти днів однієї мережі 2017 року, тому на чужому трафіку точність нижча і можливі хибні тривоги.</li>
        <li>Ознаки обчислено так само, як у CICFlowMeter 2017, разом з його особливостями. Живе з'єднання без нових пакетів закривається через 15 с (у CICFlowMeter – 120 с).</li>
        <li>Бачимо лише TCP та UDP цього комп'ютера. Вміст пакетів не зберігається. Застосунок попереджає, але нічого не блокує.</li>
      </ul>
    </section>
  {/if}
</div>

<style>
  .runtime { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
  .runtime div { display: flex; flex-direction: column; }
  .runtime .sub { font-size: 13px; }
  .runtime b { font-size: 17px; font-weight: 600; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
  @media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
  h2 { margin-bottom: 12px; }
  .barrow { display: grid; grid-template-columns: 90px 1fr 60px; gap: 12px; align-items: center; font-size: 13px; padding: 4px 0; }
  .barrow.imp { grid-template-columns: 190px 1fr 46px; }
  .barrow span:first-child { overflow: hidden; text-overflow: ellipsis; color: var(--dim); }
  .barrow .num { text-align: right; }
  .track { height: 8px; border-radius: 9px; background: var(--card-2); overflow: hidden; }
  .track div { height: 100%; border-radius: 9px; background: var(--safe); transition: width 0.3s; }
  .track div.bad { background: var(--danger); }
  .track div.info { background: var(--info); }
  .scroll { overflow-x: auto; margin-top: 12px; }
  table { border-collapse: separate; border-spacing: 2px; font-size: 12px; width: 100%; }
  th { font-weight: 550; color: var(--dim); text-align: left; padding: 5px 8px; white-space: nowrap; }
  td { padding: 5px 8px; border-radius: 5px; white-space: nowrap; }
  .r { text-align: right; }
  .zero { color: var(--faint); }
  ul { margin: 0; padding-left: 18px; color: var(--dim); display: grid; gap: 6px; }
</style>
