import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

const SECTIONS = new Set([
  "agora_hungary","agora_world","research_frontier","art_of_the_day","what_if","vs",
  "music_of_the_day","world_explorer_places","world_explorer_life",
  "world_explorer_exoplanets","world_explorer_dinosaurs","the_thinker","fundamentals",
  "battlefield","unsolved","language_of_the_day","cisa_daily_challenge",
  "monster_hunt","captain_bridge","team_up","closing_comic","closing_joke",
]);

function json(body: Record<string, unknown>, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

async function dispatchWorkflow(token: string, repository: string, inputs: Record<string, string>) {
  const endpoint = `https://api.github.com/repos/${repository}/actions/workflows/world-shards-topic-studio.yml/dispatches`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: "main", inputs }),
  });
  if (!response.ok) {
    const detail = await response.text();
    console.error("Topic Studio workflow dispatch failed:", response.status, detail);
    throw new Error("A GitHub Actions nem fogadta el a kézi műveletet (HTTP " + response.status + ").");
  }
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return json({ error: "Nem támogatott metódus." }, 405);

  const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
  const githubToken = Deno.env.get("GITHUB_ACTIONS_TOKEN") || "";
  const repository = Deno.env.get("GITHUB_REPOSITORY") || "JayB951/Synapse";
  if (!supabaseUrl || !serviceKey || !githubToken) {
    return json({ error: "A Topic Studio szerveroldali kapcsolata még nincs teljesen konfigurálva." }, 503);
  }

  let payload: Record<string, unknown>;
  try { payload = await req.json(); }
  catch { return json({ error: "Hibás JSON kérés." }, 400); }

  const action = String(payload.action || "");
  const sectionCode = String(payload.section_code || "");
  if (!SECTIONS.has(sectionCode)) return json({ error: "Ismeretlen rovat." }, 400);

  const supabase = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });

  if (action === "create_topic") {
    const title = String(payload.title || "").trim().slice(0, 240);
    const summary = String(payload.summary || "").trim().slice(0, 5000);
    const sourceName = String(payload.source_name || "Kézi rögzítés").trim().slice(0, 160);
    const sourceUrl = String(payload.source_url || "").trim().slice(0, 1000);
    if (!title) return json({ error: "A téma címe kötelező." }, 400);
    if (sourceUrl && !/^https:\/\//i.test(sourceUrl)) return json({ error: "A forrás URL csak HTTPS lehet." }, 400);
    const dedupe = `manual:${sectionCode}:${crypto.randomUUID()}`;
    const { data, error } = await supabase.from("shard_topics").insert({
      section_code: sectionCode, title, summary, source_name: sourceName,
      source_url: sourceUrl || null, source_id: null, deduplication_key: dedupe,
      source_payload: { entered_manually: true },
      attribution: { source_name: sourceName, source_url: sourceUrl || null },
      topic_metadata: {}, status: "candidate",
    }).select("id,section_code,title,summary,status,source_name,source_url,collected_at").single();
    if (error) {
      console.error("Manual topic insert failed:", error);
      return json({ error: "A téma mentése nem sikerült." }, 500);
    }
    return json({ ok: true, topic: data }, 201);
  }

  if (action !== "collect_topics" && action !== "generate_article" && action !== "quality_check") {
    return json({ error: "Ismeretlen művelet." }, 400);
  }

  if (action === "collect_topics" && sectionCode !== "world_explorer_dinosaurs") {
    return json({
      error: "Ehhez a rovathoz még nincs bekötve automatikus forrásgyűjtő. Témát addig kézzel tudsz felvenni.",
      code: "COLLECTOR_NOT_CONFIGURED",
    }, 501);
  }

  const count = Number(payload.count ?? 5);
  if (action === "collect_topics" && (!Number.isInteger(count) || count < 1 || count > 10)) {
    return json({ error: "A dinoszauruszok száma 1 és 10 közötti egész szám lehet." }, 400);
  }

  let topicId: string | null = null;
  let articleId: string | null = null;
  if (action === "generate_article") {
    topicId = String(payload.topic_id || "").trim();
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(topicId)) {
      return json({ error: "Érvénytelen témaazonosító." }, 400);
    }
    const { data: topic, error } = await supabase.from("shard_topics")
      .select("id,section_code").eq("id", topicId).maybeSingle();
    if (error || !topic || topic.section_code !== sectionCode) {
      return json({ error: "A kiválasztott téma nem található ebben a rovatban." }, 404);
    }
  }

  if (action === "quality_check") {
    articleId = String(payload.article_id || "").trim();
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(articleId)) {
      return json({ error: "Érvénytelen cikkazonosító." }, 400);
    }
    const { data: article, error } = await supabase.from("shard_articles")
      .select("id,topic_id,section_code").eq("id", articleId).maybeSingle();
    if (error || !article || article.section_code !== sectionCode) {
      return json({ error: "A kiválasztott cikk nem található ebben a rovatban." }, 404);
    }
    topicId = article.topic_id;
  }

  const operationId = crypto.randomUUID();
  const { error: insertError } = await supabase.from("shard_content_operations").insert({
    id: operationId,
    operation_type: action,
    section_code: sectionCode,
    topic_id: topicId,
    article_id: articleId,
    status: "queued",
    idempotency_key: `topic-studio:${operationId}`,
    request_payload: { action, section_code: sectionCode, count: action === "collect_topics" ? count : undefined },
  });
  if (insertError) {
    console.error("Topic Studio operation insert failed:", insertError);
    return json({ error: "A művelet sorba állítása nem sikerült." }, 500);
  }

  try {
    await dispatchWorkflow(githubToken, repository, {
      operation_id: operationId,
      action,
      section_code: sectionCode,
      count: String(count),
      topic_id: topicId || "",
      article_id: articleId || "",
    });
  } catch (error) {
    await supabase.from("shard_content_operations").update({
      status: "failed", error_message: String(error).slice(0, 1000), completed_at: new Date().toISOString(),
    }).eq("id", operationId);
    return json({ error: error instanceof Error ? error.message : "A művelet indítása nem sikerült." }, 502);
  }

  return json({
    ok: true,
    operation_id: operationId,
    status: "queued",
    message: action === "collect_topics" ? "A témagyűjtés elindult." : (action === "quality_check" ? "A minőségellenőrzés elindult." : "A cikkgenerálás elindult."),
  }, 202);
});
