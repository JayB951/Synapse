const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

function json(body: Record<string, unknown>, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

const allowedSections = new Set([
  "research_frontier", "art_of_the_day", "the_thinker", "battlefield",
  "fundamentals", "what_if", "world_explorer", "unsolved",
  "music_of_the_day", "monster_hunt", "vs", "captain_bridge", "closing",
  "agora",
]);

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return json({ error: "Nem támogatott metódus." }, 405);

  const githubToken = Deno.env.get("GITHUB_ACTIONS_TOKEN") || "";
  const repository = Deno.env.get("GITHUB_REPOSITORY") || "JayB951/Synapse";
  if (!githubToken) return json({ error: "Hiányzik a szerveroldali GitHub Actions token." }, 503);

  let payload: Record<string, unknown>;
  try {
    payload = await req.json();
  } catch {
    return json({ error: "Hibás kérésformátum." }, 400);
  }

  const editionDate = String(payload.edition_date || "").trim();
  const sectionCode = String(payload.section_code || "").trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(editionDate) || !allowedSections.has(sectionCode)) {
    return json({ error: "Érvénytelen kiadásdátum vagy rovat." }, 400);
  }

  const endpoint = `https://api.github.com/repos/${repository}/actions/workflows/world-shards-manual-section-recovery.yml/dispatches`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": `Bearer ${githubToken}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      ref: "main",
      inputs: { edition_date: editionDate, section_code: sectionCode },
    }),
  });

  if (!response.ok) {
    const detail = await response.text();
    console.error("Manual section recovery dispatch failed:", response.status, detail);
    return json({
      error: "A GitHub Actions nem fogadta el a rovat-helyreállítási feladatot.",
      githubStatus: response.status,
    }, 502);
  }

  return json({
    ok: true,
    editionDate,
    sectionCode,
    message: "A kiválasztott rovat önálló helyreállítási folyamata elindult.",
  }, 202);
});
