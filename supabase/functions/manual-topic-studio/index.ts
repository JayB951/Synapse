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

async function dispatchWorkflow(token: string, repository: string, inputs: Record<string, string>, workflowRef: string) {
  const endpoint = `https://api.github.com/repos/${repository}/actions/workflows/world-shards-topic-studio.yml/dispatches`;
  const response = await fetch(endpoint, {
    method: "POST",
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: workflowRef, inputs }),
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
  const workflowRef = Deno.env.get("GITHUB_WORKFLOW_REF") || "main";
  if (!supabaseUrl || !serviceKey) {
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

  async function recordAudit(operationType: string, articleId: string, topicId: string) {
    const operationId = crypto.randomUUID();
    const { error } = await supabase.from("shard_content_operations").insert({
      id: operationId, operation_type: operationType, section_code: sectionCode,
      topic_id: topicId, article_id: articleId, status: "succeeded",
      idempotency_key: `topic-studio:${operationId}`,
      request_payload: { action: operationType, section_code: sectionCode },
      result_payload: { article_id: articleId },
      started_at: new Date().toISOString(), completed_at: new Date().toISOString(),
    });
    if (error) console.error("Topic Studio audit insert failed:", error);
  }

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

  if (action === "quota_status") {
    if (!githubToken) return json({ error: "A napi kvóták lekérdezéséhez hiányzik a GitHub token." }, 503);
    const variablesResponse = await fetch(`https://api.github.com/repos/${repository}/actions/variables?per_page=100`, {
      headers: { "Accept":"application/vnd.github+json", "Authorization":`Bearer ${githubToken}`,
        "X-GitHub-Api-Version":"2022-11-28" },
    });
    if (!variablesResponse.ok) return json({ error:"A repository kvótabeállításai nem olvashatók." },503);
    const variablePayload = await variablesResponse.json();
    const variables = new Map((variablePayload.variables || []).map((item: {name:string,value:string}) => [item.name,item.value]));
    const numberVar = (name:string, fallback:number) => {
      const raw=String(variables.get(name) ?? "").trim();
      if (!raw) return fallback;
      const parsed=Number(raw);
      return Number.isFinite(parsed) ? parsed : Number.NaN;
    };
    const budgets = {
      gemini:numberVar("WS_GEMINI_DAILY_TOKEN_BUDGET",0),
      cloudflare:numberVar("WS_CLOUDFLARE_DAILY_TOKEN_BUDGET",0),
      groq:numberVar("WS_GROQ_DAILY_TOKEN_BUDGET",0),
    };
    const agoraShare=numberVar("WS_AGORA_DAILY_TOKEN_SHARE",0.35);
    const researchShare=numberVar("WS_RESEARCH_DAILY_TOKEN_SHARE",0.25);
    const agoraFloor=numberVar("WS_AGORA_PROTECTED_FLOOR_SHARE",0.15);
    const researchFloor=numberVar("WS_RESEARCH_PROTECTED_FLOOR_SHARE",0.08);
    const unknownReserve=numberVar("WS_UNKNOWN_USAGE_TOKEN_RESERVE",1500);
    if (!Object.values(budgets).every((value)=>Number.isInteger(value) && value>=0) ||
        !Number.isInteger(unknownReserve) || unknownReserve<0 ||
        ![agoraShare,researchShare,agoraFloor,researchFloor].every((value)=>Number.isFinite(value) && value>=0 && value<1) ||
        agoraShare+researchShare>=1 || agoraFloor+researchFloor>=1) {
      return json({error:"Érvénytelen dinamikus tokenkeret-beállítás."},500);
    }
    const localDate=new Intl.DateTimeFormat("en-CA",{timeZone:"Europe/Budapest",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
    const {data:usageRows,error:usageError}=await supabase.from("shard_ai_usage_daily_summary")
      .select("provider,section_code,total_tokens,unknown_usage_calls").eq("edition_date",localDate);
    if (usageError) return json({error:"A napi AI-tokenfelhasználás nem olvasható."},503);
    const bucket=sectionCode.startsWith("agora_") ? "agora" : (sectionCode==="research_frontier" ? "research" : "general");
    const providers=["gemini","cloudflare","groq"].map((provider)=>{
      const budget=budgets[provider as keyof typeof budgets];
      const rows=(usageRows || []).filter((row)=>row.provider===provider);
      const reserveUsage=rows.reduce((sum,row)=>sum+Number(row.unknown_usage_calls || 0)*unknownReserve,0);
      const tokens=(row:any)=>Number(row.total_tokens || 0)+Number(row.unknown_usage_calls || 0)*unknownReserve;
      const agoraUsed=rows.filter((row)=>String(row.section_code).startsWith("agora_")).reduce((sum,row)=>sum+tokens(row),0);
      const researchUsed=rows.filter((row)=>row.section_code==="research_frontier").reduce((sum,row)=>sum+tokens(row),0);
      const generalUsed=rows.filter((row)=>!String(row.section_code).startsWith("agora_") && row.section_code!=="research_frontier").reduce((sum,row)=>sum+tokens(row),0);
      const totalUsed=agoraUsed+researchUsed+generalUsed;
      const bucketUsed=bucket==="agora" ? agoraUsed : (bucket==="research" ? researchUsed : generalUsed);
      const share=bucket==="agora" ? agoraShare : (bucket==="research" ? researchShare : 1-agoraShare-researchShare);
      const totalRemaining=budget>0 ? Math.max(0,budget-totalUsed) : 0;
      const baseRemaining=budget>0 ? Math.max(0,Math.floor(budget*share)-bucketUsed) : 0;
      const agoraFloorRemaining=budget>0 ? Math.max(0,Math.floor(budget*agoraFloor)-agoraUsed) : 0;
      const researchFloorRemaining=budget>0 ? Math.max(0,Math.floor(budget*researchFloor)-researchUsed) : 0;
      const protectedRemaining=bucket==="agora" ? 0 : (bucket==="research" ? agoraFloorRemaining : agoraFloorRemaining+researchFloorRemaining);
      const remaining=budget>0 ? Math.min(totalRemaining,Math.max(baseRemaining,totalRemaining-protectedRemaining)) : null;
      return {provider,budget:budget>0?budget:null,section_budget:budget>0?totalUsed+(remaining ?? 0):null,
        share,used:totalUsed,bucket_used:bucketUsed,total_remaining:totalRemaining,
        protected_reserve_remaining:protectedRemaining,remaining,configured:budget>0,
        unknown_usage_reserve:unknownReserve,reserve_usage:reserveUsage};
    });
    return json({ok:true,edition_date:localDate,section_code:sectionCode,bucket,providers});
  }

  const lifecycleActions = new Set(["revise_article","approve_article","reject_article","publish_article"]);
  if (lifecycleActions.has(action)) {
    const articleId = String(payload.article_id || "").trim();
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(articleId)) {
      return json({ error: "Érvénytelen cikkazonosító." }, 400);
    }
    const { data: current, error: lookupError } = await supabase.from("shard_articles")
      .select("*").eq("id", articleId).eq("section_code", sectionCode).maybeSingle();
    if (lookupError || !current) return json({ error: "A cikk nem található ebben a rovatban." }, 404);

    if (action === "revise_article") {
      const title = String(payload.title || "").trim().slice(0,240);
      const summary = String(payload.summary || "").trim().slice(0,5000);
      const body = String(payload.body || "").trim().slice(0,30000);
      if (!title || !summary || !body) return json({ error: "A cím, összefoglaló és cikk törzse kötelező." }, 400);
      const { data: latest, error: versionError } = await supabase.from("shard_articles")
        .select("version").eq("topic_id", current.topic_id).order("version", { ascending: false }).limit(1);
      if (versionError) return json({ error: "A cikkverzió lekérdezése nem sikerült." }, 500);
      const version = Number(latest?.[0]?.version || current.version) + 1;
      const { data: revised, error: reviseError } = await supabase.from("shard_articles").insert({
        topic_id: current.topic_id, section_code: sectionCode, version, title, summary, body,
        image_url: current.image_url, source_attribution: current.source_attribution || {},
        provider: "manual_edit", model: null, generation_operation_id: null,
        quality_status: "pending", quality_report: { status: "pending", note: "Emberi szerkesztés; a minőségkaput újra kell futtatni." },
        human_review_status: "pending", status: "draft",
      }).select("id,topic_id,section_code,version,title,summary,body,image_url,quality_status,human_review_status,status,created_at").single();
      if (reviseError || !revised) {
        console.error("Topic Studio revision failed:", reviseError);
        return json({ error: "Az új cikkverzió mentése nem sikerült." }, 500);
      }
      await recordAudit(action, revised.id, current.topic_id);
      return json({ ok: true, article: revised, message: "Az új cikkverzió elmentve; a minőségellenőrzést újra kell futtatni." }, 201);
    }

    if (action === "approve_article") {
      if (current.status !== "ready_for_review" || !["passed","needs_review"].includes(current.quality_status)) {
        return json({ error: "Csak lefuttatott minőségkapun átesett, szerkesztői ellenőrzésre váró cikk hagyható jóvá." }, 409);
      }
      const note = String(payload.review_note || "").trim().slice(0,1000);
      const now = new Date().toISOString();
      const { error } = await supabase.from("shard_articles").update({
        status: "approved", human_review_status: "approved", human_reviewed_at: now,
        human_review_note: note || null, updated_at: now,
      }).eq("id", articleId);
      if (error) return json({ error: "A cikk jóváhagyása nem sikerült." }, 500);
      await recordAudit(action, articleId, current.topic_id);
      return json({ ok: true, status: "approved", message: "A cikk szerkesztőileg jóváhagyva." });
    }

    if (action === "reject_article") {
      if (current.status !== "ready_for_review") {
        return json({ error: "Elutasítani csak ellenőrzésre váró cikket lehet." }, 409);
      }
      const note = String(payload.review_note || "").trim().slice(0,1000);
      const now = new Date().toISOString();
      const { error } = await supabase.from("shard_articles").update({
        status: "draft", human_review_status: "rejected", human_reviewed_at: now,
        human_review_note: note || null, updated_at: now,
      }).eq("id", articleId);
      if (error) return json({ error: "A cikk elutasítását nem sikerült menteni." }, 500);
      await recordAudit(action, articleId, current.topic_id);
      return json({ ok: true, status: "draft", message: "A cikk elutasítva; szerkeszthető vagy újragenerálható." });
    }

    if (action === "publish_article") {
      if (current.status !== "approved" || current.human_review_status !== "approved") {
        return json({ error: "Publikálni csak ember által jóváhagyott cikket lehet." }, 409);
      }
      const now = new Date().toISOString();
      const { error } = await supabase.from("shard_articles").update({
        status: "published", published_at: now, updated_at: now,
      }).eq("id", articleId);
      if (error) return json({ error: "A cikk publikálási állapotát nem sikerült menteni." }, 500);
      await recordAudit(action, articleId, current.topic_id);
      return json({ ok: true, status: "published", message: "A cikk publikáltnak jelölve a Topic Studio tartalomtárában." });
    }
  }

  if (action !== "collect_topics" && action !== "generate_article" && action !== "quality_check") {
    return json({ error: "Ismeretlen művelet." }, 400);
  }

  const count = Number(payload.count ?? 5);
  if (action === "collect_topics" && (!Number.isInteger(count) || count < 1 || count > 10)) {
    return json({ error: "A témák száma 1 és 10 közötti egész szám lehet." }, 400);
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

  if (!githubToken) {
    await supabase.from("shard_content_operations").update({
      status: "failed", error_message: "A GitHub Actions token nincs konfigurálva.", completed_at: new Date().toISOString(),
    }).eq("id", operationId);
    return json({ error: "A GitHub Actions token nincs konfigurálva." }, 503);
  }

  try {
    await dispatchWorkflow(githubToken, repository, {
      operation_id: operationId,
      action,
      section_code: sectionCode,
      count: String(count),
      topic_id: topicId || "",
      article_id: articleId || "",
    }, workflowRef);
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
    message: action === "collect_topics" ? "A rovat témagyűjtése elindult." : (action === "quality_check" ? "A minőségellenőrzés elindult." : "A cikkgenerálás elindult."),
  }, 202);
});
