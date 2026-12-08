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

const AGORA_NOTES_BY_KEY: Record<string, string> = {
  agora_hungary: "MAGYAR AGORA",
  agora_world: "WORLD AGORA",
};

function isCompleted(row: Record<string, unknown>) {
  return row.processing_status === "completed" &&
    String(row.display_title || "").trim() &&
    String(row.display_summary || "").trim() &&
    String(row.display_body || "").trim() &&
    !!row.content_item_id;
}

/**
 * The edition builder persists the exact edition_schedule.py manifest in
 * shard_editions.metadata.edition_manifest. Edge Functions consume that
 * snapshot; they do not carry a second parity/count implementation.
 */
function missingLogicalSections(
  rows: Record<string, unknown>[],
  manifest: Record<string, unknown> | null,
) {
  const expectedCounts = manifest?.counts;
  const agoraCounts = manifest?.agora_counts;
  if (!expectedCounts || typeof expectedCounts !== "object" ||
      !agoraCounts || typeof agoraCounts !== "object") {
    throw new Error("A kiadásból hiányzik a kanonikus manifest-pillanatkép.");
  }

  const completed = rows.filter(isCompleted);
  const missing: Record<string, number> = {};
  for (const [section, rawExpected] of Object.entries(expectedCounts as Record<string, unknown>)) {
    const expected = Number(rawExpected);
    if (!Number.isInteger(expected) || expected < 0) {
      throw new Error("Érvénytelen rovatdarabszám a manifest-pillanatképben: " + section);
    }
    const actual = completed.filter(row =>
      row.section_code === section &&
      !(section === "research_frontier" &&
        Object.values(AGORA_NOTES_BY_KEY).includes(String(row.editor_note || "")))
    ).length;
    if (actual < expected) missing[section] = expected - actual;
  }

  const missingAgoraParts = Object.entries(agoraCounts as Record<string, unknown>)
    .filter(([key, rawExpected]) => {
      const expected = Number(rawExpected);
      const note = AGORA_NOTES_BY_KEY[key];
      if (!note || !Number.isInteger(expected) || expected < 0) {
        throw new Error("Érvénytelen AGORA-darabszám a manifest-pillanatképben: " + key);
      }
      const actual = completed.filter(row =>
        row.section_code === "research_frontier" && row.editor_note === note
      ).length;
      return actual < expected;
    });
  if (missingAgoraParts.length) {
    missing.agora = missingAgoraParts.reduce((total, [, count]) => total + Number(count), 0);
  }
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
      const missingSections = missingLogicalSections(rowsResponse.data || [], edition.metadata?.edition_manifest || null);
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
  if (!/^\d{4}-\d{2}-\d{2}$/.test(editionDate) || !sectionCode) {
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
    missingSections = missingLogicalSections(rowsResponse.data || [], edition.metadata?.edition_manifest || null);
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
