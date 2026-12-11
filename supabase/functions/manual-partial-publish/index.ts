import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type, x-client-info",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
};

function json(body: Record<string, unknown>, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

function budapestDate(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Budapest", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "GET" && req.method !== "POST") return json({ error: "Nem támogatott metódus." }, 405);

  const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
  const githubToken = Deno.env.get("GITHUB_ACTIONS_TOKEN") || "";
  const repository = Deno.env.get("GITHUB_REPOSITORY") || "JayB951/Synapse";
  const workflow = "world-shards-manual-partial-publish.yml";
  if (!supabaseUrl || !serviceKey) return json({ error: "A vészpublikálási szolgáltatás nincs konfigurálva." }, 503);

  const supabase = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const date = budapestDate();

  async function snapshot() {
    const { data: quota, error: quotaError } = await supabase
      .from("shard_ai_quota_status")
      .select("groq_exhausted,gemini_exhausted,cloudflare_exhausted,updated_at")
      .eq("edition_date", date).maybeSingle();
    if (quotaError) throw quotaError;

    const { data: edition, error: editionError } = await supabase
      .from("shard_editions")
      .select("id,status,title,metadata")
      .eq("edition_date", date).maybeSingle();
    if (editionError) throw editionError;

    let completedCount = 0;
    let missingAgora = ["MAGYAR AGORA", "WORLD AGORA"];
    const expectedCount = Number(edition?.metadata?.planned_item_count || 0);
    if (edition?.status === "draft") {
      const { data: rows, error: itemsError } = await supabase
        .from("shard_edition_items")
        .select("id,section_code,editor_note,position,processing_status,display_title,display_summary,display_body,content_item_id")
        .eq("edition_id", edition.id);
      if (itemsError) throw itemsError;
      const readyRows = (rows || []).filter(row =>
        row.processing_status === "completed" &&
        !!String(row.display_title || "").trim() &&
        !!String(row.display_summary || "").trim() &&
        !!String(row.display_body || "").trim() &&
        !!row.content_item_id
      );
      completedCount = readyRows.length;
      missingAgora = ["MAGYAR AGORA", "WORLD AGORA"].filter(note =>
        readyRows.filter(row => row.editor_note === note).length !== 1
      );
    }

    const providers = {
      groq: quota?.groq_exhausted === true,
      gemini: quota?.gemini_exhausted === true,
      cloudflare: quota?.cloudflare_exhausted === true,
    };
    const allExhausted = providers.groq && providers.gemini && providers.cloudflare;
    const { data: requestRow, error: requestError } = await supabase
      .from("shard_partial_publish_requests")
      .select("status,completed_count")
      .eq("edition_date", date).maybeSingle();
    if (requestError) throw requestError;

    const eligible = allExhausted && edition?.status === "draft" &&
      missingAgora.length === 0 &&
      expectedCount > 0 && completedCount > 0 && completedCount < expectedCount &&
      !["requested", "processing", "published"].includes(requestRow?.status || "");
    return {
      date, providers, allProvidersExhausted: allExhausted,
      completedCount, expectedCount, missingAgora,
      editionStatus: edition?.status || "missing",
      requestStatus: requestRow?.status || null,
      eligible,
    };
  }

  try {
    const state = await snapshot();
    if (req.method === "GET") return json(state);

    if (!state.eligible) {
      return json({
        ...state,
        error: !state.allProvidersExhausted
          ? "A kézi részleges publikálás csak mindhárom AI-szolgáltató kvótakimerülése után érhető el."
          : state.missingAgora.length
            ? "A kézi részleges publikálás csak a magyar és a nemzetközi AGORA elkészülte után érhető el."
            : "Nincs kézi vészpublikálásra alkalmas, még nem publikált részleges kiadás.",
      }, 409);
    }
    if (!githubToken) return json({ error: "Hiányzik a szerveroldali GitHub Actions token." }, 503);

    const { error: reserveError } = await supabase
      .from("shard_partial_publish_requests")
      .insert({
        edition_date: date, status: "requested",
        completed_count: state.completedCount, expected_count: state.expectedCount,
      });
    if (reserveError) {
      const { data: existing } = await supabase
        .from("shard_partial_publish_requests")
        .select("status")
        .eq("edition_date", date).maybeSingle();
      if (existing && ["requested", "processing", "published"].includes(existing.status)) {
        return json({ ok: true, alreadyRequested: true, ...state }, 202);
      }
      if (existing?.status === "failed") {
        await supabase.from("shard_partial_publish_requests").update({
          status: "requested", completed_count: state.completedCount, expected_count: state.expectedCount,
          error_message: null, requested_at: new Date().toISOString(),
        }).eq("edition_date", date);
      } else {
        return json({ error: "A kézi vészpublikálás zárolása nem sikerült." }, 500);
      }
    }

    const endpoint = `https://api.github.com/repos/${repository}/actions/workflows/${workflow}/dispatches`;
    const response = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Accept": "application/vnd.github+json",
        "Authorization": `Bearer ${githubToken}`,
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: { edition_date: date } }),
    });
    if (!response.ok) {
      const detail = await response.text();
      await supabase.from("shard_partial_publish_requests").update({
        status: "failed", error_message: detail.slice(0, 1000),
      }).eq("edition_date", date);
      console.error("Partial publish workflow dispatch failed:", response.status, detail);
      return json({ error: "A GitHub Actions nem fogadta el a kézi vészpublikálást.", githubStatus: response.status }, 502);
    }
    return json({
      ok: true, date, completedCount: state.completedCount, expectedCount: state.expectedCount,
      message: "A kézi részleges publikálási folyamat elindult. A már elkészült rovatokat nem generálja újra.",
    }, 202);
  } catch (error) {
    console.error("Manual partial publish error:", error);
    return json({ error: "A vészpublikálási állapot ellenőrzése sikertelen." }, 500);
  }
});
