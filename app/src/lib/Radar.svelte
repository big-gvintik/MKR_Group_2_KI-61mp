<script lang="ts">
  /** Анімація: кожна точка – з'єднання, що летить до центру. Колір показує вердикт. */
  import { store } from "./store.svelte";
  import type { Flow } from "./types";
  import type { Verdict } from "./logic";

  interface Dot { angle: number; bend: number; born: number; life: number; verdict: Verdict }
  const MAX_DOTS = 160;
  const COLORS: Record<Verdict, string> = { normal: "--safe", suspicious: "--warn", threat: "--danger" };
  const RANK: Record<Verdict, number> = { threat: 0, suspicious: 1, normal: 2 };

  let canvas: HTMLCanvasElement;
  let dots: Dot[] = [];
  let hit = 0; // момент останнього влучання загрози

  /** Одна адреса завжди прилітає з одного боку. */
  function angleOf(ip: string): number {
    let h = 2166136261;
    for (const c of ip) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
    return ((h >>> 0) / 2 ** 32) * Math.PI * 2;
  }

  function spawn(flows: Flow[]) {
    const now = performance.now();
    const items = flows.map((f) => ({ f, v: store.verdictOf(f) })).sort((a, b) => RANK[a.v] - RANK[b.v]).slice(0, 24);
    for (const { f, v } of items) {
      dots.push({ angle: angleOf(f.src) + (Math.random() - 0.5) * 0.3, bend: (Math.random() - 0.5) * 0.9, born: now + Math.random() * 250, life: 1300 + Math.random() * 700, verdict: v });
    }
    if (dots.length > MAX_DOTS) dots = dots.slice(-MAX_DOTS);
  }

  $effect(() => spawn(store.fresh));

  $effect(() => {
    const ctx = canvas.getContext("2d")!;
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, frame = 0;
    const resize = new ResizeObserver(() => {
      const k = devicePixelRatio;
      w = canvas.clientWidth;
      h = canvas.clientHeight;
      canvas.width = w * k;
      canvas.height = h * k;
      ctx.setTransform(k, 0, 0, k, 0, 0);
    });
    resize.observe(canvas);

    const draw = (now: number) => {
      frame = requestAnimationFrame(draw);
      if (w < 40 || h < 40) return;
      const css = getComputedStyle(document.documentElement);
      const color = (v: string) => css.getPropertyValue(v).trim();
      const danger = store.status === "danger", warn = store.status === "warn";
      const main = store.status === "idle" ? color("--faint") : color(danger ? "--danger" : warn ? "--warn" : "--safe");
      const cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 - 8, core = R * 0.3;
      ctx.clearRect(0, 0, w, h);

      const glow = ctx.createRadialGradient(cx, cy, core * 0.5, cx, cy, R);
      glow.addColorStop(0, `${main}38`);
      glow.addColorStop(1, `${main}00`);
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, w, h);
      ctx.lineWidth = 1;
      for (let i = 1; i <= 3; i++) {
        ctx.strokeStyle = main;
        ctx.globalAlpha = 0.22 - i * 0.05;
        ctx.beginPath();
        ctx.arc(cx, cy, core + ((R - core) * i) / 3, 0, 7);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      dots = dots.filter((d) => now - d.born < d.life);
      for (const d of dots) {
        const t = (now - d.born) / d.life;
        if (t < 0) continue;
        const at = (q: number) => {
          const r = R - (R - core) * q * q, a = d.angle + d.bend * (1 - q);
          return [cx + Math.cos(a) * r, cy + Math.sin(a) * r] as const;
        };
        const threat = d.verdict === "threat";
        if (threat && t > 0.96) hit = now;
        const [x, y] = at(t);
        const [tx, ty] = at(Math.max(0, t - 0.09));
        ctx.strokeStyle = ctx.fillStyle = color(COLORS[d.verdict]);
        ctx.globalAlpha = Math.min(1, t * 5) * 0.4;
        ctx.lineWidth = threat ? 2.5 : 1.5;
        ctx.beginPath();
        ctx.moveTo(tx, ty);
        ctx.lineTo(x, y);
        ctx.stroke();
        ctx.globalAlpha = Math.min(1, t * 5);
        ctx.beginPath();
        ctx.arc(x, y, threat ? 4 : 2.6, 0, 7);
        ctx.fill();
      }
      ctx.globalAlpha = 1;

      const wave = (now - hit) / 700;
      if (wave < 1) {
        ctx.strokeStyle = color("--danger");
        ctx.globalAlpha = 1 - wave;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.arc(cx, cy, core + wave * R * 0.25, 0, 7);
        ctx.stroke();
        ctx.globalAlpha = 1;
      }
      const breathe = still ? 0 : Math.sin(now / 900) * 2;
      ctx.fillStyle = color("--card");
      ctx.strokeStyle = main;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.arc(cx, cy, core + breathe, 0, 7);
      ctx.fill();
      ctx.stroke();

      const s = core * 0.95;
      ctx.save();
      ctx.translate(cx - s / 2, cy - s / 2);
      ctx.scale(s / 24, s / 24);
      ctx.lineWidth = 1.5;
      ctx.lineCap = ctx.lineJoin = "round";
      ctx.stroke(new Path2D("M12 3l8 3v6c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V6z"));
      ctx.stroke(new Path2D(danger || warn ? "M12 8.5v4.5M12 16v.2" : store.status === "idle" ? "M9 12h6" : "M8.5 12l2.5 2.5 4.5-5"));
      ctx.restore();
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      resize.disconnect();
    };
  });
</script>

<canvas bind:this={canvas} aria-hidden="true"></canvas>

<style>
  canvas { width: 100%; height: 100%; display: block; }
</style>
