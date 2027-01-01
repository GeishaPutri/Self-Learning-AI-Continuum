const state = { view: "chat", providers: [], memory: [], analytics: null, pending: false };
const $ = (selector) => document.querySelector(selector);
const toast = $("#toast");

function escapeHtml(value) {
  const element = document.createElement("div");
  element.textContent = String(value ?? "");
  return element.innerHTML;
}

function notify(text) {
  toast.textContent = text;
  toast.classList.add("show");
  clearTimeout(notify.timer);
  notify.timer = setTimeout(() => toast.classList.remove("show"), 2600);
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers ?? {}) },
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "Request failed.");
  return payload;
}

function markdown(text) {
  const escaped = escapeHtml(text);
  return escaped
    .replace(/```([a-z0-9_-]*)\n([\s\S]*?)```/gi, '<pre><code class="language-$1">$2</code></pre>')
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>")
    .replace(/^### (.+)$/gm, "<h3>$1</h3>")
    .replace(/^## (.+)$/gm, "<h2>$1</h2>")
    .replace(/\n/g, "<br>");
}

function appendMessage(role, content, meta = "", interactionId = "") {
  const article = document.createElement("article");
  article.className = `message ${role}`;
  const feedback = role === "assistant" && interactionId
    ? `<div class="feedback-row"><span>Learning signal</span>
        <button data-rating="positive" data-id="${escapeHtml(interactionId)}">Useful</button>
        <button data-rating="negative" data-id="${escapeHtml(interactionId)}">Not useful</button>
       </div>`
    : "";
  article.innerHTML = `
    <div class="message-avatar">${role === "user" ? "YOU" : "C"}</div>
    <div>
      <div class="message-content">${role === "assistant" ? markdown(content) : escapeHtml(content)}</div>
      ${meta ? `<div class="message-meta">${escapeHtml(meta)}</div>` : ""}
      ${feedback}
    </div>`;
  $("#messages").append(article);
  article.querySelectorAll("[data-rating]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await request("/api/feedback", {
          method: "POST",
          body: JSON.stringify({ id: button.dataset.id, rating: button.dataset.rating }),
        });
        button.parentElement.textContent = "Learning signal saved.";
        notify("Memory reinforcement recorded.");
        loadAnalytics();
      } catch (error) {
        notify(error.message);
      }
    });
  });
  $("#messages").scrollTop = $("#messages").scrollHeight;
  return article;
}

function setView(view) {
  state.view = view;
  document.querySelectorAll(".view").forEach((element) => element.classList.toggle("active", element.id === `${view}-view`));
  document.querySelectorAll(".nav-item").forEach((element) => element.classList.toggle("active", element.dataset.view === view));
  const labels = {
    chat: "AI CHAT", history: "CONVERSATIONS", memory: "AI MEMORY", knowledge: "KNOWLEDGE BASE",
    learning: "LEARNING ACTIVITY", feedback: "FEEDBACK ANALYSIS",
    providers: "MODEL PROVIDERS", analytics: "LEARNING ANALYTICS", monitor: "PERFORMANCE", settings: "SETTINGS",
  };
  const titles = {
    chat: "AI Chat Workspace", history: "Conversation History", memory: "AI Memory Management",
    knowledge: "Knowledge Base", learning: "Learning Activity", feedback: "Feedback Analysis",
    providers: "Model Provider Management", analytics: "Learning Analytics",
    monitor: "Performance Monitoring", settings: "Application Settings",
  };
  $("#breadcrumb").textContent = labels[view];
  $("#view-title").textContent = titles[view];
  if (view === "history") loadHistory();
  if (view === "memory") loadMemory();
  if (view === "knowledge") loadKnowledge();
  if (view === "learning") loadLearning();
  if (view === "feedback") loadFeedback();
  if (view === "providers") loadProviders();
  if (view === "analytics") loadAnalytics();
  if (view === "monitor") loadMonitor();
}

document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => setView(button.dataset.view)));

async function sendPrompt(value) {
  const text = value.trim();
  const providerId = $("#provider-select").value;
  if (!text || state.pending) return;
  if (!providerId) {
    notify("Configure and select a model provider first.");
    setView("providers");
    return;
  }
  document.querySelector(".welcome")?.remove();
  appendMessage("user", text);
  $("#prompt").value = "";
  state.pending = true;
  $("#send").disabled = true;
  $("#send").textContent = "Receiving…";
  const loading = appendMessage("assistant", "Preparing response…", "Streaming indicator");
  try {
    const result = await request("/api/chat", {
      method: "POST",
      body: JSON.stringify({ prompt: text, provider_id: providerId }),
    });
    loading.remove();
    appendMessage("assistant", result.response, result.skill ? `Skill: ${result.skill}` : `Interaction ${result.interaction_id}`, result.interaction_id);
  } catch (error) {
    loading.remove();
    appendMessage("assistant", `Request failed: ${error.message}`, "Error");
  } finally {
    state.pending = false;
    $("#send").disabled = false;
    $("#send").innerHTML = "Send <span>↗</span>";
  }
}

$("#chat-form").addEventListener("submit", (event) => {
  event.preventDefault();
  sendPrompt($("#prompt").value);
});
$("#prompt").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("#chat-form").requestSubmit();
  }
});
document.querySelectorAll("[data-prompt]").forEach((button) => button.addEventListener("click", () => sendPrompt(button.dataset.prompt)));
$("#new-chat").addEventListener("click", () => {
  $("#messages").innerHTML = "";
  setView("chat");
  notify("New conversation started.");
});
$("#header-clear").addEventListener("click", () => {
  $("#messages").innerHTML = '<article class="welcome"><span class="welcome-kicker">EVIDENCE-FIRST INTELLIGENCE</span><h2>Think clearly. Learn deliberately.</h2><p>Continuum separates verified information, assumptions, and uncertainty. It learns from durable memory and explicit feedback—not from fabricated progress.</p></article>';
  notify("Current conversation cleared.");
});

async function loadProviders() {
  try {
    const { providers } = await request("/api/providers");
    state.providers = providers;
    $("#provider-select").innerHTML = providers.length
      ? providers.map((provider) => `<option value="${escapeHtml(provider.id)}">${escapeHtml(provider.name)} · ${escapeHtml(provider.model)}</option>`).join("")
      : '<option value="">Select a provider</option>';
    $("#provider-list").innerHTML = providers.length
      ? providers.map((provider) => `
        <article class="provider-card">
          <div><h3>${escapeHtml(provider.name)}</h3><p>${escapeHtml(provider.base_url)} · ${escapeHtml(provider.model)} · ${escapeHtml(provider.status)}</p></div>
          <div class="provider-actions">
            <button data-test-provider="${escapeHtml(provider.id)}">Test</button>
            <button data-delete-provider="${escapeHtml(provider.id)}">Remove</button>
          </div>
        </article>`).join("")
      : '<div class="empty">No providers configured. Add an encrypted provider credential below.</div>';
    $("#provider-select").dispatchEvent(new Event("change"));
    document.querySelectorAll("[data-test-provider]").forEach((button) => button.addEventListener("click", () => testProvider(button.dataset.testProvider)));
    document.querySelectorAll("[data-delete-provider]").forEach((button) => button.addEventListener("click", () => deleteProvider(button.dataset.deleteProvider)));
  } catch (error) {
    notify(error.message);
  }
}

$("#provider-select").addEventListener("change", () => {
  const provider = state.providers.find((item) => item.id === $("#provider-select").value);
  $("#model-select").innerHTML = provider
    ? `<option value="${escapeHtml(provider.model)}">${escapeHtml(provider.model)}</option>`
    : '<option value="">Default model</option>';
  $("#composer-status").textContent = provider ? `${provider.name} · ${provider.status}` : "No provider selected";
  $("#provider-summary").textContent = provider ? `${provider.name} · ${provider.model} · ${provider.status}` : "Configure a provider in Model Providers.";
});

$("#provider-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await request("/api/providers", {
      method: "POST",
      body: JSON.stringify({
        name: $("#provider-name").value,
        base_url: $("#provider-url").value,
        api_key: $("#provider-key").value,
        model: $("#provider-model").value,
      }),
    });
    event.target.reset();
    notify("Provider encrypted and saved.");
    loadProviders();
  } catch (error) {
    notify(error.message);
  }
});

async function testProvider(id) {
  try {
    const result = await request(`/api/providers/${encodeURIComponent(id)}/test`);
    notify(result.status === "online" ? `Connection online · ${result.models.length} models discovered.` : `Connection failed: ${result.error}`);
    loadProviders();
  } catch (error) {
    notify(error.message);
  }
}

async function deleteProvider(id) {
  if (!confirm("Remove this provider and delete its encrypted credentials?")) return;
  await request(`/api/providers/${encodeURIComponent(id)}`, { method: "DELETE" });
  loadProviders();
}

async function loadMemory() {
  const { entries } = await request("/api/memory");
  state.memory = entries;
  const list = $("#memory-list");
  list.innerHTML = entries.length ? entries.slice().reverse().map((entry) => `
    ${recordCard(entry)}
    <div class="record-actions">
      <button data-edit-memory="${escapeHtml(entry.id)}">Edit lesson</button>
      <button data-delete-memory="${escapeHtml(entry.id)}">Delete</button>
    </div>`).join("") : '<div class="empty">No memory saved yet.</div>';
  document.querySelectorAll("[data-edit-memory]").forEach((button) => button.addEventListener("click", () => editMemory(button.dataset.editMemory)));
  document.querySelectorAll("[data-delete-memory]").forEach((button) => button.addEventListener("click", () => deleteMemory(button.dataset.deleteMemory)));
  $("#context-count").textContent = `${entries.length} memories`;
  $("#lesson-count").textContent = entries.filter((entry) => entry.type === "lesson").length;
  $("#feedback-count").textContent = entries.reduce((sum, entry) => sum + (entry.feedback_count ?? 0), 0);
  $("#context-summary").textContent = entries.length
    ? `${entries.filter((entry) => entry.type === "lesson").length} durable lessons and ${entries.filter((entry) => entry.type === "interaction").length} interactions are available for retrieval.`
    : "Relevant durable lessons and recent conversation will appear here.";
}

async function editMemory(id) {
  const entry = state.memory.find((item) => item.id === id);
  if (!entry) return;
  const lesson = prompt("Edit durable memory:", entry.lesson || entry.prompt || entry.response);
  if (!lesson?.trim()) return;
  await request(`/api/memory/${encodeURIComponent(id)}/edit`, {
    method: "POST",
    body: JSON.stringify({ lesson: lesson.trim(), reason: "user edit" }),
  });
  notify("Memory updated.");
  loadMemory();
}

async function deleteMemory(id) {
  if (!confirm("Delete this memory?")) return;
  await request(`/api/memory/${encodeURIComponent(id)}`, { method: "DELETE" });
  notify("Memory deleted.");
  loadMemory();
}

function recordCard(entry) {
  return `<article class="record">
    <h3>${escapeHtml(entry.type)} · ${escapeHtml(entry.source)}</h3>
    <p>${escapeHtml(entry.lesson || entry.prompt || entry.response)}</p>
    <small>${escapeHtml(entry.id)} · score ${entry.score ?? 0} · used ${entry.use_count ?? 1} · confidence ${entry.confidence ?? "n/a"}</small>
  </article>`;
}

async function loadLearning() {
  const { events } = await request("/api/learning/events");
  const { entries } = await request("/api/memory");
  const stages = ["observing", "reinforced", "correcting", "consolidated"];
  $("#learning-stage-metrics").innerHTML = stages.map((stage) => {
    const count = entries.filter((entry) => (entry.learning_stage || "observing") === stage).length;
    return `<article class="metric"><span>${stage}</span><strong>${count}</strong></article>`;
  }).join("");
  $("#learning-list").innerHTML = events.length
    ? events.map((event) => `<article class="record"><h3>${escapeHtml(event.event_type)}</h3><p>${escapeHtml(event.reason)} · ${escapeHtml(event.details)}</p><small>${escapeHtml(event.created_at)}</small></article>`).join("")
    : '<div class="empty">No learning activity recorded yet.</div>';
}

async function loadFeedback() {
  const { entries } = await request("/api/memory");
  const feedback = entries.filter((entry) => (entry.feedback_count ?? 0) > 0);
  const positive = feedback.filter((entry) => (entry.score ?? 0) > 0).length;
  const negative = feedback.filter((entry) => (entry.score ?? 0) < 0).length;
  $("#feedback-metrics").innerHTML = [
    ["Rated responses", feedback.length],
    ["Positive signals", positive],
    ["Negative signals", negative],
    ["Corrections", feedback.filter((entry) => entry.feedback_note).length],
  ].map(([label, value]) => `<article class="metric"><span>${label}</span><strong>${value}</strong></article>`).join("");
  $("#feedback-list").innerHTML = feedback.length
    ? feedback.slice().reverse().map(recordCard).join("")
    : '<div class="empty">No feedback signals recorded yet.</div>';
}

async function loadHistory() {
  const { entries } = await request("/api/memory");
  const history = entries.filter((entry) => entry.type === "interaction" || entry.type === "skill");
  $("#history-list").innerHTML = history.length
    ? history.slice().reverse().map(recordCard).join("")
    : '<div class="empty">No conversations recorded yet.</div>';
}

async function loadKnowledge() {
  const { sources } = await request("/api/knowledge");
  const lessons = sources;
  const render = (items) => {
    $("#knowledge-count").textContent = `${items.length} records`;
    $("#knowledge-list").innerHTML = items.length
      ? items.slice().reverse().map((source) => `<article class="record"><h3>${escapeHtml(source.name)}</h3><p>${escapeHtml(source.source_type)} · ${source.chunks} semantic chunks · ${escapeHtml(source.status)}</p><small>${escapeHtml(source.id)} · ${escapeHtml(source.created_at)}</small></article>`).join("")
      : '<div class="empty">No knowledge records found.</div>';
  };
  render(lessons);
  $("#knowledge-search").oninput = () => {
    const query = $("#knowledge-search").value.toLowerCase();
    render(lessons.filter((source) => `${source.name} ${source.source_type}`.toLowerCase().includes(query)));
  };
}

$("#knowledge-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const file = $("#knowledge-file").files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  try {
    const response = await fetch("/api/knowledge/upload", { method: "POST", body: form });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Upload failed.");
    $("#knowledge-file").value = "";
    notify(`Indexed ${payload.chunks} knowledge chunks.`);
    loadKnowledge();
  } catch (error) {
    notify(error.message);
  }
});

async function loadAnalytics() {
  const analytics = await request("/api/analytics");
  state.analytics = analytics;
  $("#metric-grid").innerHTML = [
    ["Conversations", analytics.conversations],
    ["Interactions", analytics.interactions],
    ["Memory entries", analytics.memory_entries],
    ["Feedback signals", analytics.feedback],
  ].map(([label, value]) => `<article class="metric"><span>${label}</span><strong>${value}</strong></article>`).join("");
  renderBars($("#model-chart"), analytics.model_usage);
  renderBars($("#activity-chart"), analytics.activity);
  renderSparkline(analytics.timeline || {});
}

function renderSparkline(timeline) {
  const values = Object.values(timeline);
  const labels = Object.keys(timeline);
  const max = Math.max(1, ...values);
  const width = 220;
  const height = 72;
  const points = values.map((value, index) => [
    (index / Math.max(1, values.length - 1)) * width,
    height - 8 - (value / max) * (height - 16),
  ]);
  const line = points.map(([x, y], index) => `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${line} L${width},${height} L0,${height} Z`;
  const markup = (gradientId) => `
    <defs><linearGradient id="${gradientId}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F5F5F5"/><stop offset="1" stop-color="#F5F5F5" stop-opacity="0"/></linearGradient></defs>
    <line class="grid-line" x1="0" y1="${height - 8}" x2="${width}" y2="${height - 8}"/>
    <path class="trend-area" d="${area}" fill="url(#${gradientId})"/>
    <path class="trend-line" d="${line}"/>
    ${points.map(([x,y]) => `<circle class="trend-dot" cx="${x}" cy="${y}" r="2"/>`).join("")}
  `;
  $("#chat-sparkline").innerHTML = markup("trend-gradient-desktop");
  renderWelcomeSparkline(values, labels);
  const first = values[0] ?? 0;
  const last = values[values.length - 1] ?? 0;
  const delta = last - first;
  $("#chat-trend-label").textContent = delta > 0 ? "Activity rising" : delta < 0 ? "Activity easing" : "Stable activity";
  $("#chat-trend-value").textContent = `${last} today`;
  $("#welcome-trend-label").textContent = delta > 0 ? "Activity rising" : delta < 0 ? "Activity easing" : "Stable activity";
  $("#welcome-trend-value").textContent = last;
  $("#chat-sparkline").setAttribute("aria-label", `Learning activity trend from ${labels[0]} to ${labels.at(-1)}`);
  $("#welcome-sparkline").setAttribute("aria-label", `Learning activity trend from ${labels[0]} to ${labels.at(-1)}`);
}

function renderWelcomeSparkline(values, labels) {
  const chart = $("#welcome-sparkline");
  const width = 640;
  const height = 150;
  const padding = { top: 12, right: 12, bottom: 24, left: 34 };
  const max = Math.max(1, ...values);
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const points = values.map((value, index) => [
    padding.left + (index / Math.max(1, values.length - 1)) * plotWidth,
    padding.top + plotHeight - (value / max) * plotHeight,
  ]);
  const line = points.map(([x, y], index) => `${index ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${line} L${width - padding.right},${height - padding.bottom} L${padding.left},${height - padding.bottom} Z`;
  const grid = [0, .5, 1].map((ratio) => {
    const y = padding.top + plotHeight * ratio;
    return `<line class="grid-line" x1="${padding.left}" y1="${y}" x2="${width - padding.right}" y2="${y}"/>`;
  }).join("");
  const firstLabel = labels[0] ? labels[0].slice(5) : "";
  const lastLabel = labels.at(-1) ? labels.at(-1).slice(5) : "";
  chart.innerHTML = `
    <defs><linearGradient id="welcome-trend-gradient" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#AEBEFF"/><stop offset="1" stop-color="#AEBEFF" stop-opacity="0"/>
    </linearGradient></defs>
    ${grid}
    <path class="trend-area" d="${area}" fill="url(#welcome-trend-gradient)"/>
    <path class="trend-line" d="${line}"/>
    ${points.map(([x,y]) => `<circle class="trend-dot" cx="${x}" cy="${y}" r="3"/>`).join("")}
    <text class="axis-label" x="${padding.left}" y="${height - 5}">${escapeHtml(firstLabel)}</text>
    <text class="axis-label" x="${width - padding.right}" y="${height - 5}" text-anchor="end">${escapeHtml(lastLabel)}</text>
  `;
}

function renderBars(element, values) {
  const entries = Object.entries(values || {});
  const max = Math.max(1, ...entries.map(([, value]) => value));
  element.innerHTML = entries.length
    ? entries.map(([label, value]) => `
      <div class="bar-row">
        <span>${escapeHtml(label)}</span>
        <svg class="bar-track" viewBox="0 0 100 7" preserveAspectRatio="none" aria-hidden="true">
          <rect class="bar-fill" x="0" y="0" width="${(value / max) * 100}" height="7"></rect>
        </svg>
        <b>${value}</b>
      </div>`).join("")
    : '<div class="empty">No recorded activity yet.</div>';
}

async function loadMonitor() {
  const health = await request("/api/health");
  $("#monitor-grid").innerHTML = [
    ["Runtime", health.status],
    ["Skills", health.skills],
    ["Providers", state.providers.length],
    ["Telemetry", "Measured only"],
  ].map(([label, value]) => `<article class="metric"><span>${label}</span><strong>${escapeHtml(value)}</strong></article>`).join("");
}

$("#learn-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await request("/api/learn", { method: "POST", body: JSON.stringify({ lesson: $("#lesson").value }) });
    $("#lesson").value = "";
    notify("Durable lesson saved.");
    loadMemory();
  } catch (error) {
    notify(error.message);
  }
});

$("#clear-memory").addEventListener("click", async () => {
  if (!confirm("Delete all local memory?")) return;
  await request("/api/memory", { method: "DELETE" });
  loadMemory();
  notify("Local memory cleared.");
});
$("#consolidate-memory").addEventListener("click", async () => {
  const result = await request("/api/memory/consolidate", { method: "POST" });
  loadMemory();
  notify(`Memory consolidated to ${result.entries} entries.`);
});
$("#refresh-history").addEventListener("click", loadHistory);

async function initialize() {
  try {
    const health = await request("/api/health");
    $("#system-status").textContent = "System online";
    $("#status-indicator").classList.add("online");
    await loadProviders();
    await loadMemory();
    await loadAnalytics();
    $("#monitor-grid").innerHTML = "";
  } catch (error) {
    $("#system-status").textContent = "System unavailable";
    notify(error.message);
  }
}

initialize();
