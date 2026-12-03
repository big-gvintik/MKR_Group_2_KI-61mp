<script lang="ts">
  /** Двостороння схема «хто → з ким» за останніми з'єднаннями. */
  import { num, plural } from "../lib/format";
  import { store } from "../lib/store.svelte";
  import type { Verdict } from "../lib/logic";

  const SIDE = 10;
  const RANK: Record<Verdict, number> = { normal: 0, suspicious: 1, threat: 2 };
  const ROW = 46, W = 900, LEFT = 250, RIGHT = 650;

  interface Link { src: string; dst: string; n: number; verdict: Verdict }
  let hover = $state<string | null>(null);

  const graph = $derived.by(() => {
    const links = new Map<string, Link>();
    for (const f of store.flows) {
      const key = `${f.src}|${f.dst}`;
      const v = store.verdictOf(f);
      const l = links.get(key);
      if (!l) links.set(key, { src: f.src, dst: f.dst, n: 1, verdict: v });
      else {
        l.n++;
        if (RANK[v] > RANK[l.verdict]) l.verdict = v;
      }
    }
    // загрози важливіші за кількість
    const weight = (l: Link) => RANK[l.verdict] * 1e6 + l.n;
    const top = (side: "src" | "dst") => {
      const w = new Map<string, number>();
      for (const l of links.values()) w.set(l[side], Math.max(w.get(l[side]) ?? 0, weight(l)));
      return [...w].sort((a, b) => b[1] - a[1]).slice(0, SIDE).map((x) => x[0]);
    };
    const candidates = { src: top("src"), dst: top("dst") };
    const shown = [...links.values()].filter((l) => candidates.src.includes(l.src) && candidates.dst.includes(l.dst)).sort((a, b) => RANK[a.verdict] - RANK[b.verdict]);
    const left = candidates.src.filter((ip) => shown.some((l) => l.src === ip));
    const right = candidates.dst.filter((ip) => shown.some((l) => l.dst === ip));
    const height = Math.max(left.length, right.length) * ROW;
    const y = (list: string[], ip: string) => (height - list.length * ROW) / 2 + list.indexOf(ip) * ROW + ROW / 2;
    const worst = (side: "src" | "dst", ip: string) =>
      shown.filter((l) => l[side] === ip).reduce<Verdict>((a, l) => (RANK[l.verdict] > RANK[a] ? l.verdict : a), "normal");
    return {
      height,
      total: links.size,
      links: shown.map((l) => ({ ...l, y1: y(left, l.src), y2: y(right, l.dst), w: Math.min(9, 1.5 + Math.log2(l.n)) })),
      left: left.map((ip) => ({ ip, y: y(left, ip), v: worst("src", ip) })),
      right: right.map((ip) => ({ ip, y: y(right, ip), v: worst("dst", ip) })),
    };
  });
  const short = (ip: string) => (ip.length > 26 ? `${ip.slice(0, 13)}…${ip.slice(-10)}` : ip);
  const touched = (l: Link) => !hover || l.src === hover || l.dst === hover;
</script>

<div class="page">
  <div class="head">
    <div><h1>Карта</h1><p class="sub">Хто з ким обмінюється даними. Товща лінія – більше з'єднань, червона – загроза. Наведіть на адресу, щоб виділити її зв'язки.</p></div>
    {#if graph.total}<span class="sub num">Показано {num(graph.links.length)} із {num(graph.total)} {plural(graph.total, "зв'язку", "зв'язків", "зв'язків")}</span>{/if}
  </div>
  <div class="card">
    {#if graph.links.length}
      <div class="cols"><span>Звідки</span><span>Куди</span></div>
      <svg viewBox="0 0 {W} {graph.height}" role="img" aria-label="Схема зв'язків між адресами">
        {#each graph.links as l (l.src + l.dst)}
          <path class={l.verdict} class:off={!touched(l)} d="M{LEFT} {l.y1} C{W / 2} {l.y1} {W / 2} {l.y2} {RIGHT} {l.y2}" stroke-width={l.w}>
            <title>{l.src} → {l.dst}: {num(l.n)}</title>
          </path>
        {/each}
        {#each [{ list: graph.left, x: LEFT, a: "end", dx: -16 }, { list: graph.right, x: RIGHT, a: "start", dx: 16 }] as side (side.a)}
          {#each side.list as node (node.ip)}
            <g role="presentation" onmouseenter={() => (hover = node.ip)} onmouseleave={() => (hover = null)}>
              <rect x={side.a === "end" ? 0 : RIGHT - 10} y={node.y - ROW / 2} width={LEFT + 10} height={ROW} fill="transparent" />
              <circle class={node.v} cx={side.x} cy={node.y} r="7" />
              <text x={side.x + side.dx} y={node.y + 5} text-anchor={side.a as "start" | "end"} class:hot={hover === node.ip}>{short(node.ip)}<title>{node.ip}</title></text>
            </g>
          {/each}
        {/each}
      </svg>
    {:else}
      <div class="empty"><b>Карта порожня</b>Вона заповниться, коли з'являться з'єднання.</div>
    {/if}
  </div>
</div>

<style>
  .cols { display: flex; justify-content: space-between; color: var(--faint); font-size: 13px; padding: 0 4px 8px; max-width: 1000px; margin: 0 auto; }
  svg { width: 100%; max-width: 1000px; display: block; margin: 0 auto; }
  path { fill: none; stroke-linecap: round; opacity: 0.45; transition: opacity 0.15s; }
  path.off { opacity: 0.06; }
  path.normal { stroke: var(--safe); opacity: 0.3; }
  path.normal.off { opacity: 0.05; }
  path.suspicious { stroke: var(--warn); }
  path.threat { stroke: var(--danger); opacity: 0.8; }
  path.threat.off { opacity: 0.1; }
  circle { stroke: var(--card); stroke-width: 3; }
  circle.normal { fill: var(--safe); }
  circle.suspicious { fill: var(--warn); }
  circle.threat { fill: var(--danger); }
  text { fill: var(--text); font-size: 14px; font-variant-numeric: tabular-nums; }
  text.hot { font-weight: 650; }
</style>
