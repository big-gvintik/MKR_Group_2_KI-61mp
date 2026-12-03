<script lang="ts">
  import { fade, fly } from "svelte/transition";
  import { openUrl } from "@tauri-apps/plugin-opener";
  import Icon, { type IconName } from "./lib/Icon.svelte";
  import FlowDetails from "./lib/FlowDetails.svelte";
  import { store, type View } from "./lib/store.svelte";
  import { plural } from "./lib/format";
  import Home from "./views/Home.svelte";
  import Flows from "./views/Flows.svelte";
  import Threats from "./views/Threats.svelte";
  import Map from "./views/Map.svelte";
  import Demo from "./views/Demo.svelte";
  import Dev from "./views/Dev.svelte";
  import Settings from "./views/Settings.svelte";

  const VIEWS = { home: Home, flows: Flows, threats: Threats, map: Map, demo: Demo, dev: Dev, settings: Settings };
  const NAV: { id: View; label: string; icon: IconName; dev?: boolean }[] = [
    { id: "home", label: "Огляд", icon: "home" },
    { id: "flows", label: "З'єднання", icon: "flows" },
    { id: "threats", label: "Загрози", icon: "threats" },
    { id: "map", label: "Карта", icon: "map" },
    { id: "demo", label: "Демонстрація", icon: "demo" },
    { id: "dev", label: "Модель", icon: "dev", dev: true },
    { id: "settings", label: "Налаштування", icon: "settings" },
  ];

  const ERRORS: Record<string, { title: string; text: string }> = {
    no_driver: { title: "Потрібен драйвер Npcap", text: "Щоб бачити мережевий трафік у Windows, встановіть безкоштовний драйвер Npcap і запустіть спостереження ще раз. Демонстрація працює і без нього." },
    no_permission: { title: "Немає доступу до мережі", text: "Система не дозволяє бачити мережеві пакети. На Mac надайте доступ кнопкою нижче (діє до перезавантаження). У Windows перевстановіть Npcap без обмеження «лише для адміністраторів» або запустіть NetVarta від імені адміністратора." },
    no_interface: { title: "Мережу не знайдено", text: "Не знайдено жодного підключеного мережевого адаптера. Перевірте Wi-Fi або кабель." },
    open_failed: { title: "Не вдалося почати спостереження", text: "Адаптер не відкрився. Спробуйте інший у налаштуваннях." },
    capture_lost: { title: "Спостереження перервано", text: "Зв'язок з адаптером втрачено. Перевірте підключення і запустіть знову." },
  };
  const isMac = navigator.userAgent.includes("Mac");

  const Current = $derived(VIEWS[store.view]);
  const err = $derived(store.error ? (ERRORS[store.error.code] ?? { title: "Сталася помилка", text: "" }) : null);
  const threats = $derived(store.incidents.length);

  store.init();
  $effect(() => {
    document.documentElement.dataset.theme = store.settings.theme;
  });

  function onkeydown(e: KeyboardEvent) {
    if (e.key !== "Escape") return;
    if (store.error) store.error = null;
    else store.selected = null;
  }
</script>

<svelte:window {onkeydown} />

<div class="shell">
  <aside>
    <div class="brand">
      <span class="logo"><Icon name="shield" size={22} /></span>
      <span>NetVarta</span>
    </div>
    <nav aria-label="Розділи">
      {#each NAV.filter((n) => !n.dev || store.settings.developer) as n (n.id)}
        <button class:on={store.view === n.id} aria-current={store.view === n.id ? "page" : undefined} onclick={() => (store.view = n.id)}>
          <Icon name={n.icon} />
          <span>{n.label}</span>
          {#if n.id === "threats" && threats}<span class="badge num">{threats}</span>{/if}
        </button>
      {/each}
    </nav>
    <div class="session">
      {#if store.mode === "idle"}
        <p class="sub">Спостереження вимкнено</p>
        <button class="btn primary" disabled={store.busy} onclick={() => store.startLive()}>Почати спостереження</button>
      {:else}
        <p class="live"><i></i>{store.mode === "live" ? "Спостереження триває" : "Демонстрація"}</p>
        {#if store.mode === "demo"}<div class="bar"><div style:width="{store.progress * 100}%"></div></div>{/if}
        <button class="btn stop" onclick={() => store.stop()}><Icon name="stop" size={16} />Зупинити</button>
      {/if}
    </div>
  </aside>

  <main>
    {#key store.view}
      <div class="view" in:fade={{ duration: 140 }}><Current /></div>
    {/key}
  </main>

  {#if store.selected}
    <FlowDetails flow={store.selected} />
  {/if}

  {#if err && store.error}
    <div class="veil" transition:fade={{ duration: 120 }}>
      <div class="modal card" role="alertdialog" aria-labelledby="err-title" aria-describedby="err-text">
        <h2 id="err-title">{err.title}</h2>
        <p class="sub" id="err-text">{err.text}</p>
        {#if store.error.detail}<p class="detail selectable">{store.error.detail}</p>{/if}
        <div class="actions">
          <button class="btn small" onclick={() => (store.error = null)}>Закрити</button>
          {#if store.error.code === "no_driver" && !isMac}
            <button class="btn small" onclick={() => openUrl("https://npcap.com/#download")}>Сайт Npcap</button>
          {:else if store.error.code === "no_permission" && isMac}
            <button class="btn small" onclick={() => store.grantAccess()}>Надати доступ</button>
          {/if}
          {#if store.mode === "idle"}
            <button class="btn small primary" onclick={() => store.startDemo("tour")}>Показати демо</button>
          {/if}
        </div>
      </div>
    </div>
  {/if}

  {#if store.toast}
    <div class="toast" role="status" transition:fly={{ y: 20, duration: 180 }}>{store.toast}</div>
  {/if}
  <div class="sr" aria-live="assertive">
    {#if store.status === "danger"}Увага: {store.current.length} {plural(store.current.length, "активна загроза", "активні загрози", "активних загроз")}{/if}
  </div>
</div>

<style>
  .shell { display: grid; grid-template-columns: 228px 1fr; height: 100%; }
  aside { display: flex; flex-direction: column; background: var(--side); border-right: 1px solid var(--line); padding: 22px 14px 16px; min-height: 0; }
  .brand { display: flex; align-items: center; gap: 10px; padding: 0 10px 22px; font-size: 18px; font-weight: 680; letter-spacing: -0.02em; }
  .logo { color: var(--safe); }
  nav { display: flex; flex-direction: column; gap: 3px; overflow-y: auto; }
  nav button { display: flex; align-items: center; gap: 12px; height: 42px; flex-shrink: 0; padding: 0 12px; border-radius: 11px; color: var(--dim); font-weight: 520; text-align: left; transition: background 0.15s, color 0.15s; }
  nav button:hover { color: var(--text); background: var(--card-2); }
  nav button.on { color: var(--text); background: var(--card-2); }
  nav button.on :global(svg) { color: var(--safe); }
  .badge { margin-left: auto; min-width: 22px; padding: 0 7px; border-radius: 99px; background: var(--danger); color: #fff; font-size: 12px; font-weight: 650; text-align: center; line-height: 20px; }
  :global([data-theme="dark"]) .badge { color: #2b0509; }
  .session { margin-top: auto; padding-top: 14px; display: flex; flex-direction: column; gap: 10px; }
  .session p { font-size: 13px; padding: 0 4px; }
  .live { display: flex; align-items: center; gap: 8px; }
  .live i { width: 8px; height: 8px; border-radius: 50%; background: var(--safe); animation: pulse 1.6s infinite; }
  @keyframes pulse { 50% { opacity: 0.35; } }
  .bar { height: 4px; border-radius: 9px; background: var(--card-2); overflow: hidden; margin: 0 4px; }
  .bar div { height: 100%; background: var(--safe); transition: width 0.3s linear; }
  main { min-width: 0; min-height: 0; position: relative; }
  .view { position: absolute; inset: 0; }
  .veil { position: fixed; inset: 0; background: rgb(5 8 12 / 0.6); display: grid; place-items: center; z-index: 30; padding: 24px; }
  .modal { width: min(460px, 100%); display: flex; flex-direction: column; gap: 12px; box-shadow: var(--shadow); padding: 24px; }
  .modal h2 { font-size: 18px; }
  .detail { font-size: 12px; color: var(--faint); background: var(--card-2); padding: 8px 12px; border-radius: 8px; overflow-wrap: anywhere; }
  .actions { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
  .toast { position: fixed; bottom: 24px; left: calc(50% + 114px); translate: -50% 0; background: var(--text); color: var(--bg); padding: 10px 18px; border-radius: 12px; font-weight: 550; z-index: 40; max-width: 70vw; overflow-wrap: anywhere; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
</style>
