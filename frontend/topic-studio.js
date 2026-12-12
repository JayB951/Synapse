(() => {
  let sections = [];

  const $ = (selector) => document.querySelector(selector);
  const config = window.WORLD_SHARDS_CONFIG || {};
  const base = String(config.supabaseUrl || "").replace(/\/$/, "");
  const anon = config.supabaseAnonKey || "";
  const endpoint = base + "/functions/v1/manual-topic-studio";
  let selectedCode = "agora_hungary";
  let topics = [];
  let articles = [];
  let operations = [];
  let usageRows = [];
  let quotaRows = [];
  let currentArticle = null;
  let busy = false;
  let refreshInFlight = false;
  let refreshQueued = false;
  let operationPollTimer = null;

  function status(title, message, code = "MANUAL MODE") {
    $("#studio-status-title").textContent = title;
    $("#studio-status-text").textContent = message;
    $("#studio-status-code").textContent = code;
  }

  function headers(json = false) {
    const value = { apikey: anon, Authorization: "Bearer " + anon, Accept: "application/json" };
    if (json) value["Content-Type"] = "application/json";
    return value;
  }

  async function rest(table, query) {
    const response = await fetch(base + "/rest/v1/" + table + "?" + query, {
      headers: headers(), cache: "no-store"
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error("Supabase " + table + " HTTP " + response.status + ": " + detail.slice(0, 250));
    }
    return response.json();
  }

  async function invoke(payload) {
    const response = await fetch(endpoint, {
      method: "POST", headers: headers(true), body: JSON.stringify(payload), cache: "no-store"
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "A művelet nem indítható (HTTP " + response.status + ").");
    return result;
  }

  function el(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined && value !== null) node.textContent = String(value);
    return node;
  }

  function safeLink(url, label) {
    if (!url) return null;
    try {
      const parsed = new URL(url);
      if (parsed.protocol !== "https:") return null;
      const link = el("a", "topic-source-link", label || parsed.hostname);
      link.href = parsed.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      return link;
    } catch (_) { return null; }
  }

  function renderSections(filter = "") {
    const list = $("#section-list");
    list.replaceChildren();
    const needle = filter.trim().toLocaleLowerCase("hu");
    let lastGroup = "";
    sections.filter((section) => section[1].toLocaleLowerCase("hu").includes(needle) ||
      section[2].toLocaleLowerCase("hu").includes(needle)).forEach((section) => {
      if (section[2] !== lastGroup) {
        list.append(el("div", "section-group-label", section[2]));
        lastGroup = section[2];
      }
      const button = el("button", "section-choice" + (section[0] === selectedCode ? " active" : ""));
      button.type = "button";
      button.dataset.code = section[0];
      button.append(el("span", "section-choice-name", section[1]));
      button.append(el("span", "section-choice-arrow", "↗"));
      button.addEventListener("click", () => selectSection(section[0]));
      list.append(button);
    });
  }

  function selectSection(code) {
    selectedCode = code;
    const section = sections.find((item) => item[0] === code);
    if (!section) return;
    $("#selected-section-group").textContent = section[2];
    $("#selected-section-name").textContent = section[1];
    $("#selected-section-description").textContent = section[3];
    $("#selected-section-code").textContent = code;
    const dinosaur = code === "world_explorer_dinosaurs";
    $("#collect-button").disabled = busy;
    $("#collect-button").textContent = dinosaur ? "DINÓTÉMÁK GYŰJTÉSE" : "TÉMÁK GYŰJTÉSE";
    $("#collector-description").textContent = dinosaur
      ? "RESTasaurus: 1–10 különálló dinoszaurusz-téma, képadatokkal és licencinformációkkal. A gyűjtés nem generál cikket."
      : "Kézi forrásgyűjtés a kiválasztott rovat saját forrásaiból. A gyűjtés csak témákat ment, cikket nem generál.";
    renderSections($("#section-search").value);
    refreshData();
  }

  function renderTopics() {
    const list = $("#topic-list");
    list.replaceChildren();
    const needle = ($("#topic-search")?.value || "").trim().toLocaleLowerCase("hu");
    const visibleTopics = topics.filter((topic) => [topic.title, topic.summary, topic.source_name].join(" ").toLocaleLowerCase("hu").includes(needle));
    $("#topic-count").textContent = topics.length + " TÉMA";
    if (!topics.length) {
      list.append(el("p", "empty-state", "Ebben a rovatban még nincs téma. Rögzíts egyet kézzel, vagy indítsd el a támogatott gyűjtőt."));
      return;
    }
    if (!visibleTopics.length) {
      list.append(el("p", "empty-state", "Nincs a keresésnek megfelelő téma."));
      return;
    }
    visibleTopics.forEach((topic) => {
      const card = el("article", "topic-card");
      const top = el("div", "topic-card-top");
      top.append(el("span", "topic-state", String(topic.status || "candidate").toUpperCase()));
      top.append(el("span", "topic-date", topic.collected_at ? new Date(topic.collected_at).toLocaleString("hu-HU") : ""));
      card.append(top);
      card.append(el("h4", "topic-card-title", topic.title));
      if (topic.summary) card.append(el("p", "topic-card-summary", topic.summary));
      const source = safeLink(topic.source_url, topic.source_name || "Forrás megnyitása");
      if (source) card.append(source);
      if (topic.topic_metadata && Object.keys(topic.topic_metadata).length) {
        const metadata = topic.topic_metadata;
        const facts = [metadata.temporal_range, metadata.diet, metadata.locomotion_type].filter(Boolean).join(" · ");
        if (facts) card.append(el("p", "topic-facts", facts));
      }
      const actions = el("div", "topic-card-actions");
      const generate = el("button", "studio-primary-button", "CIKK GENERÁLÁSA");
      generate.type = "button";
      generate.disabled = busy;
      generate.addEventListener("click", () => startGeneration(topic));
      actions.append(generate);
      card.append(actions);
      list.append(card);
    });
  }

  function renderArticles() {
    const list = $("#article-list");
    list.replaceChildren();
    $("#article-count").textContent = articles.length + " CIKK";
    if (!articles.length) {
      list.append(el("p", "empty-state", "Még nincs generált cikk ehhez a rovathoz."));
      return;
    }
    articles.forEach((article) => {
      const card = el("article", "article-version-card");
      const top = el("div", "article-version-top");
      top.append(el("span", "article-version-number", "VERZIÓ " + article.version));
      top.append(el("span", "quality-state " + (article.quality_status || "pending"), String(article.quality_status || "pending").replaceAll("_", " ").toUpperCase()));
      top.append(el("span", "article-lifecycle-state", String(article.status || "draft").replaceAll("_", " ").toUpperCase()));
      card.append(top);
      card.append(el("h4", "article-version-title", article.title));
      card.append(el("p", "article-version-summary", article.summary));
      const meta = [article.provider, article.model].filter(Boolean).join(" · ");
      if (meta) card.append(el("p", "article-model-meta", meta));
      const actions = el("div", "article-card-actions");
      const open = el("button", "studio-secondary-button", "CIKK MEGNYITÁSA");
      open.type = "button";
      open.addEventListener("click", () => openArticle(article));
      actions.append(open);
      const quality = el("button", "studio-secondary-button", "MINŐSÉGKAPU FUTTATÁSA");
      quality.type = "button";
      quality.disabled = busy;
      quality.addEventListener("click", () => startQualityCheck(article));
      actions.append(quality);
      card.append(actions);
      list.append(card);
    });
  }

  function openArticle(article) {
    currentArticle = article;
    $("#reader-meta").textContent = "VERZIÓ " + article.version + " · " + (article.quality_status || "pending") + " · " + (article.status || "draft");
    $("#reader-title").textContent = article.title || "";
    const imageBox = $("#reader-image");
    imageBox.replaceChildren();
    if (article.image_url && /^https:\/\//i.test(article.image_url)) {
      const image = el("img", "reader-article-image");
      image.src = article.image_url;
      image.alt = article.title || "World Shards illusztráció";
      image.loading = "lazy";
      image.referrerPolicy = "no-referrer";
      imageBox.append(image);
    }
    $("#reader-summary").textContent = article.summary || "";
    $("#reader-body").textContent = article.body || "";
    const attribution = $("#reader-attribution");
    attribution.replaceChildren();
    const source = article.source_attribution || {};
    attribution.append(el("strong", "", source.source_name || "Forrásadat"));
    const link = safeLink(source.source_url, source.source_url || "Forrás");
    if (link) attribution.append(link);
    const imageInfo = source.attribution && source.attribution.image;
    if (imageInfo) {
      attribution.append(el("p", "", "Kép szerzője: " + (imageInfo.author || "nincs megadva") +
        " · Licenc: " + (imageInfo.license || "nincs megadva")));
    }
    $("#reader-review-note").value = article.human_review_note || "";
    $("#reader-approve").hidden = article.status !== "ready_for_review";
    $("#reader-reject").hidden = article.status !== "ready_for_review";
    $("#reader-publish").hidden = article.status !== "approved";
    $("#reader-edit").hidden = article.status === "published";
    const report = article.quality_report || {};
    if (Array.isArray(report.issues) && report.issues.length) {
      attribution.append(el("p", "quality-issues", "Minőségkapu: " + report.issues.join(" ")));
    }
    $("#studio-reader").showModal();
  }

  function editCurrentArticle() {
    if (!currentArticle) return;
    $("#editor-title").value = currentArticle.title || "";
    $("#editor-summary").value = currentArticle.summary || "";
    $("#editor-body").value = currentArticle.body || "";
    $("#article-editor").showModal();
  }

  async function submitArticleRevision(event) {
    event.preventDefault();
    if (busy || !currentArticle) return;
    const values = Object.fromEntries(new FormData(event.currentTarget).entries());
    busy = true; selectBusy();
    try {
      const result = await invoke({
        action:"revise_article", section_code:selectedCode, article_id:currentArticle.id,
        title:values.title, summary:values.summary, body:values.body,
      });
      $("#article-editor").close();
      status("Új cikkverzió mentve", "Verzió: "+result.article.version+". Futtasd újra a minőségkaput.", "REVISION · SAVED");
      await refreshData();
      const saved=articles.find((item)=>item.id===result.article.id);
      if(saved) openArticle(saved);
    } catch(error) { status("A cikkverzió mentése nem sikerült",error.message,"REVISION · ERROR"); }
    finally { busy=false; selectBusy(); }
  }

  async function reviewArticle(action) {
    if (busy || !currentArticle) return;
    busy=true; selectBusy();
    try {
      const result=await invoke({
        action, section_code:selectedCode, article_id:currentArticle.id,
        review_note:$("#reader-review-note").value,
      });
      status(result.message || "A szerkesztői döntés elmentve.", "", "REVIEW · SAVED");
      await refreshData();
      const updated=articles.find((item)=>item.id===currentArticle.id);
      if(updated) openArticle(updated);
    } catch(error) { status("A szerkesztői döntés nem sikerült",error.message,"REVIEW · ERROR"); }
    finally { busy=false; selectBusy(); }
  }

  async function publishArticle() {
    if (busy || !currentArticle) return;
    busy=true; selectBusy();
    try {
      const result=await invoke({action:"publish_article",section_code:selectedCode,article_id:currentArticle.id});
      status(result.message || "A cikk publikáltnak jelölve a tárban.", "", "PUBLISHED · SAVED");
      await refreshData();
      const updated=articles.find((item)=>item.id===currentArticle.id);
      if(updated) openArticle(updated);
    } catch(error) { status("A publikálási állapot mentése nem sikerült",error.message,"PUBLISH · ERROR"); }
    finally { busy=false; selectBusy(); }
  }

  function renderQuota() {
    const list=$("#quota-list");
    list.replaceChildren();
    if(!quotaRows.length) {
      list.append(el("p","empty-state","A keretadatok most nem érhetők el. A tokenfelhasználás ettől még látható."));
      return;
    }
    const number=(value)=>Number(value||0).toLocaleString("hu-HU");
    quotaRows.forEach((row)=>{
      const card=el("div","quota-row");
      const heading=el("div","quota-row-heading");
      heading.append(el("strong","",String(row.provider||"").toUpperCase()));
      heading.append(el("span","quota-share",Math.round(Number(row.share||0)*100)+"% alaprészesedés"));
      card.append(heading);
      if(row.configured) {
        card.append(el("p","quota-values","Teljes napi felhasználás: "+number(row.used)+" / "+number(row.budget)+" token"));
        card.append(el("p","quota-remaining","Ehhez a rovatcsoporthoz most elérhető: "+number(row.remaining)+" token · védett tartalék: "+number(row.protected_reserve_remaining)));
        card.append(el("p","quota-hint","A rovatok közös keretet használnak; az alaprészesedés nem kemény limit, a fel nem használt keret átjárható."));
      } else {
        card.append(el("p","quota-values","Nincs alkalmazásszintű keret beállítva."));
        card.append(el("p","quota-remaining","A szolgáltató saját ingyenes kvótája érvényes; a rovatok között nincs mesterséges tokenlimit."));
      }
      list.append(card);
    });
  }

  function renderUsage() {
    const list = $("#usage-list");
    list.replaceChildren();
    const calls = usageRows.reduce((total, row) => total + Number(row.api_calls || 0), 0);
    $("#usage-count").textContent = calls + " HÍVÁS";
    if (!usageRows.length) {
      list.append(el("p", "empty-state", "Ehhez a rovathoz még nincs rögzített AI-használat."));
      return;
    }
    const number = (value) => Number(value || 0).toLocaleString("hu-HU");
    usageRows.forEach((row) => {
      const card = el("div", "usage-row");
      const heading = el("div", "usage-row-heading");
      heading.append(el("strong", "", String(row.provider || "").toUpperCase() + " · " + (row.model || "")));
      heading.append(el("span", "usage-date", row.edition_date || ""));
      card.append(heading);
      card.append(el("p", "usage-tokens", number(row.total_tokens) + " token összesen · " +
        number(row.input_tokens) + " be · " + number(row.output_tokens) + " ki"));
      card.append(el("p", "usage-meta", number(row.api_calls) + " API-hívás · " +
        number(row.estimated_calls) + " becsült · " + number(row.unknown_usage_calls) + " ismeretlen"));
      list.append(card);
    });
  }

  function renderOperations() {
    const list = $("#operation-list");
    list.replaceChildren();
    if (!operations.length) {
      list.append(el("p", "empty-state", "Még nem indult művelet."));
      return;
    }
    operations.forEach((operation) => {
      const row = el("div", "operation-row");
      const info = el("div", "operation-row-info");
      const labels = {collect_topics:"TÉMAGYŰJTÉS",generate_article:"CIKKGENERÁLÁS",quality_check:"MINŐSÉGELLENŐRZÉS",revise_article:"ÚJ CIKKVERZIÓ",approve_article:"JÓVÁHAGYÁS",reject_article:"ELUTASÍTÁS",publish_article:"PUBLIKÁLÁS"};
      const action = labels[operation.operation_type] || "MŰVELET";
      info.append(el("strong", "", action + " · " + (sections.find((s) => s[0] === operation.section_code)?.[1] || operation.section_code)));
      info.append(el("span", "operation-time", new Date(operation.created_at).toLocaleString("hu-HU")));
      row.append(info);
      row.append(el("span", "operation-state " + operation.status, String(operation.status).toUpperCase()));
      list.append(row);
    });
  }

  function scheduleOperationPoll() {
    const pending = operations.some((operation) => operation.status === "queued" || operation.status === "running");
    if (!pending || operationPollTimer) return;
    operationPollTimer = window.setTimeout(async () => {
      operationPollTimer = null;
      await refreshData();
    }, 5000);
  }

  async function refreshData() {
    if (refreshInFlight) {
      refreshQueued = true;
      return;
    }
    refreshInFlight = true;
    const requestedSection = selectedCode;
    if (!base || !anon) {
      status("Kapcsolati beállítás hiányzik", "A nyilvános Supabase URL vagy publishable key nincs konfigurálva.", "CONFIG ERROR");
      refreshInFlight = false;
      return;
    }
    try {
      const [topicRows, articleRows, operationRows, usage] = await Promise.all([
        rest("shard_topics", "select=id,section_code,title,summary,source_name,source_url,status,collected_at,topic_metadata&section_code=eq." + encodeURIComponent(requestedSection) + "&order=collected_at.desc&limit=100"),
        rest("shard_articles", "select=id,topic_id,section_code,version,title,summary,body,image_url,source_attribution,provider,model,quality_status,quality_report,human_review_status,human_reviewed_at,human_review_note,status,published_at,created_at&section_code=eq." + encodeURIComponent(requestedSection) + "&order=created_at.desc&limit=100"),
        rest("shard_content_operation_status", "select=id,operation_type,section_code,topic_id,article_id,status,started_at,completed_at,created_at,updated_at&order=created_at.desc&limit=15"),
        rest("shard_ai_usage_public_summary", "select=edition_date,section_code,provider,model,api_calls,input_tokens,output_tokens,total_tokens,unknown_usage_calls,estimated_calls&section_code=eq." + encodeURIComponent(requestedSection) + "&order=edition_date.desc&limit=10")
      ]);
      if (requestedSection !== selectedCode) {
        refreshQueued = true;
        return;
      }
      topics = topicRows || [];
      articles = articleRows || [];
      operations = operationRows || [];
      usageRows = usage || [];
      try {
        const quota=await invoke({action:"quota_status",section_code:requestedSection});
        quotaRows=quota.providers || [];
      } catch(error) { quotaRows=[]; }
      renderTopics(); renderArticles(); renderOperations(); renderUsage(); renderQuota();
      status("Topic Studio csatlakoztatva", "A kiválasztott rovat témái és cikkei betöltődtek.", "MANUAL MODE · READY");
    } catch (error) {
      if (requestedSection !== selectedCode) {
        refreshQueued = true;
      } else {
        status("A tématár nem érhető el", error.message, "SUPABASE · ERROR");
        $("#topic-list").replaceChildren(el("p", "empty-state", "A tématár nem olvasható. Ellenőrizd, hogy a Topic Studio adatbázis-migráció telepítve van-e."));
        $("#article-list").replaceChildren(el("p", "empty-state", "A cikklista nem olvasható."));
      }
    } finally {
      refreshInFlight = false;
      if (refreshQueued) {
        refreshQueued = false;
        void refreshData();
      } else {
        scheduleOperationPoll();
      }
    }
  }

  async function startCollection() {
    if (busy) return;
    busy = true; selectBusy();
    try {
      const count = Number($("#collection-count").value);
      const result = await invoke({ action: "collect_topics", section_code: selectedCode, count });
      status("A rovat témagyűjtése elindult", "Műveletazonosító: " + result.operation_id, "COLLECTION · QUEUED");
      await refreshData();
    } catch (error) { status("A témagyűjtés nem indult el", error.message, "COLLECTION · ERROR"); }
    finally { busy = false; selectBusy(); }
  }

  async function startGeneration(topic) {
    if (busy) return;
    busy = true; selectBusy();
    try {
      const result = await invoke({ action: "generate_article", section_code: selectedCode, topic_id: topic.id });
      status("Cikkgenerálás elindult", "A kiválasztott téma feldolgozása. Művelet: " + result.operation_id, "GENERATION · QUEUED");
      await refreshData();
    } catch (error) { status("A cikkgenerálás nem indult el", error.message, "GENERATION · ERROR"); }
    finally { busy = false; selectBusy(); }
  }

  async function startQualityCheck(article) {
    if (busy) return;
    busy = true; selectBusy();
    try {
      const result = await invoke({ action: "quality_check", section_code: selectedCode, article_id: article.id });
      status("Minőségellenőrzés elindult", "A kiválasztott cikk külön ellenőrzése. Művelet: " + result.operation_id, "QUALITY · QUEUED");
      await refreshData();
    } catch (error) { status("A minőségellenőrzés nem indult el", error.message, "QUALITY · ERROR"); }
    finally { busy = false; selectBusy(); }
  }

  function selectBusy() {
    $("#collect-button").disabled = busy;
    $("#refresh-button").disabled = busy;
    document.querySelectorAll(".topic-card-actions button, .article-card-actions button, .reader-actions button").forEach((button) => button.disabled = busy);
    $("#article-editor-form").querySelector("button[type=submit]").disabled = busy;
    $("#manual-topic-form").querySelector("button").disabled = busy;
  }

  async function saveManualTopic(event) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form).entries());
    busy = true; selectBusy();
    try {
      const result = await invoke({
        action: "create_topic", section_code: selectedCode,
        title: values.title, summary: values.summary,
        source_name: values.source_name, source_url: values.source_url
      });
      form.reset();
      form.querySelector('[name="source_name"]').value = "Kézi rögzítés";
      status("A téma elmentve", "A tématár új eleme: " + result.topic.title, "TOPIC · SAVED");
      await refreshData();
    } catch (error) { status("A téma mentése nem sikerült", error.message, "TOPIC · ERROR"); }
    finally { busy = false; selectBusy(); }
  }

  $("#section-search").addEventListener("input", (event) => renderSections(event.target.value));
  $("#topic-search").addEventListener("input", renderTopics);
  $("#collect-button").addEventListener("click", startCollection);
  $("#manual-topic-form").addEventListener("submit", saveManualTopic);
  $("#refresh-button").addEventListener("click", refreshData);
  $("#reader-close").addEventListener("click", () => $("#studio-reader").close());
  $("#reader-edit").addEventListener("click", editCurrentArticle);
  $("#reader-approve").addEventListener("click", () => reviewArticle("approve_article"));
  $("#reader-reject").addEventListener("click", () => reviewArticle("reject_article"));
  $("#reader-publish").addEventListener("click", publishArticle);
  $("#article-editor-form").addEventListener("submit", submitArticleRevision);
  $("#editor-close").addEventListener("click", () => $("#article-editor").close());
  $("#studio-reader").addEventListener("click", (event) => {
    if (event.target === $("#studio-reader")) $("#studio-reader").close();
  });
  $("#year").textContent = new Date().getFullYear();
  async function loadCatalogue() {
    const response = await fetch("sections.json", { cache: "no-store" });
    if (!response.ok) throw new Error("A rovatkatalógus nem tölthető be.");
    const catalogue = await response.json();
    sections = catalogue.map((item) => [item.code, item.name, item.group, item.description]);
    if (!sections.length) throw new Error("A rovatkatalógus üres.");
    if (!sections.some((item) => item[0] === selectedCode)) selectedCode = sections[0][0];
    renderSections();
    selectSection(selectedCode);
  }

  loadCatalogue().catch((error) => status("A rovatkatalógus nem érhető el", error.message, "CATALOGUE · ERROR"));
  // Polling observes operation state only; it never starts a content operation.
  window.setInterval(() => { if (sections.length) refreshData(); }, 20000);
})();