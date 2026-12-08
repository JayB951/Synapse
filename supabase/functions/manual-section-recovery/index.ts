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

function expectedCountsForDate(editionDate: string): Record<string, number> {
  const day = Number(editionDate.slice(8, 10));
  const counts: Record<string, number> = {
    research_frontier: 3, art_of_the_day: 1, what_if: 1, vs: 1,
    music_of_the_day: 1, world_explorer: 1, language_of_the_day: 1,
    cisa_daily_challenge: 1, closing: 1,
  };
  if (day % 2 === 0) {
    counts.the_thinker = 1; counts.unsolved = 1; counts.captain_bridge = 1;
  } else {
    counts.fundamentals = 1; counts.battlefield = 1; counts.monster_hunt = 1;
  }
  return counts;
}

function allowedSectionsForDate(editionDate: string) {
  return new Set([...Object.keys(expectedCountsForDate(editionDate)), "agora"]);
}

function missingLogicalSections(rows: Record<string, unknown>[], editionDate: string) {
  const expectedCounts = expectedCountsForDate(editionDate);
  const completed = rows.filter(row =>
    row.processing_status === "completed" &&
    String(row.display_title || "").trim() &&
    String(row.display_summary || "").trim() &&
    String(row.display_body || "").trim() &&
    !!row.content_item_id
  );
  const missing: Record<string, number> = {};
  const count = (section: string) => completed.filter(row => row.section_code === section).length;
  for (const [section, expected] of Object.entries(expectedCounts)) {
    if (section === "research_frontier") {
      const papers = completed.filter(row => row.section_code === section &&
        !["MAGYAR AGORA", "WORLD AGORA"].includes(String(row.editor_note || ""))).length;
      if (papers < expected) missing.research_frontier = expected - papers;
    } else if (count(section) < expected) {
      missing[section] = expected - count(section);
    }
  }
  const agoraNotes = completed.filter(row => row.section_code === "research_frontier" &&
    ["MAGYAR AGORA", "WORLD AGORA"].includes(String(row.editor_note || "")));
  const missingAgoraParts = ["MAGYAR AGORA", "WORLD AGORA"].filter(note =>
    agoraNotes.filter(row => row.editor_note === note).length !== 1);
  if (missingAgoraParts.length) missing.agora = missingAgoraParts.length;
  return missing;
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "GET" && req.method !== "POST") return json({ error: "Nem támogatott metódus." }, 405);

  const supabaseUrl = Deno.env.get("SUPABASE_URL") || "";
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY") || "";
  const githubToken = Deno.env.get("GITHUB_ACTIONS_TOKEN") || "";
  const repository = Deno.env.get("GITHUB_REPOSITORY") || "JayB951/Synapse";
  if (!supabaseUrl || !serviceKey) return json({ error: "A rovat-helyreállítási szolgáltatás nincs konfigurálva." }, 503);

  const supabase = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false },
  });

  if (req.method === "GET") {
    try {
      const date = budapestDate();
      const editionResponse = await supabase
        .from("shard_editions")
        .select("id,edition_date,title,status,metadata")
        .eq("edition_date", date)
        .in("status", ["draft", "published"])
        .maybeSingle();
      if (editionResponse.error) throw editionResponse.error;
      const edition = editionResponse.data;
      if (!edition) return json({ editionDate: date, editionStatus: "missing", missingSections: {} });

      if (edition.status === "published") {
        const metadata = edition.metadata && typeof edition.metadata === "object" ? edition.metadata : {};
        return json({
          editionDate: date,
          editionStatus: "published",
          missingSections: metadata.missing_sections || {},
        });
      }

      const rowsResponse = await supabase
        .from("shard_edition_items")
        .select("content_item_id,section_code,editor_note,processing_status,display_title,display_summary,display_body")
        .eq("edition_id", edition.id);
      if (rowsResponse.error) throw rowsResponse.error;
      const missingSections = missingLogicalSections(rowsResponse.data || [], date);
      return json({
        editionDate: date,
        editionStatus: "draft",
        missingSections,
        failedSectionCount: Object.keys(missingSections).length,
      });
    } catch (error) {
      console.error("Manual section recovery status error:", error);
      return json({ error: "A napi rovat-helyreállítási állapot nem olvasható." }, 500);
    }
  }

  if (!githubToken) return json({ error: "Hiányzik a szerveroldali GitHub Actions token." }, 503);
  let payload: Record<string, unknown>;
  try {
    payload = await req.json();
  } catch {
    return json({ error: "Hibás kérésformátum." }, 400);
  }

  const editionDate = String(payload.edition_date || "").trim();
  const sectionCode = String(payload.section_code || "").trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(editionDate) || !allowedSectionsForDate(editionDate).has(sectionCode)) {
    return json({ error: "Érvénytelen kiadásdátum vagy rovat." }, 400);
  }

  if (editionDate !== budapestDate()) {
    return json({ error: "Csak a mai budapesti kiadás rovatai állíthatók helyre." }, 400);
  }

  const editionResponse = await supabase
    .from("shard_editions")
    .select("id,status,metadata")
    .eq("edition_date", editionDate)
    .in("status", ["draft", "published"])
    .maybeSingle();
  if (editionResponse.error) {
    console.error("Manual section recovery edition lookup failed:", editionResponse.error);
    return json({ error: "A napi kiadás nem olvasható." }, 500);
  }
  const edition = editionResponse.data;
  if (!edition) return json({ error: "A mai kiadás nem található." }, 404);

  let missingSections: Record<string, number>;
  if (edition.status === "published") {
    const metadata = edition.metadata && typeof edition.metadata === "object" ? edition.metadata : {};
    missingSections = (metadata.missing_sections || {}) as Record<string, number>;
  } else {
    const rowsResponse = await supabase
      .from("shard_edition_items")
      .select("content_item_id,section_code,editor_note,processing_status,display_title,display_summary,display_body")
      .eq("edition_id", edition.id);
    if (rowsResponse.error) {
      console.error("Manual section recovery item lookup failed:", rowsResponse.error);
      return json({ error: "A napi rovatok állapota nem olvasható." }, 500);
    }
    missingSections = missingLogicalSections(rowsResponse.data || [], editionDate);
  }
  if (!Object.prototype.hasOwnProperty.call(missingSections, sectionCode)) {
    return json({ error: "Ez a rovat jelenleg nem szerepel a hibás vagy hiányzó rovatok között." }, 409);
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
