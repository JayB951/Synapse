const sections = [
  ["01","research_frontier","RESEARCH FRONTIER","A tudomány legfrissebb felismerései"],
  ["02","art_of_the_day","ART OF THE DAY","Egy alkotás, amely megérdemli a figyelmet"],
  ["03","the_thinker","THE THINKER","Eszmék és gondolatok a világról"],
  ["04","fundamentals","FUNDAMENTALS – ALAPOK","A világ működésének alapjai"],
  ["05","battlefield","BATTLEFIELD","Konfliktusok, stratégiák, történelem"],
  ["06","what_if","WHAT IF – MI LETT VOLNA, HA?","Népszerű filmek alternatív történetei"],
  ["07","world_explorer","WORLD EXPLORER","Naponta egy úti cél, élőlény vagy exobolygó"],
  ["08","language_of_the_day","LANGUAGE OF THE DAY","Nyelvészeti felfedezés három alkotott és történeti nyelvi világból"],
  ["09","cisa_daily_challenge","CISA DAILY CHALLENGE","Napi IT audit szituáció és vizsgaszintű döntés"],
  ["10","unsolved","UNSOLVED","Nyitott kérdések és megfejtetlen rejtélyek"],
  ["11","music_of_the_day","MUSIC OF THE DAY","Önálló zenei ajánló és felfedezés"],
  ["12","monster_hunt","NAPI SZÖRNYVADÁSZAT","Válassz kasztot, dobj egyet, és próbáld legyőzni a mai szörnyet"],
  ["13","vs","VS.","Két ismert karakter, kiegyensúlyozott összecsapás – győztes nélkül"],
  ["14","captain_bridge","KAPITÁNY A HÍDON","Nehéz döntés egy sci-fi parancsnoki székéből"],
  ["15","team_up","TEAM UP","Öt karakter, tíz zseton, egy univerzumot fenyegető küldetés"],
  ["16","closing","CLOSING","Egy könnyedebb lezárás: képregény vagy vicc"],
  ["17","editorial_oracle","SZERKESZTŐI JÓSDA","A Bika napi horoszkópja INTJ-szerkesztői hangon"]
];

const feed = document.querySelector("#article-feed");
const agoraFeed = document.querySelector("#agora-feed");
const sectionNav = document.querySelector("#section-nav");


const statusTitle = document.querySelector("#edition-status-title");
const statusText = document.querySelector("#edition-status-text");
const statusCode = document.querySelector("#edition-status-code");
const manualDispatchButton = document.querySelector("#manual-dispatch-button");
const manualPartialPublishButton = document.querySelector("#manual-partial-publish-button");
const draftRecoveryPanel = document.querySelector("#draft-recovery-panel");
const draftRecoveryList = document.querySelector("#draft-recovery-list");
const dateNode = document.querySelector("#edition-date");
const headerDate = document.querySelector("#header-date");
const yearNode = document.querySelector("#year");
const countNode = document.querySelector("#edition-count");
const reader = document.querySelector("#article-reader");
const readerTitle = document.querySelector("#reader-title");
const readerSummary = document.querySelector("#reader-summary");
const readerImage = document.querySelector("#reader-image");
const readerBody = document.querySelector("#reader-body");
const readerSection = document.querySelector("#reader-section");
const readerSource = document.querySelector("#reader-source");
const readerFeedback = document.querySelector("#reader-feedback");
const feedbackVotes = new Map();
const articleRatings = new Map();
const ratingSummaries = new Map();
let ratingHeaders = null;
let ratingApiUrl = "";
let feedbackHeaders = null;
let feedbackApiUrl = "";
let readerFeedbackItemId = null;
let readerFeedbackSectionName = "";
let activeRecoveryEditionDate = null;

function showStatus(title, message, code = "SUPABASE · READ ONLY") {
  if (statusTitle) statusTitle.textContent = title;
  if (statusText) statusText.textContent = message;
  if (statusCode) statusCode.textContent = code;
}

function formatEditionDate(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("hu-HU", {
    year: "numeric", month: "long", day: "numeric",
    timeZone: "Europe/Budapest"
  }).format(new Date(value + "T12:00:00"));
}

function makeElement(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function getSourceRecord(item) {
  return Array.isArray(item.shard_content_items)
    ? item.shard_content_items[0]
    : item.shard_content_items;
}

function isXkcdSource(source) {
  const metadata = source?.metadata && typeof source.metadata === "object" ? source.metadata : {};
  return String(source?.source_name || "").trim().toLowerCase() === "xkcd"
    || metadata.source_provider === "xkcd"
    || Number.isFinite(Number(metadata.comic_number));
}

function getXkcdAltText(displayBody) {
  const body = String(displayBody || "");
  const match = body.match(/^KÉP LEÍRÁSA:\s*([\s\S]*?)(?=\n\s*\nÁTIRAT:|$)/i);
  return match ? match[1].trim() : "";
}

function renderXkcdBody(container, body) {
  container.replaceChildren();
  const text = String(body || "");
  const alt = getXkcdAltText(text);
  const transcriptMatch = text.match(/(?:^|\n\s*\n)ÁTIRAT:\s*([\s\S]*)$/i);
  if (alt) {
    container.append(makeElement("h3", "xkcd-text-heading", "A kép leírása"));
    container.append(makeElement("p", "xkcd-text-paragraph", alt));
  }
  if (transcriptMatch && transcriptMatch[1].trim()) {
    container.append(makeElement("h3", "xkcd-text-heading", "A képregény átirata"));
    transcriptMatch[1].trim().split(/\n+/).map(line => line.trim()).filter(Boolean).forEach(line => {
      container.append(makeElement("p", "xkcd-text-paragraph", line));
    });
  }
  if (!alt && !transcriptMatch) container.textContent = text || "Ehhez a képregényhez nem érhető el magyar leírás.";
}

function makeSectionImage(source, title, className, altPrefix, explicitAlt = "") {
  const metadata = source?.metadata && typeof source.metadata === "object"
    ? source.metadata
    : {};
  const gallery = Array.isArray(source?.gallery_images) ? source.gallery_images : [];
  // Older collector records may have the image only in metadata or the
  // World Explorer gallery. Prefer the canonical column, then use those
  // persisted fallbacks so a missing image_url column value does not hide it.
  const candidates = [
    { url: source?.image_url, caption: "" },
    { url: metadata.image_url, caption: "" },
    ...gallery.map(entry => ({
      url: typeof entry === "string" ? entry : entry?.url,
      caption: typeof entry === "object" ? entry?.caption : ""
    }))
  ];

  const validCandidates = candidates.flatMap(candidate => {
    if (!candidate.url) return [];
    try {
      const url = new URL(candidate.url);
      if (url.protocol !== "https:" && url.protocol !== "http:") return [];
      return [{ url: url.href, caption: candidate.caption }];
    } catch (_) {
      return [];
    }
  });
  if (!validCandidates.length) return null;

  const image = makeElement("img", className);
  image.loading = "lazy";
  image.decoding = "async";
  let candidateIndex = 0;
  const loadNextImage = () => {
    const candidate = validCandidates[candidateIndex++];
    if (!candidate) {
      image.remove();
      return;
    }
    image.src = candidate.url;
    image.alt = explicitAlt || candidate.caption || (title ? `${altPrefix}: ${title}` : altPrefix);
  };
  image.addEventListener("error", loadNextImage);
  loadNextImage();
  return image;
}

function getVoterToken() {
  const storageKey = "world-shards-reader-token";
  const transferMatch = location.hash.match(/^#rating-reader=([0-9a-f-]{36})$/i);
  if (transferMatch && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(transferMatch[1])) {
    localStorage.setItem(storageKey, transferMatch[1]);
    history.replaceState(null, "", location.pathname + location.search);
  }
  let token = localStorage.getItem(storageKey);
  if (!token) {
    token = crypto.randomUUID();
    localStorage.setItem(storageKey, token);
  }
  return token;
}

function createRatingWidget(itemId, className = "article-rating") {
  const widget = makeElement("div", className);
  widget.dataset.ratingItem = itemId;
  const label = makeElement("span", "rating-label", "ÉRTÉKELD A CIKKET");
  const stars = makeElement("div", "rating-stars");
  for (let score = 1; score <= 5; score++) {
    const button = makeElement("button", "rating-star", "★");
    button.type = "button";
    button.dataset.ratingScore = String(score);
    button.setAttribute("aria-label", `${score} csillag`);
    button.title = `${score}/5 csillag`;
    button.addEventListener("click", () => saveArticleRating(itemId, score, widget));
    stars.append(button);
  }
  const current = articleRatings.get(itemId) || 0;
  stars.querySelectorAll(".rating-star").forEach(button => {
    const score = Number(button.dataset.ratingScore);
    button.classList.toggle("is-selected", score <= current);
    button.setAttribute("aria-pressed", String(score === current));
  });
  const storedSummary = ratingSummaries.get(itemId);
  const summaryText = storedSummary && storedSummary.count
    ? `Átlag: ${Number(storedSummary.average).toFixed(2)} / 5 · ${storedSummary.count} értékelés`
    : "Még nincs értékelés";
  const summary = makeElement("span", "rating-summary", summaryText);
  widget.append(label, stars, summary);
  return widget;
}

function syncRatingWidget(itemId) {
  const current = articleRatings.get(itemId) || 0;
  const summary = ratingSummaries.get(itemId);
  document.querySelectorAll("[data-rating-item]").forEach(widget => {
    if (widget.dataset.ratingItem !== itemId) return;
    widget.querySelectorAll(".rating-star").forEach(button => {
      const score = Number(button.dataset.ratingScore);
      button.classList.toggle("is-selected", score <= current);
      button.setAttribute("aria-pressed", String(score === current));
    });
    const text = summary && summary.count
      ? `Átlag: ${Number(summary.average).toFixed(2)} / 5 · ${summary.count} értékelés`
      : "Még nincs értékelés";
    const summaryNode = widget.querySelector(".rating-summary");
    if (summaryNode) summaryNode.textContent = text;
  });
}

async function loadArticleRatingSummaries(itemIds) {
  if (!ratingHeaders || !ratingApiUrl || !itemIds.length) return;
  const response = await fetch(`${ratingApiUrl}/rest/v1/rpc/get_article_rating_summaries`, {
    method: "POST",
    headers: { ...ratingHeaders, "Content-Type": "application/json" },
    body: JSON.stringify({ p_item_ids: itemIds })
  });
  if (!response.ok) throw new Error(`Értékelési összesítés: HTTP ${response.status}`);
  const rows = await response.json();
  itemIds.forEach(id => ratingSummaries.delete(id));
  rows.forEach(row => ratingSummaries.set(row.edition_item_id, {
    average: row.average_rating,
    count: Number(row.rating_count)
  }));
}

async function loadArticleRatings(items, headers, supabaseUrl) {
  articleRatings.clear();
  ratingSummaries.clear();
  ratingApiUrl = supabaseUrl;
  const token = getVoterToken();
  ratingHeaders = { ...headers, "x-reader-token": token };
  const ids = items.map(item => item.id);
  if (!ids.length) return;
  const ownResponse = await fetch(
    `${supabaseUrl}/rest/v1/shard_article_ratings?select=edition_item_id,rating&voter_token=eq.${encodeURIComponent(token)}`,
    { headers: ratingHeaders }
  );
  if (!ownResponse.ok) throw new Error(`Saját értékelések: HTTP ${ownResponse.status}`);
  const ownRows = await ownResponse.json();
  ownRows.forEach(row => articleRatings.set(row.edition_item_id, row.rating));
  await loadArticleRatingSummaries(ids);
}

async function saveArticleRating(itemId, rating, widget) {
  if (!ratingHeaders || !ratingApiUrl) return;
  widget.querySelectorAll("button").forEach(button => button.disabled = true);
  try {
    const voterToken = getVoterToken();
    const response = await fetch(
      `${ratingApiUrl}/rest/v1/shard_article_ratings?on_conflict=edition_item_id,voter_token`,
      {
        method: "POST",
        headers: {
          ...ratingHeaders,
          "Content-Type": "application/json",
          Prefer: "resolution=merge-duplicates,return=minimal"
        },
        body: JSON.stringify({
          edition_item_id: itemId,
          voter_token: voterToken,
          rating,
          updated_at: new Date().toISOString()
        })
      }
    );
    if (!response.ok) throw new Error(`Értékelés mentése: HTTP ${response.status}`);
    articleRatings.set(itemId, rating);
    await loadArticleRatingSummaries([itemId]);
    syncRatingWidget(itemId);
  } catch (error) {
    console.error("WORLD SHARDS rating error:", error);
    const summary = widget.querySelector(".rating-summary");
    if (summary) summary.textContent = "Nem sikerült menteni";
  } finally {
    widget.querySelectorAll("button").forEach(button => button.disabled = false);
  }
}

function feedbackLabel(vote) {
  if (vote === 1) return "👍 Érdekes";
  if (vote === -1) return "👎 Nem releváns";
  return "♡ Visszajelzés";
}

function createFeedbackButton(itemId, className = "feedback-toggle") {
  const button = makeElement("button", className, feedbackLabel(feedbackVotes.get(itemId) || 0));
  button.type = "button";
  button.dataset.feedbackItem = itemId;
  button.setAttribute("aria-label", "Cikk relevanciájának értékelése");
  button.setAttribute("aria-pressed", String(Boolean(feedbackVotes.get(itemId))));
  button.title = "Kattintással válthatsz: érdekes → nem releváns → nincs értékelés";
  button.addEventListener("click", () => saveFeedback(itemId, button));
  return button;
}

async function saveFeedback(itemId, button) {
  if (!feedbackHeaders || !feedbackApiUrl) return;
  const current = feedbackVotes.get(itemId) || 0;
  const next = current === 0 ? 1 : current === 1 ? -1 : 0;
  button.disabled = true;
  try {
    const voterToken = getVoterToken();
    const endpoint = `${feedbackApiUrl}/rest/v1/shard_article_feedback`;
    if (next === 0) {
      const response = await fetch(
        `${endpoint}?edition_item_id=eq.${encodeURIComponent(itemId)}&voter_token=eq.${encodeURIComponent(voterToken)}`,
        { method: "DELETE", headers: feedbackHeaders }
      );
      if (!response.ok) throw new Error(`Feedback törlése: HTTP ${response.status}`);
      feedbackVotes.delete(itemId);
    } else {
      const response = await fetch(`${endpoint}?on_conflict=edition_item_id,voter_token`, {
        method: "POST",
        headers: { ...feedbackHeaders, "Content-Type": "application/json", Prefer: "resolution=merge-duplicates,return=minimal" },
        body: JSON.stringify({ edition_item_id: itemId, voter_token: voterToken, vote: next, updated_at: new Date().toISOString() })
      });
      if (!response.ok) throw new Error(`Feedback mentése: HTTP ${response.status}`);
      feedbackVotes.set(itemId, next);
    }
    syncFeedbackButtons(itemId);
  } catch (error) {
    console.error("WORLD SHARDS feedback error:", error);
    button.textContent = "Nem sikerült menteni";
  } finally {
    button.disabled = false;
  }
}

function syncFeedbackButtons(itemId) {
  const vote = feedbackVotes.get(itemId) || 0;
  document.querySelectorAll("[data-feedback-item]").forEach(button => {
    if (button.dataset.feedbackItem !== itemId) return;
    button.textContent = feedbackLabel(vote);
    button.setAttribute("aria-pressed", String(Boolean(vote)));
    button.classList.toggle("is-positive", vote === 1);
    button.classList.toggle("is-negative", vote === -1);
  });
}

async function loadFeedbackVotes(items, headers, supabaseUrl) {
  feedbackVotes.clear();
  feedbackHeaders = headers;
  feedbackApiUrl = supabaseUrl;
  const token = getVoterToken();
  feedbackHeaders = { ...headers, "x-reader-token": token };
  const response = await fetch(
    `${supabaseUrl}/rest/v1/shard_article_feedback?select=edition_item_id,vote&voter_token=eq.${encodeURIComponent(token)}`,
    { headers: feedbackHeaders }
  );
  if (!response.ok) throw new Error(`Feedback lekérdezés: HTTP ${response.status}`);
  const rows = await response.json();
  rows.forEach(row => feedbackVotes.set(row.edition_item_id, row.vote));
}

function renderArticleBody(container, body, galleryImages = []) {
  container.replaceChildren();
  const paragraphs = String(body || "")
    .split(/\n\s*\n/)
    .map(value => value.trim())
    .filter(Boolean);

  if (!paragraphs.length) {
    container.textContent = "Ehhez az elemhez nem érhető el cikk szöveg.";
    return;
  }

  const images = Array.isArray(galleryImages)
    ? galleryImages.filter(image => image && typeof image.url === "string").slice(0, 3)
    : [];
  const imagePositions = new Map();

  images.forEach((image, index) => {
    const position = Math.min(
      paragraphs.length - 1,
      Math.max(0, Math.floor(((index + 1) * paragraphs.length) / (images.length + 1)))
    );
    if (!imagePositions.has(position)) imagePositions.set(position, []);
    imagePositions.get(position).push(image);
  });

  paragraphs.forEach((paragraph, index) => {
    container.append(makeElement("p", "reader-paragraph", paragraph));
    const imagesHere = imagePositions.get(index) || [];
    imagesHere.forEach(imageData => {
      try {
        const url = new URL(imageData.url);
        if (url.protocol !== "https:" && url.protocol !== "http:") return;
        const figure = makeElement("figure", "reader-inline-figure");
        const image = makeElement("img", "reader-inline-image");
        image.src = url.href;
        image.alt = imageData.caption || "A bemutatott helyszín részlete";
        image.loading = "lazy";
        image.decoding = "async";
        figure.append(image);
        if (imageData.caption) {
          figure.append(makeElement("figcaption", "reader-image-caption", imageData.caption));
        }
        if (imageData.license) {
          figure.append(makeElement("span", "reader-image-license", imageData.license));
        }
        container.append(figure);
      } catch (_) {}
    });
  });
}

function renderResearchFrontierBody(container, body) {
  container.replaceChildren();
  const blocks = String(body || "").split(/\n\n(?=KRITIKAI KIHÍVÁS\n\n|SZINTÉZIS\n\n)/);
  const labels = {
    "MI AZ ÚJDONSÁG?": "research-novelty",
    "KRITIKAI KIHÍVÁS": "research-challenge",
    "SZINTÉZIS": "research-synthesis"
  };
  blocks.forEach(block => {
    const match = block.match(/^([^\n]+)\n\n([\s\S]*)$/);
    if (!match || !labels[match[1]]) {
      if (block.trim()) container.append(makeElement("p", "reader-paragraph", block.trim()));
      return;
    }
    const section = makeElement("section", "research-editorial-block " + labels[match[1]]);
    section.append(makeElement("h3", "research-editorial-heading", match[1]));
    section.append(makeElement("p", "research-editorial-copy", match[2].trim()));
    container.append(section);
  });
  if (!container.children.length) {
    renderArticleBody(container, body);
  }
}

function renderStructuredFeatureBody(container, body) {
  container.replaceChildren();
  const headings = new Set([
    "MIÉRT ÉRDEKES A PÁROSÍTÁS?", "FELTÉTELEK", "AZ ÖSSZECSAPÁS", "NYITOTT KÉRDÉS",
    "ALAPHELYZET", "ELSŐ DÖNTÉSI PONT", "VÁRATLAN FEJLEMÉNY",
    "MÁSODIK DÖNTÉSI PONT", "NYITOTT VÉG"
  ]);
  const blocks = String(body || "").split(/\n\s*\n/).map(x => x.trim()).filter(Boolean);
  blocks.forEach(block => {
    const split = block.indexOf("\n");
    const heading = split >= 0 ? block.slice(0, split).trim() : "";
    const content = split >= 0 ? block.slice(split + 1).trim() : block;
    if (headings.has(heading)) {
      const section = makeElement("section", "feature-editorial-block");
      section.append(makeElement("h3", "feature-editorial-heading", heading));
      content.split(/\n+/).map(x => x.trim()).filter(Boolean)
        .forEach(x => section.append(makeElement("p", "reader-paragraph", x)));
      container.append(section);
    } else container.append(makeElement("p", "reader-paragraph", block));
  });
  if (!container.children.length) renderArticleBody(container, body);
}

function renderTeamUp(container, item, source) {
  const game = source?.metadata?.team_up;
  if (!game || !Array.isArray(game.characters) || game.characters.length !== 15) {
    renderArticleBody(container, item.display_body || source?.body || "");
    return;
  }
  container.replaceChildren();
  const articleText = String(item.display_body || source?.body || "")
    .replace(/\n\nA 15 BEVETHETŐ KARAKTER\n[\s\S]*?\n\nCSAPATÉPÍTÉS/, "\n\nCSAPATÉPÍTÉS");
  renderArticleBody(container, articleText);

  const panel = makeElement("section", "team-up-panel");
  panel.append(makeElement("p", "team-up-kicker", "WORLD SHARDS · CSAPATÉPÍTŐ KÜLDETÉS"));
  panel.append(makeElement("h3", "team-up-heading", game.universe?.label || "Ismeretlen univerzum"));
  panel.append(makeElement("p", "team-up-continuity", game.universe?.continuity || ""));
  const threat = game.threat || {};
  panel.append(makeElement("p", "team-up-threat-type", threat.kind || "Fenyegetés"));
  panel.append(makeElement("h4", "team-up-threat-name", threat.name || "A fenyegetés"));
  panel.append(makeElement("p", "team-up-threat-description", threat.description || ""));
  panel.append(makeElement("p", "team-up-mission", threat.mission || ""));
  panel.append(makeElement("h4", "team-up-subheading", "Válaszd ki az öt csapattagot!"));
  panel.append(makeElement("p", "team-up-instructions",
    "15 karakter áll rendelkezésedre. Pontosan ötöt válassz, összesen legfeljebb 10 zsetonért. A zsetonérték az adott univerzumon belüli erőt és bevethetőséget jelzi."));

  const legend = makeElement("div", "team-up-tier-legend");
  [5, 4, 3, 2, 1].forEach(tier => {
    const line = makeElement("span", "team-up-tier-note",
      tier + " zseton · " + (game.tier_descriptions?.[tier] || ""));
    legend.append(line);
  });
  panel.append(legend);

  const roster = makeElement("div", "team-up-roster");
  const status = makeElement("p", "team-up-status");
  const feedback = makeElement("p", "team-up-feedback");
  const selected = new Set();
  const budget = Number(game.token_budget || 10);
  const teamSize = Number(game.team_size || 5);

  function selectedTokens() {
    return game.characters.reduce((sum, character, index) =>
      sum + (selected.has(index) ? Number(character.tokens || 0) : 0), 0);
  }

  function updateStatus() {
    const used = selectedTokens();
    status.textContent = "Kiválasztva: " + selected.size + "/" + teamSize
      + " karakter · Felhasznált zseton: " + used + "/" + budget;
    status.classList.toggle("is-complete", selected.size === teamSize && used <= budget);
    feedback.textContent = selected.size === teamSize && used <= budget
      ? "Összeállt a csapatod. A stratégia és a megoldás a te döntésed – nincs előre kijelölt győztes."
      : "A csapat akkor érvényes, ha pontosan öt karakterből áll, és nem lépi túl a 10 zsetont.";
  }

  game.characters.forEach((character, index) => {
    const button = makeElement("button", "team-up-character");
    button.type = "button";
    button.setAttribute("aria-pressed", "false");
    const name = makeElement("span", "team-up-character-name", character.name || "Ismeretlen karakter");
    const cost = makeElement("span", "team-up-character-cost", Number(character.tokens) + " zseton");
    const tier = makeElement("span", "team-up-character-tier",
      game.tier_descriptions?.[character.tokens] || "");
    button.append(name, cost, tier);
    button.addEventListener("click", () => {
      if (selected.has(index)) {
        selected.delete(index);
        button.classList.remove("is-selected");
        button.setAttribute("aria-pressed", "false");
        updateStatus();
        return;
      }
      if (selected.size >= teamSize) {
        feedback.textContent = "Már kiválasztottál öt karaktert. Előbb vegyél ki egyet a csapatból.";
        return;
      }
      if (selectedTokens() + Number(character.tokens) > budget) {
        feedback.textContent = "Ez a választás túllépné a 10 zsetonos keretet. Válassz másik karaktert.";
        return;
      }
      selected.add(index);
      button.classList.add("is-selected");
      button.setAttribute("aria-pressed", "true");
      updateStatus();
    });
    roster.append(button);
  });
  panel.append(status, feedback, roster);
  container.append(panel);
  updateStatus();
}

function renderMonsterHunt(container, item, source) {
  const game = source?.metadata?.monster_hunt;
  if (!game || !game.classes || !game.winners) {
    renderArticleBody(container, item.display_body || source?.body || "");
    return;
  }
  container.replaceChildren();
  const story = makeElement("div", "monster-hunt-story");
  String(item.display_body || source?.body || game.story || "")
    .split(/\n\s*\n/).map(part => part.trim()).filter(Boolean)
    .forEach(part => story.append(makeElement("p", "reader-paragraph", part)));
  container.append(story);

  const panel = makeElement("section", "monster-hunt-panel");
  panel.append(makeElement("p", "monster-hunt-kicker", "A MAI KÜLDETÉS"));
  panel.append(makeElement("h3", "monster-hunt-heading", "Válaszd ki a kasztodat!"));
  panel.append(makeElement("p", "monster-hunt-instructions",
    "A történet nem árulja el a megoldást. Válassz egy hőst, olvasd el a hat állandó támadását, majd dobj egy valódi, hatoldalú kockával. A dobás eredményét kattintással rögzítsd."));

  const classKeys = ["warrior", "mage", "thief"];
  const classLabels = { warrior: "Harcos", mage: "Mágus", thief: "Tolvaj" };
  let selectedClass = "warrior";
  let selectedRoll = null;
  const picker = makeElement("div", "monster-hunt-class-picker");
  const attackPanel = makeElement("div", "monster-hunt-attack-panel");
  const dicePanel = makeElement("div", "monster-hunt-dice-panel");
  const resultPanel = makeElement("div", "monster-hunt-result");
  const spoiler = makeElement("details", "monster-hunt-spoiler");
  const spoilerSummary = makeElement("summary", "", "A mai megoldás felfedése");
  const spoilerContent = makeElement("div", "monster-hunt-spoiler-content");
  spoiler.append(spoilerSummary, spoilerContent);

  function renderAttacks() {
    attackPanel.replaceChildren();
    const classData = game.classes[selectedClass] || {};
    attackPanel.append(makeElement("h4", "monster-hunt-subheading",
      classLabels[selectedClass] + " – a kaszt hat állandó támadása"));
    const tableWrap = makeElement("div", "monster-hunt-attack-table-wrap");
    const table = makeElement("table", "monster-hunt-attack-table");
    const head = makeElement("thead");
    const headRow = makeElement("tr");
    headRow.append(
      makeElement("th", "", "Támadás"),
      makeElement("th", "", "Leírás")
    );
    head.append(headRow);
    const body = makeElement("tbody");
    (classData.attacks || []).forEach(attack => {
      const row = makeElement("tr", "monster-hunt-attack-row");
      row.append(
        makeElement("th", "", attack.name || "Ismeretlen támadás"),
        makeElement("td", "", attack.description || "Nincs külön leírás.")
      );
      body.append(row);
    });
    table.append(head, body);
    tableWrap.append(table);
    attackPanel.append(tableWrap);
  }
  function renderPicker() {
    picker.replaceChildren();
    classKeys.forEach(key => {
      const button = makeElement("button", "monster-hunt-class-button", classLabels[key]);
      button.type = "button";
      button.classList.toggle("is-active", selectedClass === key);
      button.setAttribute("aria-pressed", String(selectedClass === key));
      button.addEventListener("click", () => {
        selectedClass = key;
        selectedRoll = null;
        renderPicker();
        renderAttacks();
        renderResult();
      });
      picker.append(button);
    });
  }
  function renderResult() {
    resultPanel.replaceChildren();
    if (selectedRoll === null) {
      resultPanel.classList.remove("is-win", "is-loss");
      resultPanel.append(makeElement("p", "monster-hunt-result-prompt",
        "Még nem rögzítetted a dobásodat. Dobd el a kockát, majd válaszd ki a kapott számot."));
      return;
    }
    const winner = game.winners[selectedClass];
    const won = Number(winner?.roll) === selectedRoll;
    resultPanel.classList.toggle("is-win", won);
    resultPanel.classList.toggle("is-loss", !won);
    resultPanel.append(makeElement("p", "monster-hunt-result-label",
      won ? "GYŐZELEM!" : "A szörny még talpon marad"));
    resultPanel.append(makeElement("p", "monster-hunt-result-copy",
      won
        ? classLabels[selectedClass] + " legyőzte " + (game.monster_name || "a szörnyet") + "! A " + selectedRoll + "-os dobásod célba talált."
        : "A " + selectedRoll + "-os dobás most nem volt elég. Próbálkozhatsz másik kaszttal is – vagy felfedheted a mai megoldást."));
  }
  function renderDice() {
    dicePanel.replaceChildren();
    dicePanel.append(makeElement("h4", "monster-hunt-subheading", "Dobj egy hatoldalú kockával!"));
    const buttons = makeElement("div", "monster-hunt-dice");
    for (let face = 1; face <= 6; face += 1) {
      const button = makeElement("button", "monster-hunt-die", String(face));
      button.type = "button";
      button.setAttribute("aria-label", face + "-os dobás");
      button.setAttribute("aria-pressed", String(selectedRoll === face));
      button.classList.toggle("is-selected", selectedRoll === face);
      button.addEventListener("click", () => {
        selectedRoll = face;
        renderDice();
        renderResult();
      });
      buttons.append(button);
    }
    dicePanel.append(buttons);
    dicePanel.append(makeElement("p", "monster-hunt-dice-note",
      "A kockadobást te végzed offline; a gomb csak az eredmény rögzítésére szolgál."));
  }
  classKeys.forEach(key => {
    const winner = game.winners[key];
    const attacks = (game.classes[key] || {}).attacks || [];
    const attack = attacks.find(entry => entry.id === winner?.attack_id);
    const line = makeElement("p", "monster-hunt-spoiler-line");
    line.textContent = classLabels[key] + ": " + (winner?.roll ?? "?") + " – " + (attack?.name || "ismeretlen támadás");
    spoilerContent.append(line);
  });
  panel.append(picker, attackPanel, dicePanel, resultPanel, spoiler);
  container.append(panel);
  renderPicker();
  renderAttacks();
  renderDice();
  renderResult();
}

function renderCisaChallenge(container, item, source) {
  const metadata = source?.metadata && typeof source.metadata === "object" ? source.metadata : {};
  const body = String(item.display_body || "");
  const scenario = (body.match(/AUDITHELYZET\s*([\s\S]*?)\s*KÉRDÉS/i) || [null, ""])[1].trim();
  const question = (body.match(/KÉRDÉS\s*([\s\S]*?)\s*VÁLASZLEHETŐSÉGEK/i) || [null, ""])[1].trim();
  const options = metadata.cisa_options || {};
  container.replaceChildren();
  container.append(makeElement("p", "cisa-domain-label", "CISA DOMAIN " + (metadata.cisa_domain || "") + " · " + (metadata.cisa_domain_name || "")));
  container.append(makeElement("p", "cisa-scenario", scenario));
  container.append(makeElement("h3", "cisa-question", question));
  const result = makeElement("section", "cisa-answer-result");
  ["A", "B", "C", "D"].forEach(letter => {
    const button = makeElement("button", "cisa-option", letter + ") " + (options[letter] || ""));
    button.type = "button";
    button.addEventListener("click", () => {
      const correct = String(metadata.cisa_answer || "").toUpperCase();
      result.replaceChildren();
      result.append(makeElement("h3", correct === letter ? "cisa-correct" : "cisa-incorrect",
        correct === letter ? "Helyes válasz" : "Nem ez a legjobb válasz. A helyes megoldás: " + correct));
      result.append(makeElement("p", "cisa-correct-answer", (options[correct] || "")));
      result.append(makeElement("p", "cisa-rationale", metadata.cisa_rationale || ""));
      if (metadata.cisa_independent_review?.reason) result.append(makeElement("p", "cisa-review-note", metadata.cisa_independent_review.reason));
      container.querySelectorAll(".cisa-option").forEach(option => { option.disabled = true; });
    });
    container.append(button);
  });
  container.append(result);
}
function openArticle(item, sectionName) {
  readerTitle.textContent = item.display_title || "Cím nélkül";
  readerSummary.textContent = item.display_summary || "";
  const source = getSourceRecord(item);
  if (readerImage) {
    readerImage.replaceChildren();
    if (item.section_code === "art_of_the_day") {
      const image = makeSectionImage(source, item.display_title, "reader-artwork-image", "A műalkotás");
      if (image) readerImage.append(image);
    } else if (item.section_code === "language_of_the_day") {
      const image = makeSectionImage(source, item.display_title, "reader-language-image", "A nyelv írásrendszere");
      if (image) readerImage.append(image);
    } else if (item.section_code === "world_explorer") {
      const image = makeSectionImage(source, item.display_title, "reader-place-image", "A bemutatott helyszín");
      if (image) readerImage.append(image);
      else if (source?.metadata?.world_explorer_type === "exoplanet") {
        const planetArt = makeElement("div", "article-exoplanet-art");
        planetArt.append(makeElement("span", "article-exoplanet-label", "SEMATIKUS ILLUSZTRÁCIÓ"));
        readerImage.append(planetArt);
      }
    } else if (item.section_code === "battlefield") {
      const image = makeSectionImage(source, item.display_title, "reader-battle-image", "A csata történelmi ábrázolása");
      if (image) readerImage.append(image);
    } else if (item.section_code === "what_if") {
      const image = makeSectionImage(source, item.display_title, "reader-what-if-image", "A film plakátja vagy illusztrációja");
      if (image) readerImage.append(image);
    } else if (item.section_code === "monster_hunt") {
      const imageUrl = source?.image_url || source?.metadata?.monster_hunt?.image_url;
      if (imageUrl) {
        const image = makeElement("img", "reader-monster-image");
        image.src = imageUrl;
        image.alt = source?.metadata?.monster_hunt?.monster_name || item.display_title || "A mai szörny";
        image.loading = "lazy";
        readerImage.append(image);
      }
    } else if (item.section_code === "closing" && isXkcdSource(source)) {
      const image = makeSectionImage(source, item.display_title, "reader-xkcd-image", "xkcd képregény", getXkcdAltText(item.display_body) || `xkcd: ${item.display_title || "képregény"}`);
      if (image) readerImage.append(image);
    }
  }
  if (item.section_code === "monster_hunt") {
    renderMonsterHunt(readerBody, item, source);
  } else if (item.section_code === "team_up") {
    renderTeamUp(readerBody, item, source);
  } else if (item.section_code === "closing" && isXkcdSource(source)) {
    renderXkcdBody(readerBody, item.display_body);
  } else if (item.section_code === "cisa_daily_challenge") {
    renderCisaChallenge(readerBody, item, source);
  } else if (item.section_code === "research_frontier") {
    renderResearchFrontierBody(readerBody, item.display_body);
  } else if (item.section_code === "vs" || item.section_code === "captain_bridge") {
    renderStructuredFeatureBody(readerBody, item.display_body);
  } else {
    renderArticleBody(readerBody, item.display_body, item.section_code === "world_explorer" ? source?.gallery_images : []);
  }
  readerSection.textContent = sectionName;
  readerFeedbackItemId = item.id;
  readerFeedbackSectionName = sectionName;
  if (readerFeedback) {
    readerFeedback.replaceChildren(createRatingWidget(item.id, "article-rating reader-rating"));
  }
  if (readerSource) {
    readerSource.replaceChildren();
    if (item.section_code === "editorial_oracle") {
      // A Sigastra-kreditet kizárólag visszafogott, másodlagos szövegként jelenítjük meg.
      readerSource.append(makeElement("span", "oracle-inspiration", "Inspiration: Sigastra"));
    } else if (source && (source.source_name || source.source_url || source.source_published_at)) {
      const label = makeElement("span", "source-label", "EREDETI FORRÁS");
      readerSource.append(label);
      if (source.source_name) readerSource.append(makeElement("span", "source-name", source.source_name));
      if (item.section_code === "research_frontier") {
        const metadata = source.metadata && typeof source.metadata === "object" ? source.metadata : {};
        const synapseMetadata = metadata.synapse_metadata && typeof metadata.synapse_metadata === "object"
          ? metadata.synapse_metadata
          : {};
        const authorRecords = Array.isArray(synapseMetadata.author_source_ids)
          ? synapseMetadata.author_source_ids
          : [];
        const authors = authorRecords
          .filter(author => author && typeof author.name === "string" && author.name.trim())
          .sort((left, right) => (Number(left.position) || 999999) - (Number(right.position) || 999999))
          .map(author => author.name.trim());
        if (authors.length) {
          readerSource.append(makeElement("span", "source-citation", "Szerzők: " + authors.join("; ")));
        }
        const journal = [metadata.journal, metadata.publisher].filter(value => typeof value === "string" && value.trim());
        if (journal.length) {
          readerSource.append(makeElement("span", "source-citation", journal.join(" · ")));
        }
        const publicationDetails = [
          metadata.publication_year,
          metadata.publication_type
        ].filter(value => value !== null && value !== undefined && String(value).trim());
        if (publicationDetails.length) {
          readerSource.append(makeElement("span", "source-citation", publicationDetails.join(" · ")));
        }
        if (metadata.doi) {
          readerSource.append(makeElement("span", "source-citation", "DOI: " + String(metadata.doi)));
        }
      }
      if (source.source_published_at) {
        const published = new Date(source.source_published_at);
        if (!Number.isNaN(published.getTime())) {
          readerSource.append(makeElement("span", "source-date", "Forrás dátuma: " + new Intl.DateTimeFormat("hu-HU", { year: "numeric", month: "long", day: "numeric" }).format(published)));
        }
      }
      if (source.source_name === "GBIF") {
        const metadata = source.metadata && typeof source.metadata === "object" ? source.metadata : {};
        const credit = [metadata.image_attribution, metadata.image_license].filter(Boolean).join(" · ");
        if (credit) readerSource.append(makeElement("span", "source-citation", "Kép: " + credit));
        if (metadata.image_license) {
          try {
            const licenseUrl = new URL(metadata.image_license);
            if (licenseUrl.protocol === "https:" || licenseUrl.protocol === "http:") {
              const licenseLink = makeElement("a", "source-link", "A kép felhasználási licence ↗");
              licenseLink.href = licenseUrl.href;
              licenseLink.target = "_blank";
              licenseLink.rel = "noopener noreferrer";
              readerSource.append(licenseLink);
            }
          } catch (_) {}
        }
      }
      if (source.source_name === "xkcd") {
        const metadata = source.metadata && typeof source.metadata === "object" ? source.metadata : {};
        const credit = makeElement("span", "xkcd-license-credit", "Randall Munroe · xkcd · " + (metadata.source_license || "CC BY-NC 2.5"));
        readerSource.append(credit);
        const licenseUrl = metadata.source_license_url || "https://creativecommons.org/licenses/by-nc/2.5/";
        try {
          const license = new URL(licenseUrl);
          if (license.protocol === "https:" || license.protocol === "http:") {
            const licenseLink = makeElement("a", "source-link xkcd-license-link", "Felhasználási licenc megtekintése ↗");
            licenseLink.href = license.href;
            licenseLink.target = "_blank";
            licenseLink.rel = "noopener noreferrer";
            readerSource.append(licenseLink);
          }
        } catch (_) {}
      }
      // The Napi Oracle attribution is rendered separately above as a subtle
      // text credit; never expose the internal Sigastra API URL as a source link.
      if (source.source_url && source.source_name !== "Sigastra") {
        try {
          const url = new URL(source.source_url);
          if (url.protocol === "https:" || url.protocol === "http:") {
            const link = makeElement("a", "source-link", "Eredeti forrás megnyitása ↗");
            link.href = url.href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            readerSource.append(link);
          }
        } catch (_) {}
      }
    }
  }
  if (typeof reader.showModal === "function") reader.showModal();
  else reader.setAttribute("open", "");
}

let sectionNavigationObserver = null;

function renderSectionNavigation() {
  if (!sectionNav) return;
  if (sectionNavigationObserver) sectionNavigationObserver.disconnect();
  sectionNav.replaceChildren();
  sectionNav.append(new Option("Válassz rovatot…", ""));

  const targets = [];
  document.querySelectorAll(".agora-column[id]").forEach(column => {
    targets.push({ id: column.id, label: column.dataset.navLabel || column.querySelector("h3")?.textContent || "AGORA" });
  });
  feed.querySelectorAll(".article-group").forEach(group => {
    const heading = group.querySelector(".article-group-heading .eyebrow");
    const label = (heading?.textContent || group.id.replace("rovat-", "")).replace(/^\d+\s*[·.]\s*/, "").trim();
    targets.push({ id: group.id, label });
    if (group.id === "rovat-closing") {
      group.querySelectorAll(".article-card[id]").forEach(card => {
        const source = card.querySelector(".article-meta span:last-child")?.textContent || "";
        const cardTitle = card.querySelector("h3")?.textContent || "";
        const navLabel = card.id === "rovat-joke" ? "Vicc" : card.id === "rovat-xkcd" ? "xkcd" : cardTitle;
        targets.push({ id: card.id, label: navLabel });
      });
    }
  });

  targets.forEach(({ id, label }) => {
    if (!document.getElementById(id)) return;
    sectionNav.append(new Option(label, id));
  });

  sectionNav.onchange = () => {
    const target = document.getElementById(sectionNav.value);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  if ("IntersectionObserver" in window) {
    sectionNavigationObserver = new IntersectionObserver(entries => {
      const visible = entries
        .filter(entry => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (visible) sectionNav.value = visible.target.id;
    }, { rootMargin: "-18% 0px -68% 0px", threshold: [0, 0.15, 0.4, 0.7] });
    targets.forEach(({ id }) => {
      const target = document.getElementById(id);
      if (target) sectionNavigationObserver.observe(target);
    });
  }
}

function getRelatedContent(item) {
  return Array.isArray(item.shard_content_items)
    ? item.shard_content_items[0]
    : item.shard_content_items;
}

function renderAgoraBody(container, body) {
  container.replaceChildren();
  const blocks = String(body || "").split(/\n\s*\n/).map(part => part.trim()).filter(Boolean);
  blocks.forEach(block => {
    const heading = block.match(/^(#{2,4})\s+(.+)$/);
    if (heading) {
      const level = Math.min(5, heading[1].length + 1);
      container.append(makeElement("h" + level, "agora-body-heading", heading[2]));
    } else {
      const paragraph = makeElement("p", "agora-body-paragraph");
      paragraph.textContent = block.replace(/\*\*/g, "");
      container.append(paragraph);
    }
  });
  if (!blocks.length) container.append(makeElement("p", "agora-empty", "Ehhez az AGORA-rovatcikkhez nem érhető el szöveg."));
}

function getAgoraContentType(item) {
  if (item?.editor_note === "MAGYAR AGORA") return "agora_hungary";
  if (item?.editor_note === "WORLD AGORA") return "agora_world";
  const source = getRelatedContent(item);
  const metadata = source?.metadata && typeof source.metadata === "object" ? source.metadata : {};
  if (metadata.content_type === "agora_hungary" || metadata.content_type === "agora_world") {
    return metadata.content_type;
  }
  if (source?.source_name === "MAGYAR AGORA") return "agora_hungary";
  if (source?.source_name === "WORLD AGORA") return "agora_world";
  return null;
}

async function loadAgoraVoteState(item, metadata, figures, widget) {
  const config = window.WORLD_SHARDS_CONFIG || {};
  const base = (config.supabaseUrl || "").replace(/\/$/, "");
  const anon = config.supabaseAnonKey || "";
  if (!base || !anon || !item?.id || !figures.length) {
    widget.textContent = "A szavazás ehhez a kiadáshoz nem érhető el.";
    return;
  }
  const token = getVoterToken();
  const headers = { apikey: anon, Authorization: `Bearer ${anon}`, Accept: "application/json", "x-reader-token": token };
  const renderResults = async (ownVote) => {
    const response = await fetch(`${base}/rest/v1/rpc/get_agora_vote_summaries`, {
      method: "POST", headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ p_item_ids: [item.id] })
    });
    if (!response.ok) throw new Error(`Szavazati eredmény: HTTP ${response.status}`);
    const rows = await response.json();
    const counts = new Map(rows.map(row => [row.figure_id, Number(row.vote_count || 0)]));
    const total = [...counts.values()].reduce((a,b) => a+b, 0);
    widget.replaceChildren();
    widget.append(makeElement("h4", "agora-vote-title", "VITA · KINEK VAN IGAZA?"));
    figures.forEach(figure => {
      const count = counts.get(figure.figure_id) || 0;
      const pct = total ? Math.round(count / total * 100) : 0;
      const line = makeElement("div", "agora-vote-result");
      const label = makeElement("div", "agora-vote-result-label");
      label.append(makeElement("strong", "", figure.name), makeElement("span", "", `${pct}% · ${count} szavazat`));
      const track = makeElement("div", "agora-vote-track");
      const fill = makeElement("span", "agora-vote-fill");
      fill.style.width = `${pct}%`;
      track.append(fill);
      line.append(label, track);
      widget.append(line);
    });
    widget.append(makeElement("p", "agora-vote-total", `${total} szavazat · ${ownVote ? "Már szavaztál; itt az eredmény." : "A szavazás lezárult ehhez a böngészőhöz."}`));
  };
  try {
    const ownResponse = await fetch(
      `${base}/rest/v1/shard_agora_votes?select=figure_id&edition_item_id=eq.${encodeURIComponent(item.id)}&voter_token=eq.${encodeURIComponent(token)}`,
      { headers }
    );
    if (!ownResponse.ok) throw new Error(`Saját szavazat: HTTP ${ownResponse.status}`);
    const ownRows = await ownResponse.json();
    if (ownRows.length) {
      await renderResults(ownRows[0].figure_id);
      return;
    }
    widget.replaceChildren();
    widget.append(makeElement("h4", "agora-vote-title", "VITA · KINEK VAN IGAZA?"));
    widget.append(makeElement("p", "agora-vote-prompt", "Válaszd ki, melyik történelmi érvelés győzött meg."));
    figures.forEach(figure => {
      const button = makeElement("button", "agora-vote-choice", figure.name);
      button.type = "button";
      button.addEventListener("click", async () => {
        widget.querySelectorAll("button").forEach(node => node.disabled = true);
        try {
          const saved = await fetch(`${base}/rest/v1/rpc/submit_agora_vote`, {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json" },
            body: JSON.stringify({ p_item_id: item.id, p_voter_token: token, p_figure_id: figure.figure_id })
          });
          if (!saved.ok) throw new Error(`Szavazat mentése: HTTP ${saved.status}`);
          const accepted = await saved.json();
          if (accepted !== true) throw new Error("Erről a kiadásról ezzel a böngészővel már szavaztál.");
          await renderResults(figure.figure_id);
        } catch (error) {
          console.error("AGORA vote error:", error);
          widget.querySelectorAll("button").forEach(node => node.disabled = false);
          const warning = makeElement("p", "agora-vote-error", "A szavazat mentése nem sikerült. Próbáld újra.");
          widget.append(warning);
        }
      });
      widget.append(button);
    });
  } catch (error) {
    console.error("AGORA vote load error:", error);
    widget.replaceChildren(makeElement("p", "agora-vote-error", "A szavazás jelenleg nem tölthető be."));
  }
}


function formatAgoraNewsDate(value) {
  if (!value) return "";
  const raw = String(value).trim();
  const isDateOnly = raw.length === 10 && raw[4] === "-" && raw[7] === "-";
  const date = new Date(isDateOnly ? raw + "T12:00:00" : raw);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("hu-HU", {
    year: "numeric", month: "long", day: "numeric",
    timeZone: "Europe/Budapest"
  }).format(date);
}

function renderAgora(items = [], missingSections = {}) {
  if (!agoraFeed) return;
  agoraFeed.replaceChildren();
  const agoraHeading = document.querySelector(".agora-opening-heading");
  agoraHeading?.querySelector(".manual-section-recovery-button")?.remove();
  if (Number(missingSections.agora || 0) > 0) {
    agoraHeading?.append(createSectionRecoveryButton("agora", "AGORA"));
  }
  const definitions = [
    { code: "agora_hungary", id: "agora-hungary", title: "MAGYAR AGORA", subtitle: "A nap magyarországi eseménye", scope: "hungary" },
    { code: "agora_world", id: "agora-world", title: "WORLD AGORA", subtitle: "A nap nemzetközi eseménye", scope: "international" }
  ];
  definitions.forEach(definition => {
    const item = items.find(row => getAgoraContentType(row) === definition.code);
    const column = makeElement("article", "agora-column");
    column.id = definition.id;
    column.dataset.navLabel = definition.title;
    const top = makeElement("div", "agora-column-top");
    top.append(makeElement("span", "agora-kicker", "AGORA · KÉT TÖRTÉNELMI NÉZŐPONT"));
    top.append(makeElement("span", "agora-index", definition.code === "agora_hungary" ? "01 / 02" : "02 / 02"));
    column.append(top, makeElement("h3", "agora-column-title", definition.title));
    column.append(makeElement("p", "agora-column-subtitle", definition.subtitle));
    if (!item) {
      column.append(makeElement("p", "agora-empty", "A mai kiadásban ez az AGORA-rovat még nem érhető el."));
    } else {
      const sourceRecord = getRelatedContent(item);
      const metadata = sourceRecord?.metadata && typeof sourceRecord.metadata === "object" ? sourceRecord.metadata : {};
      const event = (metadata.news_items || [])[0] || {};
      const refs = Array.isArray(metadata.source_references) ? metadata.source_references : [];
      const figures = (metadata.historical_figures || []).filter(x => x.scope === definition.scope);
      column.append(makeElement("h4", "agora-news-title", event.title || item.display_title || "Cím nélkül"));
      const primary = refs[0];
      const newsDate = formatAgoraNewsDate(primary?.published_at || sourceRecord?.source_published_at);
      if (newsDate) column.append(makeElement("p", "agora-news-date", "HÍR DÁTUMA · " + newsDate));
      if (item.display_summary) column.append(makeElement("p", "agora-news-summary", item.display_summary));
      (event.article_summaries || []).slice(1).forEach(article => {
        if (article.summary && article.summary !== item.display_summary) {
          const articleNode = makeElement("p", "agora-news-summary", article.summary);
          column.append(articleNode);
        }
      });
      const primaryUrl = primary?.url || sourceRecord?.source_url;
      if (primaryUrl) {
        const source = makeElement("a", "agora-primary-source", `Eredeti hír: ${primary?.publisher || sourceRecord?.source_name || "Forrás"} ↗`);
        source.href = primaryUrl;
        source.target = "_blank";
        source.rel = "noopener noreferrer";
        column.append(source);
      }
      if (figures.length === 2 && figures.every(x => x.position)) {
        figures.forEach(figure => {
          const card = makeElement("section", "agora-speaker");
          if (figure.image_url) {
            const image = makeElement("img", "agora-speaker-image");
            image.src = figure.image_url;
            image.alt = `${figure.name} portréja`;
            image.loading = "lazy";
            image.addEventListener("error", () => {
              image.remove();
              card.classList.add("agora-speaker-no-image");
            }, { once: true });
            card.append(image);
          } else {
            card.classList.add("agora-speaker-no-image");
          }
          const copy = makeElement("div", "agora-speaker-copy");
          copy.append(makeElement("h4", "agora-speaker-name", figure.name));
          if (figure.role) copy.append(makeElement("p", "agora-speaker-role", figure.role));
          if (figure.lifespan) copy.append(makeElement("p", "agora-speaker-lifespan", figure.lifespan));
          copy.append(makeElement("p", "agora-speaker-position", figure.position));
          if (figure.provocative_question) copy.append(makeElement("p", "agora-speaker-question", figure.provocative_question));
          card.append(copy);
          column.append(card);
        });
        if (metadata.agora_verdict) {
          const verdict = makeElement("section", "agora-verdict");
          verdict.append(makeElement("h4", "", "VITA"));
          verdict.append(makeElement("p", "", metadata.agora_verdict));
          column.append(verdict);
        }
        const vote = makeElement("section", "agora-vote");
        column.append(vote);
        loadAgoraVoteState(item, metadata, figures, vote);
      } else {
        const body = makeElement("div", "agora-body");
        renderAgoraBody(body, item.display_body);
        column.append(body);
      }
      if (refs.length > 1) {
        const more = makeElement("details", "agora-more-sources");
        more.append(makeElement("summary", "", "További megerősítő források"));
        refs.slice(1).forEach(reference => {
          try {
            const url = new URL(reference.url || "");
            if (!["https:", "http:"].includes(url.protocol)) return;
            const link = makeElement("a", "agora-source-link", `${reference.publisher || reference.title || url.hostname} ↗`);
            link.href = url.href;
            link.target = "_blank";
            link.rel = "noopener noreferrer";
            more.append(link);
          } catch (_) {}
        });
        column.append(more);
      }
    }
    agoraFeed.append(column);
  });
}

function renderArticles(items = [], missingSections = {}) {
  if (!feed) return;
  feed.replaceChildren();

  if (!items.length) {
    feed.append(makeElement("p", "empty-feed", "A publikált kiadás tartalma itt jelenik majd meg."));
    return;
  }

  sections.forEach(([number, code, title, description]) => {
    const sectionItems = items.filter(item =>
      item.section_code === code && !(code === "research_frontier" && getAgoraContentType(item))
    ).sort((a, b) => (a.position || 0) - (b.position || 0));
    const sectionMissing = Number(missingSections[code] || 0) > 0;
    if (!sectionItems.length && !sectionMissing) return;

    const group = makeElement("section", "article-group");
    group.id = "rovat-" + code;
    const heading = makeElement("div", "article-group-heading");
    const headingCopy = makeElement("div", "");
    headingCopy.append(makeElement("span", "eyebrow", number + " · " + title));
    headingCopy.append(makeElement("p", "group-description", description));
    heading.append(headingCopy, makeElement("span", "group-total", String(sectionItems.length).padStart(2, "0")));
    group.append(heading);
    if (sectionMissing) {
      group.append(createSectionRecoveryButton(code, title));
    }

    const cards = makeElement("div", code === "research_frontier" ? "article-cards research-frontier-cards" : code === "world_explorer" ? "article-cards world-explorer-cards" : "article-cards");
    sectionItems.forEach((item, index) => {
      const card = makeElement("article", "article-card");
      const cardSource = getSourceRecord(item);
      const featureType = cardSource?.metadata?.world_explorer_type;
      if (code === "closing" && cardSource?.source_name === "JokeAPI") card.id = "rovat-joke";
      if (code === "closing" && cardSource?.source_name === "xkcd") card.id = "rovat-xkcd";
      const meta = makeElement("div", "article-meta");
      meta.append(
        makeElement("span", "", number + "." + String(index + 1).padStart(2, "0")),
        makeElement("span", "", code === "world_explorer" ? (featureType === "life" ? "A NAP ÉLŐLÉNYE" : featureType === "exoplanet" ? "A NAP EXOBOLYGÓJA" : "A NAP ÚTI CÉLJA") : code === "closing" ? "ZÁRÓTARTALOM" : "WORLD SHARDS")
      );
      const titleNode = makeElement("h3", "", item.display_title || "Cím nélkül");
      const summary = makeElement("p", "article-summary", item.display_summary || "");
      const button = makeElement("button", "read-article", "Cikk olvasása  ↗");
      button.type = "button";
      button.addEventListener("click", () => openArticle(item, title));
      const feedback = createRatingWidget(item.id);
      const source = cardSource;
      let sectionImage = null;
      if (code === "art_of_the_day") {
        sectionImage = makeSectionImage(source, item.display_title, "article-artwork-image", "A műalkotás");
      } else if (code === "world_explorer") {
        sectionImage = makeSectionImage(source, item.display_title, "article-place-image", "A bemutatott helyszín");
      } else if (code === "battlefield") {
        sectionImage = makeSectionImage(source, item.display_title, "article-battle-image", "A csata történelmi ábrázolása");
      } else if (code === "what_if") {
        sectionImage = makeSectionImage(source, item.display_title, "article-what-if-image", "A film plakátja vagy illusztrációja");
      } else if (code === "monster_hunt") {
        const imageUrl = source?.image_url || source?.metadata?.monster_hunt?.image_url;
        if (imageUrl) {
          sectionImage = makeElement("img", "article-monster-image");
          sectionImage.src = imageUrl;
          sectionImage.alt = source?.metadata?.monster_hunt?.monster_name || item.display_title || "A mai szörny";
          sectionImage.loading = "lazy";
          sectionImage.decoding = "async";
        }
      } else if (code === "closing" && isXkcdSource(source)) {
        sectionImage = makeSectionImage(source, item.display_title, "article-xkcd-image", "xkcd képregény", getXkcdAltText(item.display_body) || `xkcd: ${item.display_title || "képregény"}`);
      }
      if (sectionImage) card.append(sectionImage);
      else if (code === "world_explorer" && featureType === "exoplanet") {
        const planetArt = makeElement("div", "article-exoplanet-art");
        planetArt.append(makeElement("span", "article-exoplanet-label", "SEMATIKUS ILLUSZTRÁCIÓ"));
        card.append(planetArt);
      }
      if (code === "world_explorer" && featureType === "life") {
        const credit = [source?.metadata?.image_attribution, source?.metadata?.image_license].filter(Boolean).join(" · ");
        if (credit) card.append(makeElement("span", "article-image-credit", "Kép: " + credit));
      }
      card.append(meta, titleNode, summary, feedback, button);
      cards.append(card);
    });
    if (sectionItems.length) group.append(cards);
    feed.append(group);
  });
  renderSectionNavigation();
}

const archiveList = document.querySelector("#archive-list");
const archiveCount = document.querySelector("#archive-count");
let publishedEditions = [];
let activeEditionId = null;
let partialEditionReloaded = false;

function renderArchive(editions) {
  if (!archiveList) return;
  archiveList.replaceChildren();
  if (archiveCount) archiveCount.textContent = `${editions.length} KIADÁS`;
  if (!editions.length) {
    archiveList.append(makeElement("p", "archive-empty", "Még nincs korábbi publikált kiadás."));
    return;
  }

  editions.forEach((edition, index) => {
    const button = makeElement("button", "archive-entry");
    button.type = "button";
    button.classList.toggle("is-active", edition.id === activeEditionId);
    button.setAttribute("aria-pressed", String(edition.id === activeEditionId));
    const date = makeElement("span", "archive-entry-date", formatEditionDate(edition.edition_date));
    const title = makeElement("strong", "archive-entry-title", edition.title || "WORLD SHARDS – napi kiadás");
    const label = makeElement("span", "archive-entry-label", edition.metadata?.publication_mode === "partial" ? "RÉSZLEGES KIADÁS" : (index === 0 ? "LEGFRISSEBB KIADÁS" : "KIADÁS MEGNYITÁSA"));
    button.append(date, title, label);
    button.addEventListener("click", () => loadEdition(edition));
    archiveList.append(button);
  });
}

async function loadEdition(edition) {
  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";
  const headers = { apikey: anonKey, Authorization: `Bearer ${anonKey}`, Accept: "application/json" };

  try {
    activeEditionId = edition.id;
    activeRecoveryEditionDate = edition.edition_date;
    renderArchive(publishedEditions);
    showStatus("A kiadás betöltése", `${formatEditionDate(edition.edition_date)} – a tartalom betöltése folyamatban…`);
    // Load edition rows and source records separately. This avoids relying on
    // PostgREST's nested relationship expansion, which can fail independently
    // of the edition table and leave the page showing only the AGORA shell.
    const itemsResponse = await fetch(
      `${supabaseUrl}/rest/v1/shard_edition_items?select=id,content_item_id,section_code,editor_note,position,display_title,display_summary,display_body,processing_status&edition_id=eq.${encodeURIComponent(edition.id)}${edition.metadata?.publication_mode === "partial" ? "&processing_status=eq.completed" : ""}&order=position.asc`,
      { headers }
    );
    if (!itemsResponse.ok) throw new Error(`Tartalomlekérdezés: HTTP ${itemsResponse.status}`);
    const items = await itemsResponse.json();

    const sourceIds = [...new Set(items.map(item => item.content_item_id).filter(Boolean))];
    if (sourceIds.length) {
      const sourceFilter = `in.(${sourceIds.join(",")})`;
      const sourceResponse = await fetch(
        `${supabaseUrl}/rest/v1/shard_content_items?select=id,title,summary,body,source_name,source_url,source_published_at,metadata&id=${encodeURIComponent(sourceFilter)}`,
        { headers }
      );
      if (sourceResponse.ok) {
        const sources = await sourceResponse.json();
        const sourceById = new Map(sources.map(source => [source.id, source]));

        // Image columns are schema extensions and are intentionally fetched
        // independently. A missing image_url or gallery_images column/grant
        // must never invalidate the core source lookup for the whole edition.
        for (const [field, select] of [
          ["image_url", "id,image_url"],
          ["gallery_images", "id,gallery_images"]
        ]) {
          try {
            const imageResponse = await fetch(
              `${supabaseUrl}/rest/v1/shard_content_items?select=${select}&id=${encodeURIComponent(sourceFilter)}`,
              { headers }
            );
            if (imageResponse.ok) {
              const imageRows = await imageResponse.json();
              imageRows.forEach(row => {
                const source = sourceById.get(row.id);
                if (source) source[field] = row[field] || (field === "gallery_images" ? [] : null);
              });
            } else {
              console.warn(`WORLD SHARDS optional ${field} unavailable:`, imageResponse.status);
            }
          } catch (imageError) {
            console.warn(`WORLD SHARDS optional ${field} lookup failed:`, imageError);
          }
        }

        items.forEach(item => {
          item.shard_content_items = sourceById.get(item.content_item_id) || null;
        });
      } else {
        // Edition rows already contain the display text and editor_note.
        // Source metadata only enriches images and citations; it must not
        // prevent the actual published articles from appearing.
        console.warn("WORLD SHARDS source metadata unavailable:", sourceResponse.status);
        items.forEach(item => { item.shard_content_items = null; });
      }
    }
    // A published edition can contain rows still marked pending/failed after
    // a partial editorial run. Keep those rows visible using their source text
    // instead of silently filtering the entire section out.
    items.forEach(item => {
      const source = getRelatedContent(item);
      if (!item.display_title) item.display_title = source?.title || "Feldolgozás alatt";
      if (!item.display_summary) item.display_summary = source?.summary || "";
      if (!item.display_body) item.display_body = source?.body || "";
    });

    try {
      await loadArticleRatings(items, headers, supabaseUrl);
    } catch (ratingError) {
      console.warn("WORLD SHARDS article ratings are temporarily unavailable:", ratingError);
      ratingHeaders = { ...headers, "x-reader-token": getVoterToken() };
      ratingApiUrl = supabaseUrl;
    }

    const formatted = formatEditionDate(edition.edition_date);
    if (dateNode) dateNode.textContent = formatted.toLocaleUpperCase("hu-HU");
    if (headerDate) headerDate.textContent = formatted.toLocaleUpperCase("hu-HU");
    const isPartial = edition.metadata?.publication_mode === "partial";
    const expectedCount = Number(edition.metadata?.expected_count || edition.metadata?.planned_item_count || items.length);
    if (countNode) countNode.textContent = isPartial
      ? `${items.length}/${expectedCount} TARTALOM · RÉSZLEGES KIADÁS`
      : `${items.length} TARTALOM · 14 ROVAT`;
    showStatus(
      isPartial ? "Részleges vészkiadás publikálva" : (edition.title || "A kiadás elérhető"),
      isPartial
        ? `${items.length}/${expectedCount} elkészült rovat jelent meg. A kvótakimerülés miatt hiányzó tartalmak nem kerültek publikálásra.`
        : (edition.introduction || "A kiválasztott kiadás betöltődött."),
      isPartial ? `PARTIAL PUBLISHED · ${items.length}/${expectedCount}` : `PUBLISHED · ${items.length} ITEMS`
    );
    const missingSections = edition.metadata?.missing_sections || {};
    renderAgora(items, missingSections);
    renderArticles(items, missingSections);
    renderArchive(publishedEditions);
    const agoraAnchor = ["#agora-hungary", "#agora-world"].includes(window.location.hash) ? document.querySelector(window.location.hash) : null;
    (agoraAnchor || document.querySelector("#edition"))?.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    console.error("WORLD SHARDS edition error:", error);
    showStatus("A kiválasztott kiadás most nem tölthető be", "A kiadás vagy a hozzá tartozó forrástartalmak lekérdezése hibát adott; próbáld újra később.", "EDITION · LOAD ERROR");
    renderAgora([]);
    renderArticles([]);
    if (sectionNav) sectionNav.replaceChildren(new Option("A rovatok most nem érhetők el", ""));
  }
}

async function loadPublishedEdition() {
  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";

  if (!supabaseUrl || !anonKey || supabaseUrl.includes("IDE_") || anonKey.includes("IDE_")) {
    showStatus("A Supabase-kapcsolat konfigurálásra vár", "A nyilvános adatkapcsolat beállítása hiányzik.", "F1 · CONFIG REQUIRED");
    renderAgora([]);
    renderArticles();
    if (archiveList) archiveList.replaceChildren(makeElement("p", "archive-empty", "Az archívumhoz adatbázis-kapcsolat szükséges."));
    return;
  }

  const headers = { apikey: anonKey, Authorization: `Bearer ${anonKey}`, Accept: "application/json" };

  try {
    showStatus("Kapcsolódás a kiadásokhoz", "A publikált lapszámok ellenőrzése folyamatban…");
    const editionsResponse = await fetch(
      `${supabaseUrl}/rest/v1/shard_editions?select=id,edition_date,title,introduction,status,metadata&status=eq.published&order=edition_date.desc&limit=365`,
      {
        headers: { ...headers, "Cache-Control": "no-cache", Pragma: "no-cache" },
        cache: "no-store"
      }
    );
    if (!editionsResponse.ok) throw new Error(`Kiadáslekérdezés: HTTP ${editionsResponse.status}`);
    publishedEditions = await editionsResponse.json();
    renderArchive(publishedEditions);

    if (!publishedEditions.length) {
      showStatus("Jelenleg nincs publikált napi kiadás", "A rendszer kapcsolata él. Amint egy kiadás published státuszt kap, itt automatikusan megjelenik. A piszkozatok nem nyilvánosak.", "SUPABASE · CONNECTED");
      renderAgora([]);
      renderArticles();
      if (countNode) countNode.textContent = "— TARTALOM · 14 ROVAT";
      return;
    }

    const requestedDate = new URLSearchParams(window.location.search).get("edition");
    const requestedEdition = requestedDate ? publishedEditions.find(x => x.edition_date === requestedDate) : null;
    await loadEdition(requestedEdition || publishedEditions[0]);
  } catch (error) {
    console.error("WORLD SHARDS Supabase error:", error);
    showStatus("A kiadások most nem tölthetők be", "A Supabase-kapcsolat vagy az anon olvasási jogosultság ellenőrzést igényel. A piszkozatok ettől függetlenül nem kerülnek nyilvánosságra.", "SUPABASE · CONNECTION ERROR");
    renderArticles();
    if (archiveList) archiveList.replaceChildren(makeElement("p", "archive-empty", "Az archívum most nem érhető el."));
  }
}

if (reader) {
  reader.querySelector(".reader-close")?.addEventListener("click", () => reader.close());
  reader.addEventListener("click", event => {
    if (event.target === reader) reader.close();
  });
}

async function startManualSectionRecovery(sectionCode, sectionLabel, button, requestedEditionDate) {
  if (!button || button.disabled) return;
  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";
  const editionDate = requestedEditionDate || activeRecoveryEditionDate || publishedEditions.find(item => item.id === activeEditionId)?.edition_date;
  if (!supabaseUrl || !anonKey || !editionDate) {
    showStatus("A rovat-helyreállítás nem érhető el", "Hiányzik a kiadás vagy a Supabase-kapcsolat.", "SECTION RECOVERY · CONFIG ERROR");
    return;
  }
  button.disabled = true;
  button.textContent = sectionLabel.toUpperCase() + " · ÚJRAGENERÁLÁS…";
  try {
    const response = await fetch(`${supabaseUrl}/functions/v1/manual-section-recovery`, {
      method: "POST",
      headers: {
        apikey: anonKey,
        Authorization: `Bearer ${anonKey}`,
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ edition_date: editionDate, section_code: sectionCode }),
      cache: "no-store"
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `A rovat-helyreállítás nem indítható (HTTP ${response.status}).`);
    button.textContent = sectionLabel.toUpperCase() + " · ELINDÍTVA";
    showStatus(
      sectionLabel + " helyreállítása folyamatban",
      "Csak a kiválasztott rovat készül újra. Sikeres feldolgozás után a rovat külön e-mailben is kiküldésre kerül.",
      "SECTION RECOVERY · DISPATCHED"
    );
  } catch (error) {
    button.disabled = false;
    button.textContent = "ROVAT ÚJRAGENERÁLÁSA · " + sectionLabel.toUpperCase();
    showStatus("A rovat-helyreállítás nem indult el", error.message || "Ismeretlen hiba.", "SECTION RECOVERY · ERROR");
  }
}

function createSectionRecoveryButton(sectionCode, sectionLabel) {
  const button = makeElement("button", "manual-section-recovery-button", "ROVAT ÚJRAGENERÁLÁSA · " + sectionLabel.toUpperCase());
  const requestedEditionDate = activeRecoveryEditionDate;
  button.type = "button";
  button.addEventListener("click", () => startManualSectionRecovery(sectionCode, sectionLabel, button, requestedEditionDate));
  return button;
}

async function refreshDraftRecoveryPanel() {
  if (!draftRecoveryPanel || !draftRecoveryList) return;
  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";
  if (!supabaseUrl || !anonKey) {
    draftRecoveryPanel.hidden = true;
    return;
  }
  try {
    const response = await fetch(`${supabaseUrl}/functions/v1/manual-section-recovery`, {
      method: "GET",
      headers: { apikey: anonKey, Authorization: `Bearer ${anonKey}`, Accept: "application/json" },
      cache: "no-store"
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const state = await response.json();

    if (state.editionStatus === "published") {
      draftRecoveryPanel.hidden = true;
      const todayEdition = publishedEditions.find(item => item.edition_date === state.editionDate);
      if (!todayEdition) {
        await loadPublishedEdition();
      } else {
        const previousMissing = JSON.stringify(todayEdition.metadata?.missing_sections || {});
        const nextMissing = JSON.stringify(state.missingSections || {});
        if (previousMissing !== nextMissing || activeEditionId !== todayEdition.id) {
          todayEdition.metadata = {
            ...(todayEdition.metadata || {}),
            missing_sections: state.missingSections || {},
            publication_mode: Object.keys(state.missingSections || {}).length ? "partial" : "full",
          };
          await loadEdition(todayEdition);
        }
      }
      return;
    }
    if (state.editionStatus !== "draft" || !state.missingSections || !Object.keys(state.missingSections).length) {
      draftRecoveryPanel.hidden = true;
      return;
    }

    activeRecoveryEditionDate = state.editionDate;
    draftRecoveryList.replaceChildren();
    Object.keys(state.missingSections).forEach(sectionCode => {
      const section = sections.find(item => item[1] === sectionCode);
      const sectionLabel = sectionCode === "agora" ? "AGORA · MAGYAR + NEMZETKÖZI" : (section?.[2] || sectionCode.toUpperCase());
      const card = makeElement("article", "draft-recovery-item");
      card.append(makeElement("strong", "draft-recovery-item-title", sectionLabel));
      card.append(makeElement("p", "draft-recovery-item-copy",
        sectionCode === "agora"
          ? "Az AGORA két része egyetlen rovat. A helyreállítás mindkét részt együtt kezeli."
          : "Ez a rovat nem ment át az automatikus feldolgozáson. A többi rovat újragenerálása nélkül javítható."
      ));
      card.append(createSectionRecoveryButton(sectionCode, sectionLabel));
      draftRecoveryList.append(card);
    });
    draftRecoveryPanel.hidden = false;
  } catch (error) {
    console.warn("WORLD SHARDS draft recovery status unavailable:", error);
    draftRecoveryPanel.hidden = true;
  }
}

async function refreshPartialPublishAvailability() {
  if (!manualPartialPublishButton) return;
  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";
  if (!supabaseUrl || !anonKey) {
    manualPartialPublishButton.hidden = true;
    return;
  }
  try {
    const response = await fetch(`${supabaseUrl}/functions/v1/manual-partial-publish`, {
      method: "GET",
      headers: { apikey: anonKey, Authorization: `Bearer ${anonKey}`, Accept: "application/json" },
      cache: "no-store"
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const state = await response.json();
    if (
      state.editionStatus === "published" &&
      state.requestStatus === "published" &&
      activeEditionId &&
      !partialEditionReloaded
    ) {
      partialEditionReloaded = true;
      await loadPublishedEdition();
    }
    const available = state.eligible === true;
    manualPartialPublishButton.hidden = !available;
    if (available) {
      manualPartialPublishButton.disabled = false;
      manualPartialPublishButton.textContent =
        `ELKÉSZÜLT KIADÁS KÉZI PUBLIKÁLÁSA · ${state.completedCount}/${state.expectedCount}`;
    }
  } catch (error) {
    console.warn("WORLD SHARDS partial publish status unavailable:", error);
    manualPartialPublishButton.hidden = true;
  }
}

async function startManualPartialPublish() {
  if (!manualPartialPublishButton || manualPartialPublishButton.disabled) return;
  const confirmed = window.confirm(
    "A Groq, a Gemini és a Cloudflare AI napi kvótája is kimerült. Kézzel publikálod a már elkészült rovatokat? A hiányzó elemek nem generálódnak újra."
  );
  if (!confirmed) return;

  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";
  manualPartialPublishButton.disabled = true;
  manualPartialPublishButton.textContent = "KÉZI PUBLIKÁLÁS INDÍTÁSA…";
  try {
    const response = await fetch(`${supabaseUrl}/functions/v1/manual-partial-publish`, {
      method: "POST",
      headers: {
        apikey: anonKey,
        Authorization: `Bearer ${anonKey}`,
        "Content-Type": "application/json"
      },
      body: "{}",
      cache: "no-store"
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || `A kézi publikálás nem indítható (HTTP ${response.status}).`);
    manualPartialPublishButton.textContent = "A KÉZI PUBLIKÁLÁS ELINDULT";
    showStatus(
      "Részleges kiadás publikálása folyamatban",
      `${result.completedCount || "Az elkészült"} / ${result.expectedCount ?? "ismeretlen számú"} tartalom publikálása indul. A hiányzó tartalmak nem kerülnek újragenerálásra.`,
      "MANUAL PARTIAL PUBLISH · DISPATCHED"
    );
  } catch (error) {
    manualPartialPublishButton.disabled = false;
    await refreshPartialPublishAvailability();
    showStatus("A kézi vészpublikálás nem indult el", error.message || "Ismeretlen hiba.", "MANUAL PARTIAL PUBLISH · ERROR");
  }
}

async function startManualEdition() {
  if (!manualDispatchButton || manualDispatchButton.disabled) return;
  const confirmed = window.confirm("Elindítod a mai WORLD SHARDS teljes napi gyűjtési, feldolgozási és publikálási folyamatát? A mai napon csak egy kézi indítás engedélyezett.");
  if (!confirmed) return;

  const config = window.WORLD_SHARDS_CONFIG || {};
  const supabaseUrl = (config.supabaseUrl || "").replace(/\/$/, "");
  const anonKey = config.supabaseAnonKey || "";
  if (!supabaseUrl || !anonKey) {
    showStatus("A kézi indítás nem érhető el", "A nyilvános Supabase-kapcsolat nincs konfigurálva.", "MANUAL RUN · CONFIG ERROR");
    return;
  }

  manualDispatchButton.disabled = true;
  manualDispatchButton.textContent = "INDÍTÁS FOLYAMATBAN…";
  showStatus("Kézi indítás elküldése", "Kapcsolódás a napi kiadás automatizmusához…", "MANUAL RUN · SENDING");
  try {
    const response = await fetch(`${supabaseUrl}/functions/v1/manual-edition-dispatch`, {
      method: "POST",
      headers: {
        apikey: anonKey,
        Authorization: `Bearer ${anonKey}`,
        "Content-Type": "application/json"
      },
      body: "{}",
      cache: "no-store"
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      if (result.code === "MANUAL_DISPATCH_NOT_CONFIGURED") {
        manualDispatchButton.disabled = false;
        manualDispatchButton.textContent = "MAI KIADÁS INDÍTÁSA";
      } else {
        manualDispatchButton.disabled = false;
        manualDispatchButton.textContent = "PRÓBÁLD ÚJRA";
      }
      throw new Error(result.error || `A kézi indítás nem sikerült (HTTP ${response.status}).`);
    }
    manualDispatchButton.textContent = "A MAI INDÍTÁS ELKÜLDVE";
    showStatus(
      "A mai kiadás indítása sikeres",
      result.alreadyRequested
        ? "A mai kézi indítás már korábban el lett küldve. A napi folyamat nem indul el még egyszer."
        : "A teljes napi gyűjtési és publikálási folyamat elindult. A megjelenés a feldolgozás és publikálás befejezése után frissül.",
      "MANUAL RUN · DISPATCHED"
    );
  } catch (error) {
    console.error("WORLD SHARDS manual dispatch error:", error);
    if (!manualDispatchButton.disabled) {
      manualDispatchButton.textContent = "MAI KIADÁS INDÍTÁSA";
    }
    showStatus("A kézi indítás nem sikerült", error.message || "Ismeretlen hiba történt.", "MANUAL RUN · ERROR");
  }
}

if (manualDispatchButton) {
  manualDispatchButton.addEventListener("click", startManualEdition);
}
if (manualPartialPublishButton) {
  manualPartialPublishButton.addEventListener("click", startManualPartialPublish);
  refreshPartialPublishAvailability();
  window.setInterval(refreshPartialPublishAvailability, 45000);
}

if (yearNode) yearNode.textContent = new Date().getFullYear();
loadPublishedEdition();
refreshDraftRecoveryPanel();
window.setInterval(refreshDraftRecoveryPanel, 45000);
