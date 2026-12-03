<script lang="ts">
  import type { Verdict } from "./logic";

  let { verdict, text }: { verdict: Verdict; text?: string } = $props();
  const NAMES: Record<Verdict, string> = { normal: "Норма", suspicious: "Підозріле", threat: "Загроза" };
</script>

<span class="tag {verdict}">{NAMES[verdict]}{text ? ` · ${text}` : ""}</span>
