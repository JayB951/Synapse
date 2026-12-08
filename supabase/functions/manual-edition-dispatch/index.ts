import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

function json(body: Record<string, unknown>, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

function budapestDate(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Budapest",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return json({ error: "Nem támogatott metódus." }, 405);

  const githubToken = Deno.env.get("GITHUB_ACTIONS_TOKEN") || "";
  const repository = Deno.env.get("GITHUB_REPOSITORY") || "JayB951/Synapse";
  const workflow = Deno.env.get("GITHUB_WORKFLOW_FILE") || "world-shards-daily.yml";
  const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";

  if (!githubToken || !supabaseUrl || !serviceKey) {
    return json({
      error: "A kézi indítás még nincs teljesen konfigurálva. Hiányzik a szerveroldali GitHub Actions token.",
      code: "MANUAL_DISPATCH_NOT_CONFIGURED",
    }, 503);
  }

  const supabase = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
  const date = budapestDate();

  // One manual dispatch per Budapest calendar day. The primary key makes this
  // atomic across browsers and prevents repeated public requests from queuing runs.
  const { data: reservation, error: reserveError } = await supabase
    .from("shard_manual_dispatches")
    .insert({ dispatch_date: date, status: "dispatched" })
    .select("dispatch_date")
    .maybeSingle();

  if (reserveError || !reservation) {
    const { data: existing } = await supabase
      .from("shard_manual_dispatches")
      .select("status")
      .eq("dispatch_date", date)
      .maybeSingle();
    if (existing?.status === "dispatched") {
      return json({ ok: true, alreadyRequested: true, date, message: "A mai kézi indítás már el lett küldve." });
    }
    return json({ error: "A mai kézi indítás zárolása nem sikerült.", detail: reserveError?.message }, 500);
  }

  const endpoint = `https://api.github.com/repos/${repository}/actions/workflows/${workflow}/dispatches`;
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Accept": "application/vnd.github+json",
        "Authorization": `Bearer ${githubToken}`,
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main" }),
    });

    if (!response.ok) {
      const detail = await response.text();
      await supabase.from("shard_manual_dispatches").delete().eq("dispatch_date", date);
      console.error("GitHub workflow dispatch failed:", response.status, detail);
      return json({ error: "A GitHub Actions nem fogadta el a kézi indítást.", githubStatus: response.status }, 502);
    }

    return json({
      ok: true,
      date,
      message: "A mai kiadás teljes napi folyamata elindult a GitHub Actions rendszerében.",
    }, 202);
  } catch (error) {
    await supabase.from("shard_manual_dispatches").delete().eq("dispatch_date", date);
    console.error("Manual dispatch request failed:", error);
    return json({ error: "Nem sikerült elérni a GitHub Actions szolgáltatást." }, 502);
  }
});
