const STORAGE_TOKEN = "skinsense.accessToken";
const STORAGE_API = "skinsense.apiBase";
const state = {
  token: localStorage.getItem(STORAGE_TOKEN) || "",
  apiBase: localStorage.getItem(STORAGE_API) || "http://127.0.0.1:8000",
  page: localStorage.getItem(STORAGE_TOKEN) ? "dashboard" : "landing",
  authMode: "login",
  profile: null,
  latestAnalysis: null,
  selectedFile: null,
  selectedAnalysisId: "",
  previewUrl: "",
  selectedPreviewUrl: "",
  detailImageUrl: "",
  landingTab: "analysis",
  authNotice: "",
  unreadCount: 0,
  notificationsPage: 1,
  viewedAnalysisId: "",
};

const app = document.querySelector("#app");
const icon = { dashboard: "⌂", analyze: "◉", history: "◷", care: "✳", ingredients: "◈", progress: "↗", profile: "◎", community: "♡" };
const pageInfo = {
  landing: ["Skin care, with a little more clarity", "A personal journal for your skin, routines, and ingredient research."],
  auth: ["Welcome to SkinSense AI", "Sign in or create an account to continue."],
  dashboard: ["Let's take care of your skin", "Your skin journal at a glance."],
  onboarding: ["A little about your skin", "A few details help tailor general skincare guidance to you."],
  analyze: ["Skin analysis", "Upload a clear photo to get an acne detection summary."],
  history: ["Analysis history", "Your saved observations, in chronological order."],
  care: ["My routine", "General skincare information based on a saved analysis and profile."],
  ingredients: ["Products and ingredients", "Browse product details, ingredient information, and compatibility."],
  progress: ["Your progress", "A view of saved model observations over time."],
  notifications: ["Notifications", "Updates about your saved analyses and recommendations."],
  profile: ["Your profile", "Your skin preferences help personalize general guidance."],
  community: ["Skin learning hub", "Evidence-informed skin care reading and gentle habit reminders."],
};
const primaryNavigation = [
  ["dashboard", "Dashboard"], ["analyze", "Skin Analysis"], ["care", "My Routine"],
  ["ingredients", "Products"], ["community", "Community"], ["notifications", "Notifications"],
];

function escapeHtml(value = "") {
  return String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
}

function setStatus(id, message, kind = "") {
  const node = document.getElementById(id);
  if (node) {
    node.textContent = message;
    node.className = `inline-status ${kind}`;
  }
}

function apiErrorMessage(status) {
  const messages = {
    400: "The request or selected image could not be accepted.",
    401: "Your session has expired or the supplied credentials are invalid. Please sign in again.",
    403: "You do not have permission to perform this action.",
    404: "The requested item could not be found.",
    409: "This account conflicts with an existing account.",
    413: "The selected image exceeds the upload size limit.",
    415: "Choose a supported JPEG, PNG, or WebP image.",
    422: "Some submitted information is invalid. Review it and try again.",
    502: "The analysis service could not process this request. Please try again later.",
    503: "The service is temporarily unavailable. Please try again later.",
  };
  if (status >= 500) return messages[status] || "The server could not complete this request.";
  return messages[status] || `Request failed (${status}).`;
}

function expireSession() {
  clearSession();
  state.authMode = "login";
  state.page = "auth";
  state.authNotice = "Your session has expired. Please sign in again.";
  renderAuth();
}

async function apiRequest(path, options = {}, responseType = "json") {
  const headers = new Headers(options.headers || {});
  if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let response;
  try {
    response = await fetch(`${state.apiBase.replace(/\/$/, "")}${path}`, { ...options, headers });
  } catch {
    throw new Error("Can't reach the API. Check that the backend is running and the API address is correct.");
  }
  if (!response.ok) {
    if (response.status === 401 && state.token) expireSession();
    const error = new Error(apiErrorMessage(response.status));
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return null;
  if (responseType === "blob") return response.blob();
  try {
    return await response.json();
  } catch {
    throw new Error("The API returned an invalid response.");
  }
}

async function api(path, options = {}) { return apiRequest(path, options); }

async function apiBlob(path) { return apiRequest(path, {}, "blob"); }

function clearSession() {
  clearSelectedPreview();
  clearDetailImage();
  state.token = "";
  state.profile = null;
  state.authNotice = "";
  localStorage.removeItem(STORAGE_TOKEN);
  state.page = "landing";
}

function clearSelectedPreview() {
  if (state.selectedPreviewUrl) URL.revokeObjectURL(state.selectedPreviewUrl);
  state.selectedPreviewUrl = "";
  state.selectedFile = null;
}

function clearDetailImage() {
  if (state.detailImageUrl) URL.revokeObjectURL(state.detailImageUrl);
  state.detailImageUrl = "";
}

function shell(content) {
  const [title, description] = pageInfo[state.page];
  app.innerHTML = `
    <div class="shell">
      <header class="topbar">
        <div class="brand"><span class="brand-mark">✳</span> SkinSense <span style="font-weight:500;color:#718078">AI</span></div>
        ${state.token && state.page !== "onboarding" ? `<nav class="top-nav" aria-label="Main navigation">${primaryNavigation.map(([key, label]) => `<button type="button" class="top-nav-button ${state.page === key ? "active" : ""}" data-page="${key}" ${state.page === key ? 'aria-current="page"' : ""}>${escapeHtml(label)}${key === "notifications" ? `<span id="notificationsBadge" class="pill" ${state.unreadCount ? "" : "hidden"}>${state.unreadCount > 99 ? "99+" : state.unreadCount}</span>` : ""}</button>`).join("")}</nav>` : ""}
        <div class="top-actions">
          ${state.profile && state.page !== "onboarding" ? `<button class="avatar-button" data-page="profile" aria-label="Open profile">${escapeHtml((state.profile.name || "S").trim().slice(0, 1).toUpperCase())}</button>` : ""}
          <details class="api-settings"><summary>API</summary><input id="apiBase" aria-label="Backend API address" value="${escapeHtml(state.apiBase)}" /></details>
          ${state.profile ? `<button class="button secondary logout-button" id="logout">Log out</button>` : ""}
        </div>
      </header>
      ${state.token && state.page === "onboarding" ? `<main class="onboarding-main">${content}</main>` : state.token ? `
        <section class="hero">
          <div class="hero-copy"><div class="eyebrow">A thoughtful skin journal</div><h1>${state.page === "dashboard" ? `Hello, ${escapeHtml((state.profile?.name || "there").split(" ")[0])}.` : title}</h1><p>${state.page === "dashboard" ? "Let's take care of your skin, one check-in at a time." : description}</p></div>
          <aside class="hero-note"><strong>Progress comes from your own check-ins.</strong><span>Acne detections are model observations, not clinical severity or proof of improvement.</span></aside>
        </section>
        <main class="main">${content}</main>
        <footer class="footer">SkinSense AI provides general skincare information, not diagnosis or treatment. For persistent or concerning skin issues, consult a qualified healthcare professional.</footer>
      ` : state.page === "landing" ? `<main class="landing-wrap">${content}</main>` : `<div class="auth-wrap">${content}</div>`}
    </div>`;
  document.querySelector("#apiBase")?.addEventListener("change", (event) => {
    state.apiBase = event.target.value.trim().replace(/\/$/, "");
    localStorage.setItem(STORAGE_API, state.apiBase);
  });
  document.querySelector("#logout")?.addEventListener("click", () => { clearSession(); render(); });
  document.querySelectorAll("[data-page]").forEach((button) => button.addEventListener("click", () => { state.page = button.dataset.page; render(); }));
  document.querySelectorAll("[data-auth]").forEach((button) => button.addEventListener("click", () => { state.authMode = button.dataset.auth; state.page = "auth"; renderAuth(); window.scrollTo({ top: 0, behavior: "smooth" }); document.querySelector("#authForm input")?.focus(); }));
  document.querySelectorAll("[data-showcase]").forEach((button) => button.addEventListener("click", () => { state.landingTab = button.dataset.showcase; renderLanding(); }));
}

const landingShowcases = {
  analysis: { eyebrow: "Skin analysis", title: "A clearer picture of each check-in.", copy: "Save a skin photo and review acne detection observations over time. Your history stays connected to your account.", icon: "◉", points: ["Private analysis history", "Simple detection summaries", "Trends based on your saved check-ins"] },
  routine: { eyebrow: "My routine", title: "Keep your routine in one calm place.", copy: "Review general care guidance alongside your profile notes and saved observations.", icon: "✳", points: ["Morning and evening routine notes", "Your skin preferences close by", "Practical, gentle reminders"] },
  products: { eyebrow: "Products & ingredients", title: "Explore products and their ingredient lists.", copy: "Browse a small India-focused product catalog, look up ingredients, and check combinations against source-backed guidance.", icon: "◈", points: ["Search and filter product listings", "Explore the ingredient library", "See when compatibility evidence is limited"] },
};

function renderLanding() {
  const tab = landingShowcases[state.landingTab] || landingShowcases.analysis;
  shell(`<section class="landing-hero">
      <div class="landing-copy"><div class="eyebrow"><span class="sparkle-dot"></span> Your skin, understood a little better</div><h1>Good skin care starts with <em>getting to know your skin.</em></h1><p class="landing-lede">A thoughtful space to track skin check-ins, keep your routine close, and explore ingredients at your own pace.</p><div class="landing-ctas"><button class="button landing-primary" data-auth="register">Create your free account <span>→</span></button><button class="landing-signin" data-auth="login">I already have an account <span>↗</span></button></div><div class="landing-trust"><span>✳</span> Private skin journal <i></i> Simple, evidence-aware guidance</div></div>
      <div class="landing-visual" aria-label="Illustration of a personal skin journal"><div class="visual-orbit orbit-one"></div><div class="visual-orbit orbit-two"></div><div class="visual-sun"></div><div class="visual-leaf leaf-one">✳</div><div class="visual-leaf leaf-two">✧</div><div class="journal-card"><div class="journal-top"><span class="journal-mark">✳</span><span>YOUR SKIN JOURNAL</span><span class="journal-menu">•••</span></div><div class="journal-greeting">A little progress, <strong>your way.</strong></div><div class="journal-face"><div class="face-halo"></div><div class="face-art"><span class="face-hair"></span><span class="face-eye eye-left"></span><span class="face-eye eye-right"></span><span class="face-nose"></span><span class="face-mouth"></span><span class="face-blush blush-left"></span><span class="face-blush blush-right"></span></div><div class="face-caption"><span>✳</span><span><b>Check in with your skin</b><small>One photo at a time</small></span><span class="caption-arrow">↗</span></div></div><div class="journal-progress"><div><span>YOUR CHECK-INS</span><b>Steady & personal</b></div><div class="mini-chart"><svg viewBox="0 0 210 48" role="img" aria-label="Decorative sample trend line"><path d="M3 37 C25 32 26 23 48 28 S78 37 95 23 122 13 139 22 165 35 181 16 196 14 207 7"/><circle cx="139" cy="22" r="3"/></svg></div><small>Example journal preview · no real skin scores</small></div></div><div class="float-note note-top"><span>♡</span><div><b>Your pace, your routine</b><small>Made to feel manageable</small></div></div><div class="float-note note-bottom"><span>◈</span><div><b>Ingredient explorer</b><small>Learn as you go</small></div></div></div>
    </section>
    <section class="landing-proof"><span>Everything you need for a more mindful routine</span><div><i>◉</i> Skin check-ins <i>✳</i> Routine notes <i>◈</i> Ingredient insights <i>♡</i> Learning resources</div></section>
    <section class="landing-features" id="features"><div class="landing-section-head"><span class="eyebrow">A gentler way to stay organized</span><h2>Your skin care story,<br/><em>all in one place.</em></h2><p>Useful tools for learning and keeping track, without turning skin care into a scorecard.</p></div><div class="showcase-tabs" role="tablist" aria-label="Explore SkinSense features">${Object.entries(landingShowcases).map(([key, value]) => `<button role="tab" aria-selected="${state.landingTab === key}" class="showcase-tab ${state.landingTab === key ? "active" : ""}" data-showcase="${key}"><span>${value.icon}</span>${escapeHtml(value.eyebrow)}</button>`).join("")}</div><article class="showcase-card" role="tabpanel"><div class="showcase-text"><span class="eyebrow">${escapeHtml(tab.eyebrow)}</span><h3>${escapeHtml(tab.title)}</h3><p>${escapeHtml(tab.copy)}</p><ul>${tab.points.map((point) => `<li><span>✓</span>${escapeHtml(point)}</li>`).join("")}</ul><button class="showcase-link" data-auth="register">Explore SkinSense <span>→</span></button></div><div class="showcase-art showcase-${escapeHtml(state.landingTab)}"><div class="showcase-window"><div class="window-dots"><i></i><i></i><i></i><span>skinsense journal</span></div><div class="showcase-content"><div class="showcase-symbol">${tab.icon}</div><b>${escapeHtml(tab.eyebrow)}</b><span>${state.landingTab === "analysis" ? "Your personal check-ins" : state.landingTab === "routine" ? "A routine that feels like yours" : "Explore with curiosity"}</span><div class="showcase-lines"><i></i><i></i><i></i></div><div class="showcase-bubble">✳</div></div></div></div></article></section>
    <section class="landing-how" id="how-it-works"><div><span class="eyebrow">Easy to make your own</span><h2>Start small.<br/><em>Build from there.</em></h2><p>There’s no perfect routine to catch up to. SkinSense helps you keep your notes and learning in one place.</p><button class="button landing-primary" data-auth="register">Get started <span>→</span></button></div><div class="steps-list"><article><span>01</span><div><h3>Tell us what matters to you</h3><p>Share your skin type, concerns, and preferences after signing up.</p></div><i>✳</i></article><article><span>02</span><div><h3>Explore at your own pace</h3><p>Save a check-in, browse ingredients, or find a simple routine.</p></div><i>◈</i></article><article><span>03</span><div><h3>Keep what feels useful</h3><p>Your profile and history stay together so you can revisit them later.</p></div><i>♡</i></article></div></section>
    <section class="landing-bottom-cta" id="learn"><div class="bottom-flower">✳</div><span class="eyebrow">A calmer corner of the internet</span><h2>Curious about your skin?<br/><em>Let’s start there.</em></h2><p>Make space for the questions, little observations, and habits that make skin care yours.</p><button class="button landing-primary" data-auth="register">Create your free account <span>→</span></button><small>SkinSense AI offers general skin care information, not diagnosis or treatment.</small></section>
    <footer class="landing-footer"><span>✳ SkinSense AI</span><span>Made for mindful skin care.</span><button data-auth="login">Sign in</button></footer>`);
}

function renderAuth() {
  const registering = state.authMode === "register";
  shell(`
    <section class="auth-card">
      <div class="eyebrow">Welcome to your skin journal</div>
      <h1>${registering ? "Create your space." : "Good to see you."}</h1>
      <p class="card-intro">Sign in to keep your analyses and skincare notes together.</p>
      <form id="authForm">
        ${registering ? `<div class="field"><label for="name">Name</label><input id="name" name="name" autocomplete="name" required maxlength="100" /></div>` : ""}
        <div class="field"><label for="email">Email</label><input id="email" name="email" type="email" autocomplete="email" required /></div>
        <div class="field"><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="${registering ? "new-password" : "current-password"}" minlength="6" required /></div>
        <button class="button" type="submit" style="width:100%">${registering ? "Create account" : "Sign in"}</button>
        <p id="authStatus" class="inline-status ${state.authNotice ? "error" : ""}" role="status">${escapeHtml(state.authNotice)}</p>
      </form>
      <p class="auth-switch">${registering ? "Already have an account?" : "New to SkinSense?"} <button id="switchAuth">${registering ? "Sign in" : "Create an account"}</button></p>
    </section>`);
  document.querySelector("#switchAuth").addEventListener("click", () => { state.authMode = registering ? "login" : "register"; state.authNotice = ""; render(); });
  document.querySelector("#authForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    state.authNotice = "";
    const form = new FormData(event.currentTarget);
    const values = Object.fromEntries(form.entries());
    const button = event.currentTarget.querySelector("button[type=submit]");
    button.disabled = true;
    setStatus("authStatus", registering ? "Creating your account…" : "Signing you in…");
    try {
      if (registering) await api("/auth/register", { method: "POST", body: JSON.stringify(values) });
      const token = await api("/auth/login", { method: "POST", body: JSON.stringify({ email: values.email, password: values.password }) });
      state.token = token.access_token;
      localStorage.setItem(STORAGE_TOKEN, state.token);
      state.profile = await api("/users/me");
      state.authNotice = "";
      state.page = registering || !state.profile.skin_type ? "onboarding" : "dashboard";
      render();
    } catch (error) {
      button.disabled = false;
      state.authNotice = error.message;
      setStatus("authStatus", error.message, "error");
    }
  });
}

function dashboardChartMarkup(items) {
  const points = (items || []).filter((item) => Number.isFinite(item.detection_count)).slice(-7);
  if (!points.length) return `<div class="empty">Your saved analysis trend will appear here after your first check-in.</div>`;
  const width = 720, height = 252, left = 54, right = 704, top = 22, bottom = 198;
  const maxValue = Math.max(1, ...points.map((item) => item.detection_count));
  const xAt = (index) => points.length === 1 ? (left + right) / 2 : left + (right - left) * index / (points.length - 1);
  const yAt = (value) => bottom - (bottom - top) * value / maxValue;
  const grid = Array.from({ length: 4 }, (_, index) => {
    const y = top + (bottom - top) * index / 3;
    const value = Math.round(maxValue * (1 - index / 3));
    return `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}" class="chart-grid"/><text x="${left - 12}" y="${y + 4}" text-anchor="end" class="chart-axis">${value}</text>`;
  }).join("");
  const coords = points.map((item, index) => `${xAt(index)},${yAt(item.detection_count)}`).join(" ");
  const labels = points.map((item, index) => {
    const date = new Date(item.timestamp);
    const label = Number.isNaN(date.valueOf()) ? "" : new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(date);
    return `<text x="${xAt(index)}" y="${bottom + 25}" text-anchor="middle" class="chart-axis">${escapeHtml(label)}</text>`;
  }).join("");
  const dots = points.map((item, index) => `<circle cx="${xAt(index)}" cy="${yAt(item.detection_count)}" r="5" class="chart-point"><title>${escapeHtml(item.detection_count)} detections on ${escapeHtml(item.timestamp)}</title></circle>`).join("");
  return `<svg class="trend-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Acne detection counts in the latest ${points.length} saved analyses">${grid}<polyline points="${coords}" class="chart-line"/>${dots}${labels}</svg><div class="chart-legend"><span><i></i>Acne detections per saved image</span><small>Latest ${points.length} check-ins</small></div>`;
}

function dashboardProgressMarkup(summary) {
  const change = summary.detection_count_change;
  const changeValue = change == null ? "—" : `${change > 0 ? "+" : ""}${change}`;
  const status = (summary.model_comparison_status || "unavailable").replaceAll("_", " ");
  const notes = (summary.notes || []).map((note) => `<li>${escapeHtml(note)}</li>`).join("");
  return `<div class="panel-heading"><div><span class="eyebrow">Progress summary</span><h2>Check-in comparison</h2></div><span class="pill">${escapeHtml(status)}</span></div>
    <div class="dashboard-progress-value"><strong>${escapeHtml(changeValue)}</strong><span>Detection-count change between the latest and previous saved analysis</span></div>
    <p class="notice">${escapeHtml(summary.limitation_notice)}</p>
    ${notes ? `<ul class="dashboard-notes">${notes}</ul>` : ""}`;
}

function dashboardNotificationsMarkup(items) {
  return items.length
    ? `<ul class="dashboard-notification-list">${items.map((item) => {
      const date = new Date(item.created_at);
      const dateText = Number.isNaN(date.valueOf()) ? "Date unavailable" : date.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
      return `<li class="dashboard-notification ${item.is_read ? "" : "is-unread"}"><span class="notification-indicator" aria-hidden="true"></span><div><div class="notification-title-row"><strong>${escapeHtml(item.title)}</strong><time datetime="${escapeHtml(item.created_at)}">${escapeHtml(dateText)}</time></div><p>${escapeHtml(item.message)}</p></div></li>`;
    }).join("")}</ul>`
    : `<div class="empty">No notifications yet.</div>`;
}

function dashboardCareMarkup(recommendation) {
  const morningSteps = recommendation.morning_routine?.steps || [];
  const eveningSteps = recommendation.evening_routine?.steps || [];
  return `<div class="panel-heading"><div><span class="eyebrow">Saved guidance</span><h2>Your latest routine</h2></div><span class="pill">Knowledge base ${escapeHtml(recommendation.knowledge_base_version)}</span></div>
    <p class="dashboard-care-note">${escapeHtml(recommendation.detection_count_note)}</p>
    <div class="routine-preview">
      <div><span>Morning</span><strong>${morningSteps.length} ${morningSteps.length === 1 ? "step" : "steps"}</strong></div>
      <div><span>Evening</span><strong>${eveningSteps.length} ${eveningSteps.length === 1 ? "step" : "steps"}</strong></div>
    </div>
    <button id="dashboardCareAction" class="button secondary">View saved guidance</button>`;
}

async function renderDashboard() {
  shell(`<section id="dashboardMetrics" class="dashboard-metrics" aria-label="Skin journal summary"><div class="metric-card skeleton"></div><div class="metric-card skeleton"></div><div class="metric-card skeleton"></div><div class="metric-card skeleton"></div></section>
    <section class="dashboard-grid">
      <article class="dashboard-panel chart-panel"><div class="panel-heading"><div><span class="eyebrow">Your skin journal</span><h2>Analysis trend</h2><p>Acne detections across your recent saved images</p></div><button class="text-button" data-page="progress">View progress ↗</button></div><div id="dashboardChart" class="chart-loading">Loading your check-ins…</div><p class="notice">Detection counts are model observations and are not a clinical severity score or proof of improvement.</p></article>
      <article class="dashboard-panel checkin-panel"><div class="panel-heading"><div><span class="eyebrow">Latest check-in</span><h2>Skin analysis</h2></div><button class="icon-link" data-page="analyze" aria-label="Start a new analysis">＋</button></div><div id="latestPhoto" class="photo-preview"><div class="photo-empty"><span>✳</span><strong>Your latest photo will appear here</strong><small>Start a skin analysis to save your first check-in.</small></div></div><div id="latestAnalysisInfo" class="latest-analysis-info"></div><div class="button-row"><button class="button" data-page="analyze">New skin analysis</button><button class="button secondary" data-page="history">View history</button></div></article>
    </section>
    <section class="dashboard-lower"><article class="dashboard-panel"><div class="panel-heading"><div><span class="eyebrow">Saved activity</span><h2>Recent check-ins</h2></div><button class="text-button" data-page="history">See history ↗</button></div><div id="recentAnalyses" class="recent-list"><div class="chart-loading">Loading history…</div></div></article><article class="dashboard-panel profile-snapshot"><span class="eyebrow">Your profile</span><h2>Skin notes</h2><div id="profileSnapshot" class="skin-notes"></div><button class="button secondary" data-page="profile">Update profile</button></article></section>
    <section class="dashboard-highlights" aria-label="Recent activity and guidance">
      <article id="dashboardProgress" class="dashboard-panel dashboard-highlight"><div class="loading">Loading progress summary…</div></article>
      <article id="dashboardCare" class="dashboard-panel dashboard-highlight"><div class="loading">Checking saved guidance…</div></article>
      <article class="dashboard-panel dashboard-highlight"><div class="panel-heading"><div><span class="eyebrow">Account updates</span><h2>Recent notifications</h2></div><button class="text-button" data-page="notifications">View all ↗</button></div><div id="dashboardNotifications"><div class="loading">Loading notifications…</div></div></article>
    </section>`);
  try {
    const [summary, chart, history] = await Promise.all([
      api("/api/progress/summary"), api("/api/progress/chart-data?page=1&limit=100"), api("/api/analysis/history?page=1&limit=5"),
    ]);
    const metrics = document.querySelector("#dashboardMetrics");
    if (!metrics) return;
    const latest = history.items?.[0] || null;
    const skinType = state.profile?.skin_type;
    const latestDate = latest ? new Date(latest.timestamp).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "No check-ins yet";
    metrics.innerHTML = `
      <article class="metric-card"><div class="metric-topline"><span>Saved analyses</span><span class="metric-icon">◷</span></div><strong>${summary.total_analyses}</strong><small>${summary.total_analyses ? "Your personal analysis history" : "Your history starts with a photo"}</small></article>
      <article class="metric-card"><div class="metric-topline"><span>Latest acne detections</span><span class="metric-icon">◉</span></div><strong>${latest ? latest.detection_count : "—"}</strong><small>${latest ? `From ${escapeHtml(latestDate)}` : "Upload an image to begin"}</small></article>
      <article class="metric-card"><div class="metric-topline"><span>Unread notifications</span><span class="metric-icon">♡</span></div><strong id="dashboardUnreadMetric">—</strong><small>From your account updates</small></article>
      <article class="metric-card"><div class="metric-topline"><span>Self-reported skin type</span><span class="metric-icon">✳</span></div><strong class="metric-word">${escapeHtml(skinType || "Not set")}</strong><small>${skinType ? "From your profile" : "Add a skin type in your profile"}</small></article>`;
    document.querySelector("#dashboardChart").innerHTML = dashboardChartMarkup(chart.items);
    document.querySelector("#dashboardProgress").innerHTML = dashboardProgressMarkup(summary);
    const latestInfo = document.querySelector("#latestAnalysisInfo");
    const photo = document.querySelector("#latestPhoto");
    if (latest) {
      latestInfo.innerHTML = `<div><strong>${latest.detection_count} ${latest.detection_count === 1 ? "region" : "regions"} detected</strong><span>${escapeHtml(latestDate)} · ${escapeHtml(latest.model?.name || "Acne model")}</span></div><button class="button ghost" id="latestRoutine">Open routine →</button>`;
      document.querySelector("#latestRoutine").addEventListener("click", () => { state.selectedAnalysisId = latest.analysis_id; state.page = "care"; render(); });
      if (latest.image_id) {
        try {
          const imageBlob = await apiBlob(`/images/${encodeURIComponent(latest.image_id)}`);
          if (document.querySelector("#latestPhoto")) {
            if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
            state.previewUrl = URL.createObjectURL(imageBlob);
            photo.innerHTML = `<img class="latest-photo" src="${state.previewUrl}" alt="Your latest uploaded skin image" /><span class="photo-caption">Private image · visible only in your account</span>`;
          }
        } catch { /* Keep the useful analysis summary if the stored image is no longer available. */ }
      }
    } else {
      latestInfo.innerHTML = `<p class="muted-copy">Your saved analyses will appear here.</p>`;
    }
    const recent = document.querySelector("#recentAnalyses");
    recent.innerHTML = history.items?.length ? history.items.slice(0, 4).map((item) => {
      const threshold = Number.isFinite(item.model?.confidence_threshold)
        ? `${Math.round(item.model.confidence_threshold * 100)}% confidence threshold`
        : "Confidence threshold not provided";
      return `<button class="recent-row" data-analysis="${escapeHtml(item.analysis_id)}"><span class="recent-date">${escapeHtml(new Date(item.timestamp).toLocaleDateString("en-IN", { day: "numeric", month: "short" }))}</span><span class="recent-description"><strong>Acne check-in</strong><small>${escapeHtml(item.model?.name || "Acne model")} · ${escapeHtml(threshold)}</small></span><span class="recent-count">${item.detection_count} <small>detections</small></span><span class="recent-chevron">›</span></button>`;
    }).join("") : `<div class="empty">No saved check-ins yet. Start with a photo when you're ready.</div>`;
    recent.querySelectorAll("[data-analysis]").forEach((button) => button.addEventListener("click", () => { state.selectedAnalysisId = button.dataset.analysis; state.page = "history"; render(); }));
    const profileSnapshot = document.querySelector("#profileSnapshot");
    const details = [
      ["Skin type", state.profile?.skin_type || "Not set"],
      ["Concerns", state.profile?.skin_concerns?.length ? state.profile.skin_concerns.join(", ") : "Not set"],
      ["Allergies", state.profile?.allergies?.length ? state.profile.allergies.join(", ") : "None listed"],
    ];
    profileSnapshot.innerHTML = details.map(([label, value]) => `<div class="skin-note-row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");

    const readOptional = (request) => request.then((value) => ({ value })).catch((error) => ({ error }));
    const [notificationsResult, unreadResult, recommendationResult] = await Promise.all([
      readOptional(api("/api/notifications?page=1&limit=3")),
      readOptional(api("/api/notifications/unread-count")),
      latest
        ? readOptional(api(`/api/recommendations/${encodeURIComponent(latest.analysis_id)}`))
        : Promise.resolve({ value: null }),
    ]);
    const unreadMetric = document.querySelector("#dashboardUnreadMetric");
    if (unreadResult.value) {
      state.unreadCount = unreadResult.value.unread_count;
      if (unreadMetric) unreadMetric.textContent = String(state.unreadCount);
      updateNotificationBadge();
    } else if (unreadMetric) {
      unreadMetric.textContent = "—";
      unreadMetric.setAttribute("aria-label", unreadResult.error.message);
    }

    const notificationContent = document.querySelector("#dashboardNotifications");
    if (notificationContent) {
      notificationContent.innerHTML = notificationsResult.error
        ? `<div class="notice error">${escapeHtml(notificationsResult.error.message)}</div>`
        : dashboardNotificationsMarkup(notificationsResult.value.items || []);
    }

    const careContent = document.querySelector("#dashboardCare");
    if (careContent) {
      if (!latest) {
        careContent.innerHTML = `<div class="panel-heading"><div><span class="eyebrow">Saved guidance</span><h2>Your latest routine</h2></div></div><div class="empty">Save an analysis before opening its related guidance.</div><button class="button secondary" data-page="analyze">Start an analysis</button>`;
        careContent.querySelector("[data-page]")?.addEventListener("click", () => { state.page = "analyze"; render(); });
      } else if (recommendationResult.value) {
        careContent.innerHTML = dashboardCareMarkup(recommendationResult.value);
        document.querySelector("#dashboardCareAction")?.addEventListener("click", () => {
          state.selectedAnalysisId = latest.analysis_id;
          state.page = "care";
          render();
        });
      } else if (recommendationResult.error.status === 404) {
        careContent.innerHTML = `<div class="panel-heading"><div><span class="eyebrow">Saved guidance</span><h2>Your latest routine</h2></div></div><div class="empty">No saved guidance is available for this check-in yet.</div><button id="dashboardCareAction" class="button secondary">Open routine guidance</button>`;
        document.querySelector("#dashboardCareAction")?.addEventListener("click", () => {
          state.selectedAnalysisId = latest.analysis_id;
          state.page = "care";
          render();
        });
      } else {
        careContent.innerHTML = `<div class="notice error">${escapeHtml(recommendationResult.error.message)}</div>`;
      }
    }
  } catch (error) {
    const metrics = document.querySelector("#dashboardMetrics");
    if (metrics) metrics.innerHTML = `<div class="notice error dashboard-error">${escapeHtml(error.message)}</div>`;
    for (const id of ["dashboardChart", "recentAnalyses", "dashboardProgress", "dashboardCare", "dashboardNotifications"]) {
      const target = document.querySelector(`#${id}`);
      if (target) target.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`;
    }
  }
}

function renderOnboarding() {
  const checkboxes = (name, options) => options.map(([value, label]) => `<label class="choice"><input type="checkbox" name="${name}" value="${escapeHtml(value)}" /><span>${escapeHtml(label)}</span></label>`).join("");
  shell(`
    <section class="onboarding-card">
      <div class="eyebrow">Profile setup · about 2 minutes</div>
      <h1>Let's make this personal.</h1>
      <p class="card-intro">Your answers help shape general recommendations and avoid ingredients you've told us to restrict. You can update them any time in Profile.</p>
      <form id="onboardingForm">
        <div class="field"><label for="onboardingSkinType">How would you describe your skin type? <span class="required">Required</span></label><select id="onboardingSkinType" required><option value="">Choose one</option>${[["oily","Oily"],["dry","Dry"],["combination","Combination"],["normal","Normal"],["sensitive","Sensitive"]].map(([v,l]) => `<option value="${v}">${l}</option>`).join("")}</select></div>
        <div class="onboarding-section"><div class="field-label">What would you like help with? <span class="required">Choose any</span></div><div class="choice-grid">${checkboxes("concern", [["acne","Breakouts or acne"],["dryness","Dryness"],["oiliness","Oiliness"],["redness","Redness or sensitivity"],["uneven_tone","Uneven tone or dark spots"],["texture","Texture or visible pores"],["dullness","Dullness"],["not_sure","I'm not sure yet"]])}</div></div>
        <div class="onboarding-section"><div class="field-label">What are your skincare goals? <span class="required">Choose any</span></div><div class="choice-grid">${checkboxes("goal", [["simple_routine","Keep my routine simple"],["hydration","Support hydration"],["breakout_support","Support breakout care"],["even_tone","Work on an even-looking tone"],["soothe_skin","Soothe sensitive-feeling skin"],["barrier_support","Support my skin barrier"],["learn_ingredients","Learn about ingredients"],["not_sure","I'm not sure yet"]])}</div></div>
        <div class="onboarding-section"><div class="field-label">Do you have any known skincare allergies? <span class="required">Please answer</span></div><div class="choice-grid single">${`<label class="choice"><input type="radio" name="allergyKnown" value="no" required /><span>No known allergies</span></label><label class="choice"><input type="radio" name="allergyKnown" value="yes" required /><span>Yes, I'd like to list them</span></label>`}</div><div id="allergyField" class="field conditional-field" hidden><label for="allergies">Allergies or triggers (separate with commas)</label><input id="allergies" placeholder="For example: fragrance, lanolin" /></div></div>
        <div class="onboarding-section"><div class="field-label">Any ingredients you avoid or are restricted from using? <span class="required">Please answer</span></div><div class="choice-grid single"><label class="choice"><input type="radio" name="restrictionKnown" value="no" required /><span>No restrictions</span></label><label class="choice"><input type="radio" name="restrictionKnown" value="yes" required /><span>Yes, I'd like to list them</span></label></div><div id="restrictionField" class="field conditional-field" hidden><label for="restrictions">Ingredients to avoid (separate with commas)</label><input id="restrictions" placeholder="For example: retinoids" /></div></div>
        <div class="grid-2"><div class="field"><label for="onboardingAge">Age <span class="optional">Optional</span></label><input id="onboardingAge" type="number" min="0" max="130" inputmode="numeric" placeholder="You can skip this" /></div><div class="field"><label for="onboardingGender">Gender <span class="optional">Optional</span></label><select id="onboardingGender"><option value="">Prefer not to say</option><option value="female">Female</option><option value="male">Male</option><option value="other">Another identity</option></select></div></div>
        <p class="notice">Your profile supports general personalization. It does not determine a diagnosis, and recommendations are not medical advice.</p>
        <div class="button-row" style="margin-top:16px"><button class="button" type="submit">Save profile and continue</button><span id="onboardingStatus" class="inline-status" role="status"></span></div>
      </form>
    </section>`);
  document.querySelectorAll('input[name="allergyKnown"]').forEach((input) => input.addEventListener("change", () => { document.querySelector("#allergyField").hidden = input.value !== "yes"; }));
  document.querySelectorAll('input[name="restrictionKnown"]').forEach((input) => input.addEventListener("change", () => { document.querySelector("#restrictionField").hidden = input.value !== "yes"; }));
  document.querySelector("#onboardingForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const checked = (name) => [...document.querySelectorAll(`input[name="${name}"]:checked`)].map((input) => input.value);
    const concerns = checked("concern").filter((value) => value !== "not_sure");
    const goals = checked("goal").filter((value) => value !== "not_sure");
    if (!checked("concern").length || !checked("goal").length) {
      setStatus("onboardingStatus", "Choose at least one option in both sections, including “I'm not sure yet” if you'd like.", "error");
      return;
    }
    const allergyKnown = document.querySelector('input[name="allergyKnown"]:checked')?.value;
    const restrictionKnown = document.querySelector('input[name="restrictionKnown"]:checked')?.value;
    const list = (id) => document.querySelector(`#${id}`).value.split(",").map((item) => item.trim()).filter(Boolean);
    const allergies = allergyKnown === "yes" ? list("allergies") : [];
    const ingredientRestrictions = restrictionKnown === "yes" ? list("restrictions") : [];
    if (allergyKnown === "yes" && !allergies.length) { setStatus("onboardingStatus", "Add at least one allergy or choose “No known allergies.”", "error"); return; }
    if (restrictionKnown === "yes" && !ingredientRestrictions.length) { setStatus("onboardingStatus", "Add at least one ingredient restriction or choose “No restrictions.”", "error"); return; }
    const button = event.currentTarget.querySelector("button[type=submit]");
    button.disabled = true;
    setStatus("onboardingStatus", "Saving your profile…");
    const age = document.querySelector("#onboardingAge").value;
    const payload = {
      skin_type: document.querySelector("#onboardingSkinType").value,
      skin_concerns: concerns,
      skincare_goals: goals,
      allergies,
      ingredient_restrictions: ingredientRestrictions,
      age: age ? Number(age) : null,
      gender: document.querySelector("#onboardingGender").value || null,
    };
    try {
      state.profile = await api("/users/me", { method: "PUT", body: JSON.stringify(payload) });
      state.page = "dashboard";
      render();
    } catch (error) {
      button.disabled = false;
      setStatus("onboardingStatus", error.message, "error");
    }
  });
}

function renderAnalyze() {
  shell(`
    <section class="card analysis-upload-card">
      <div class="section-title analysis-intro"><div><div class="eyebrow">Private skin check-in</div><h3>Start with a photo</h3><p class="card-intro">Choose a clear, well-lit image. JPEG, PNG, and WebP up to 5 MB are supported.</p></div><span class="analysis-target">Acne observations only</span></div>
      <form id="analysisForm">
        <label class="dropzone analysis-dropzone" for="photo"><div class="dropzone-content"><span class="drop-icon">＋</span><strong>Choose an image from your device</strong><small>The selected image is uploaded to your account for analysis and saved with the result.</small><span id="selectedFileName" class="selected-file-name" hidden></span><img id="preview" class="preview" alt="Preview of the selected skin image" hidden /></div><input id="photo" name="file" class="sr-only" type="file" accept="image/jpeg,image/png,image/webp" required /></label>
        <div class="button-row analysis-actions"><button class="button" type="submit">Analyze image</button><span id="analysisStatus" class="inline-status" role="status" aria-live="polite"></span></div>
      </form>
      <p class="notice analysis-disclaimer">SkinSense AI provides AI-generated observations for informational purposes only. It is not a medical diagnosis.</p>
    </section>
    <section id="analysisResult" class="card analysis-result-card" aria-live="polite" hidden></section>`);
  const input = document.querySelector("#photo");
  input.addEventListener("change", () => {
    const file = input.files?.[0];
    if (state.selectedPreviewUrl) URL.revokeObjectURL(state.selectedPreviewUrl);
    state.selectedPreviewUrl = "";
    state.selectedFile = file || null;
    const preview = document.querySelector("#preview");
    const fileName = document.querySelector("#selectedFileName");
    if (file) {
      state.selectedPreviewUrl = URL.createObjectURL(file);
      preview.src = state.selectedPreviewUrl;
      preview.hidden = false;
      fileName.textContent = file.name;
      fileName.hidden = false;
    } else {
      preview.removeAttribute("src");
      preview.hidden = true;
      fileName.textContent = "";
      fileName.hidden = true;
    }
    setStatus("analysisStatus", "");
  });
  document.querySelector("#analysisForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector("button[type=submit]");
    const file = state.selectedFile;
    if (!file) {
      setStatus("analysisStatus", "Choose an image before starting the analysis.", "error");
      return;
    }
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      setStatus("analysisStatus", "Choose a supported JPEG, PNG, or WebP image.", "error");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setStatus("analysisStatus", "The selected image exceeds the 5 MB upload limit.", "error");
      return;
    }
    const form = event.currentTarget;
    const originalLabel = button.textContent;
    button.disabled = true;
    button.innerHTML = `<span class="spinner" aria-hidden="true"></span> Analyzing…`;
    form.setAttribute("aria-busy", "true");
    setStatus("analysisStatus", "Analyzing and saving your observation…");
    try {
      const body = new FormData();
      body.append("file", file);
      const result = await api("/api/analysis/predict", { method: "POST", body });
      state.latestAnalysis = result;
      state.selectedAnalysisId = result.analysis_id;
      const section = document.querySelector("#analysisResult");
      section.hidden = false;
      section.innerHTML = resultMarkup(result);
      document.querySelector("#getCarePlan").addEventListener("click", () => { state.page = "care"; state.selectedAnalysisId = result.analysis_id; render(); });
      setStatus("analysisStatus", "Your observation has been saved.");
    } catch (error) { setStatus("analysisStatus", error.message, "error"); }
    finally {
      button.disabled = false;
      button.textContent = originalLabel;
      form.removeAttribute("aria-busy");
    }
  });
}

function resultMarkup(result) {
  const detections = result.detections || [];
  const confidenceThreshold = Number.isFinite(result.model?.confidence_threshold)
    ? `${Math.round(result.model.confidence_threshold * 100)}%`
    : "Not provided";
  return `<div class="section-title"><div><div class="eyebrow">Saved observation</div><h3>Acne detection summary</h3></div><span class="pill">${escapeHtml(result.model?.name || "Model")}</span></div>
    <div class="grid-3 result-metrics"><div class="metric"><span>Detected regions</span><strong>${Number.isFinite(result.detection_count) ? result.detection_count : "—"}</strong></div><div class="metric"><span>Image analysis</span><strong class="metric-label">${detections.length ? "Regions found" : "None found"}</strong></div><div class="metric"><span>Model confidence threshold</span><strong class="metric-label">${escapeHtml(confidenceThreshold)}</strong></div></div>
    ${detections.length ? `<div class="section-title"><h3>Detection details</h3><span class="muted-copy">Confidence describes model output, not medical certainty.</span></div><ul class="list detection-list">${detections.map((d, i) => {
      const box = d.bounding_box || {};
      const coordinates = ["x1", "y1", "x2", "y2"].every((key) => Number.isFinite(box[key]))
        ? `x1 ${Math.round(box.x1)}, y1 ${Math.round(box.y1)}, x2 ${Math.round(box.x2)}, y2 ${Math.round(box.y2)}`
        : "Bounding box not provided";
      const confidence = Number.isFinite(d.confidence) ? `${Math.round(d.confidence * 100)}%` : "Not provided";
      return `<li><strong>Region ${i + 1} · ${escapeHtml(d.class || d.class_name || "Acne")} · ${escapeHtml(confidence)} confidence</strong><p>Image bounds: ${escapeHtml(coordinates)}</p></li>`;
    }).join("")}</ul>` : `<p class="notice">No acne regions were detected in this image. A lack of detections does not rule out a skin concern.</p>`}
    <p class="notice analysis-disclaimer">SkinSense AI provides AI-generated observations for informational purposes only. It is not a medical diagnosis.</p>
    <div class="button-row" style="margin-top:15px"><button id="getCarePlan" class="button">View general care guidance</button><span class="profile-chip">Saved ${new Date(result.timestamp).toLocaleString()}</span></div>`;
}

async function renderHistory() {
  shell(`<section class="card history-card"><div class="panel-heading"><div><span class="eyebrow">Your skin journal</span><h2>Saved analyses</h2><p>Each check-in is linked to its saved image and model observation.</p></div><button class="button" data-page="analyze">New analysis</button></div><div id="historyContent" class="loading">Loading your saved check-ins…</div></section><section id="analysisDetail" class="card analysis-detail-card" hidden></section>`);
  try {
    const data = await api("/api/analysis/history?page=1&limit=50");
    const target = document.querySelector("#historyContent");
    if (!target) return;
    if (!data.items?.length) { target.innerHTML = `<div class="empty">No saved analyses yet. Start with a photo from the Analyze page.</div>`; return; }
    target.innerHTML = `<div class="history-list">${data.items.map((item) => {
      const date = new Date(item.timestamp);
      const dateText = Number.isNaN(date.valueOf()) ? "Date unavailable" : date.toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
      const threshold = Number.isFinite(item.model?.confidence_threshold)
        ? `${Math.round(item.model.confidence_threshold * 100)}% threshold`
        : "Threshold not provided";
      return `<article class="history-entry">
        <div class="history-entry-icon" aria-hidden="true">◉</div>
        <div class="history-entry-content">
          <div class="history-entry-heading"><div><span class="eyebrow">Acne check-in</span><h3>${escapeHtml(dateText)}</h3></div><span class="pill">${item.detection_count} ${item.detection_count === 1 ? "detection" : "detections"}</span></div>
          <div class="history-entry-meta"><span>${escapeHtml(item.model?.name || "Model not provided")}</span><span>${escapeHtml(threshold)}</span><span>${item.image_id ? "Saved image available" : "No saved image linked"}</span></div>
          <div class="button-row"><button class="button secondary history-detail" data-id="${escapeHtml(item.analysis_id)}">View details and image</button><button class="button ghost history-care" data-id="${escapeHtml(item.analysis_id)}">Care guidance</button></div>
        </div>
      </article>`;
    }).join("")}</div><p class="notice">These are acne-model observations, not clinical severity scores or proof of skin changes.</p>`;
    document.querySelectorAll(".history-detail").forEach((button) => button.addEventListener("click", () => loadAnalysisDetail(button.dataset.id)));
    document.querySelectorAll(".history-care").forEach((button) => button.addEventListener("click", () => { state.selectedAnalysisId = button.dataset.id; state.page = "care"; render(); }));
  } catch (error) {
    const target = document.querySelector("#historyContent");
    if (target) target.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`;
  }
}

function analysisDetailMarkup(result) {
  const detections = Array.isArray(result.detections) ? result.detections : [];
  const model = result.model || {};
  const confidenceThreshold = Number.isFinite(model.confidence_threshold)
    ? `${Math.round(model.confidence_threshold * 100)}%`
    : "Not provided";
  const detectionMarkup = detections.length
    ? `<ul class="list">${detections.map((detection, index) => {
      const box = detection.bounding_box || {};
      const coordinates = ["x1", "y1", "x2", "y2"].every((key) => Number.isFinite(box[key]))
        ? `x1 ${Math.round(box.x1)}, y1 ${Math.round(box.y1)}, x2 ${Math.round(box.x2)}, y2 ${Math.round(box.y2)}`
        : "Bounding box not available";
      const confidence = Number.isFinite(detection.confidence)
        ? `${Math.round(detection.confidence * 100)}%`
        : "Not provided";
      return `<li><strong>Detection ${index + 1} · ${escapeHtml(detection.class || "acne")} · ${confidence} confidence</strong><p>${escapeHtml(coordinates)}</p></li>`;
    }).join("")}</ul>`
    : `<p class="notice">No acne detections were returned for this analysis.</p>`;
  return `<div class="section-title"><div><div class="eyebrow">Saved analysis details</div><h3>${escapeHtml(result.condition || "Acne analysis")}</h3></div><button id="closeAnalysisDetail" class="button secondary">Close</button></div>
    <div class="grid-3 result-metrics"><div class="metric"><span>Detection count</span><strong>${Number.isFinite(result.detection_count) ? result.detection_count : "—"}</strong></div><div class="metric"><span>Model</span><strong class="metric-label">${escapeHtml(model.name || "Not provided")}</strong></div><div class="metric"><span>Confidence threshold</span><strong class="metric-label">${escapeHtml(confidenceThreshold)}</strong></div></div>
    <p class="profile-chip">Saved ${escapeHtml(result.timestamp ? new Date(result.timestamp).toLocaleString() : "time not provided")}</p>
    ${result.image_id ? `<div id="analysisImagePreview" class="analysis-image-preview"><div class="loading">Loading saved image…</div></div>` : `<div class="empty analysis-image-empty">No saved image is linked to this analysis.</div>`}
    <div class="section-title"><h3>Detections</h3></div>${detectionMarkup}
    <p class="notice analysis-disclaimer">SkinSense AI provides AI-generated observations for informational purposes only. It is not a medical diagnosis.</p>`;
}

async function loadAnalysisDetail(analysisId) {
  const target = document.querySelector("#analysisDetail");
  if (!target) return;
  clearDetailImage();
  state.viewedAnalysisId = analysisId;
  target.hidden = false;
  target.innerHTML = `<div class="loading">Loading analysis details…</div>`;
  try {
    const result = await api(`/api/analysis/${encodeURIComponent(analysisId)}`);
    if (state.viewedAnalysisId !== analysisId) return;
    target.innerHTML = analysisDetailMarkup(result);
    document.querySelector("#closeAnalysisDetail")?.addEventListener("click", () => {
      target.hidden = true;
      state.viewedAnalysisId = "";
      clearDetailImage();
    });
    if (result.image_id) {
      try {
        const imageBlob = await apiBlob(`/images/${encodeURIComponent(result.image_id)}`);
        const imageTarget = document.querySelector("#analysisImagePreview");
        if (state.viewedAnalysisId !== analysisId || !imageTarget) return;
        state.detailImageUrl = URL.createObjectURL(imageBlob);
        imageTarget.innerHTML = `<img src="${state.detailImageUrl}" alt="Saved image for analysis from ${escapeHtml(new Date(result.timestamp).toLocaleDateString())}" /><span>Private image · visible only in your account</span>`;
      } catch (error) {
        const imageTarget = document.querySelector("#analysisImagePreview");
        if (state.viewedAnalysisId === analysisId && imageTarget) {
          imageTarget.innerHTML = `<div class="notice error">${escapeHtml(error.message)} Analysis details are still available.</div>`;
        }
      }
    }
  } catch (error) {
    if (state.viewedAnalysisId === analysisId && document.querySelector("#analysisDetail")) {
      target.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`;
    }
  }
}

async function loadCare(analysisId = state.selectedAnalysisId) {
  const target = document.querySelector("#careContent");
  if (!target) return;
  if (!analysisId) { target.innerHTML = `<div class="empty">Save a skin analysis to get routine guidance based on your history.</div>`; return; }
  target.innerHTML = `<div class="loading">Loading guidance…</div>`;
  try {
    let recommendation;
    try { recommendation = await api(`/api/recommendations/${encodeURIComponent(analysisId)}`); }
    catch (error) {
      if (error.status !== 404) throw error;
      recommendation = await api(`/api/recommendations/${encodeURIComponent(analysisId)}`, { method: "POST" });
    }
    target.innerHTML = recommendationMarkup(recommendation);
  } catch (error) { target.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`; }
}

function routineMarkup(title, routine) {
  const steps = routine?.steps || [];
  return `<section class="routine-block"><h3>${escapeHtml(title)}</h3>${steps.length
    ? `<ol class="routine-steps">${steps.map((step) => `<li><span>${Number.isFinite(step.order) ? step.order : "•"}</span><div><strong>${escapeHtml(step.product_type.replaceAll("_", " "))}</strong><p>${escapeHtml(step.instruction)}</p></div></li>`).join("")}</ol>`
    : `<div class="empty">No steps available.</div>`}</section>`;
}

function recommendationMarkup(data) {
  return `<div class="section-title"><div><div class="eyebrow">Personalized general guidance</div><h3>${data.ai_detected_acne ? "A gentle routine to explore" : "Support your everyday routine"}</h3></div><span class="pill">Knowledge base ${escapeHtml(data.knowledge_base_version)}</span></div>
    <p class="notice">${escapeHtml(data.detection_count_note)}</p>
    ${data.personalization_notes?.length ? `<ul class="personalization-notes">${data.personalization_notes.map((note) => `<li>${escapeHtml(note)}</li>`).join("")}</ul>` : ""}
    <div class="grid-2 recommendation-routines">${routineMarkup("Morning", data.morning_routine)}${routineMarkup("Evening", data.evening_routine)}</div>
    <div class="section-title"><h3>Ingredient notes</h3></div><ul class="list">${(data.ingredient_recommendations || []).map((item) => `<li><strong>${escapeHtml(item.name)} <span class="pill">${escapeHtml(item.general_purpose)}</span></strong><p>${escapeHtml(item.explanation)} ${escapeHtml(item.suitability_note)}</p>${item.precautions?.length ? `<p style="margin-top:6px">Care: ${item.precautions.map(escapeHtml).join(" ")}</p>` : ""}</li>`).join("") || "<li>No ingredient suggestions for this analysis.</li>"}</ul>
    ${data.excluded_ingredients?.length ? `<p class="profile-chip">Excluded based on your profile: ${data.excluded_ingredients.map(escapeHtml).join(", ")}</p>` : ""}
    ${(data.cautions || []).length ? `<div class="notice warning">${data.cautions.map(escapeHtml).join(" ")}</div>` : ""}`;
}

async function renderCare() {
  shell(`<section class="card"><div class="panel-heading"><div><span class="eyebrow">My routine</span><h2>Guidance from your latest check-in</h2><p>Your most recent saved analysis is selected automatically.</p></div><button class="text-button" data-page="history">View history ↗</button></div><div id="careSource" class="loading">Finding your latest saved analysis…</div><div id="careContent" style="margin-top:18px"><div class="loading">Loading your routine…</div></div></section>`);
  const source = document.querySelector("#careSource");
  try {
    const history = await api("/api/analysis/history?page=1&limit=1");
    const latest = history.items?.[0];
    if (!latest) {
      source.innerHTML = `<div class="empty">No saved analyses yet. Your routine will use your latest analysis once you complete one.</div>`;
      document.querySelector("#careContent").innerHTML = `<div class="button-row"><button class="button" data-page="analyze">Start skin analysis</button></div>`;
      document.querySelectorAll("#careContent [data-page]").forEach((button) => button.addEventListener("click", () => { state.page = button.dataset.page; render(); }));
      return;
    }
    state.selectedAnalysisId = latest.analysis_id;
    const date = new Date(latest.timestamp).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
    const detections = Number(latest.detection_count) || 0;
    source.innerHTML = `<div class="routine-source"><span class="routine-source-icon">◷</span><span><strong>Based on your latest saved analysis</strong><small>${escapeHtml(date)} · ${detections} ${detections === 1 ? "detected region" : "detected regions"}</small></span></div>`;
    await loadCare(latest.analysis_id);
  } catch (error) {
    source.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`;
    document.querySelector("#careContent").innerHTML = "";
  }
}

const products = [
  { name: "B12 + Oat Extract 6.5% Gentle Cleanser", brand: "Minimalist", category: "Cleanser", brandFit: ["dry", "normal", "sensitive", "combination", "oily"], description: "A low-foaming gel-cream cleanser; the brand lists dry, dehydrated, and sensitive-skin concerns.", highlights: ["Oat extract", "Panthenol", "Hyaluronic acid"], url: "https://beminimalist.co/products/oat-extract-06-gentle-cleanser", note: "Check the full ingredient list and product directions." },
  { name: "Salicylic Acid + LHA 2% Cleanser", brand: "Minimalist", category: "Cleanser", brandFit: ["oily", "combination"], description: "A rinse-off cleanser combining salicylic acid and LHA; the brand describes it for oily, combination, and acne-prone skin.", highlights: ["Salicylic acid", "Capryloyl salicylic acid (LHA)"], url: "https://beminimalist.co/products/salicylic-lha-2-cleanser", note: "Exfoliating actives can irritate; follow the brand's label." },
  { name: "Salicylic Acid 2% Face Serum", brand: "Minimalist", category: "Serum", brandFit: ["oily", "combination"], description: "A leave-on exfoliating serum. The listed formula includes salicylic, glycolic, and lactic acids.", highlights: ["Salicylic acid", "Glycolic acid", "Lactic acid"], url: "https://beminimalist.co/products/salicylic-acid-2", note: "This is a multi-acid formula. Read the full label and introduce cautiously." },
  { name: "Vitamin B5 10% Moisturizer", brand: "Minimalist", category: "Moisturizer", brandFit: ["oily", "combination"], description: "A lightweight, oil-free moisturizer that the brand describes for oily and combination skin.", highlights: ["Panthenol (Vitamin B5)"], url: "https://beminimalist.co/products/vitamin-b5-10-moisturizer", note: "Brand-listed skin types are not a guarantee of individual suitability." },
  { name: "Marula Oil 5% Face Moisturizer", brand: "Minimalist", category: "Moisturizer", brandFit: ["dry", "normal"], description: "A richer moisturizer that the brand describes for dry, damaged, and normal skin.", highlights: ["Marula oil", "Vitamin E", "Vitamin F"], url: "https://beminimalist.co/products/marula-05-moisturizer", note: "Check the full ingredient list for your allergies or restrictions." },
  { name: "B12 + Repair Complex 5.5% Face Moisturizer", brand: "Minimalist", category: "Moisturizer", brandFit: ["sensitive", "dry", "normal"], description: "A lightweight moisturizer with Vitamin B12 and ceramides; the brand describes it for sensitive, irritated skin.", highlights: ["Vitamin B12", "Ceramides", "Panthenol"], url: "https://beminimalist.co/products/vitamin-b12-repair-complex-5-5-face-moisturizer", note: "Brand descriptions do not replace checking the complete product label." },
  { name: "Multi-Vitamin SPF 50 Sunscreen", brand: "Minimalist", category: "Sunscreen", brandFit: ["oily", "dry", "normal", "combination", "sensitive"], description: "A broad-spectrum SPF 50, PA++++ sunscreen. The brand lists it for multiple skin types.", highlights: ["SPF 50", "PA++++", "Vitamins B, E, and F"], url: "https://beminimalist.co/products/multi-vitamin-spf-50", note: "Recheck the current label and apply as directed by the manufacturer." },
  { name: "Light Fluid SPF 50 Sunscreen", brand: "Minimalist", category: "Sunscreen", brandFit: ["oily", "dry", "normal", "combination", "sensitive"], description: "A lightweight, water-resistant SPF 50, PA++++ sunscreen; the brand describes it for all skin types.", highlights: ["SPF 50", "PA++++", "Water resistant"], url: "https://beminimalist.co/products/light-fluid-spf-50-sunscreen", note: "Recheck the current label and apply as directed by the manufacturer." },
];

function renderProductCards(query = "", category = "all", skinType = "all") {
  const target = document.querySelector("#productGrid");
  if (!target) return;
  const term = query.trim().toLocaleLowerCase();
  const filtered = products.filter((product) => {
    const matchesText = `${product.name} ${product.brand} ${product.category} ${product.highlights.join(" ")}`.toLocaleLowerCase().includes(term);
    const matchesCategory = category === "all" || product.category.toLocaleLowerCase() === category;
    const matchesSkin = skinType === "all" || product.brandFit.includes(skinType);
    return matchesText && matchesCategory && matchesSkin;
  });
  target.innerHTML = filtered.length ? filtered.map((product) => `<article class="product-card"><div class="product-visual ${escapeHtml(product.category.toLowerCase())}"><span>${escapeHtml(product.category)}</span><strong>${escapeHtml(product.name.split(" ").slice(0, 2).join(" "))}</strong><small>${escapeHtml(product.brand)}</small></div><div class="product-body"><div class="product-meta"><span>${escapeHtml(product.brand)}</span><span class="product-category">${escapeHtml(product.category)}</span></div><h3>${escapeHtml(product.name)}</h3><p>${escapeHtml(product.description)}</p><div class="product-tags">${product.highlights.map((item) => `<span>${escapeHtml(item)}</span>`).join("")}</div><div class="product-fit"><small>Brand-listed for</small><span>${escapeHtml(product.brandFit.map((type) => type[0].toUpperCase() + type.slice(1)).join(" · "))}</span></div><p class="product-note">${escapeHtml(product.note)}</p><a class="button secondary" href="${escapeHtml(product.url)}" target="_blank" rel="noopener noreferrer">View current details ↗</a></div></article>`).join("") : `<div class="empty product-empty">No products match those filters. Try a different search or skin type.</div>`;
}

async function renderIngredients() {
  shell(`<section class="card product-catalog"><div class="panel-heading"><div><span class="eyebrow">India · official brand pages</span><h2>Product finder</h2><p>Browse products by category and the skin types listed by each brand.</p></div><span class="catalog-count">${products.length} products</span></div><div class="product-filters"><div class="field"><label for="productQuery">Search products</label><input id="productQuery" placeholder="Search product, brand, or ingredient" /></div><div class="field"><label for="productCategory">Category</label><select id="productCategory"><option value="all">All categories</option><option value="cleanser">Cleansers</option><option value="moisturizer">Moisturizers</option><option value="sunscreen">Sunscreens</option><option value="serum">Serums</option></select></div><div class="field"><label for="productSkinType">Brand-listed skin type</label><select id="productSkinType"><option value="all">All types</option><option value="oily">Oily</option><option value="dry">Dry</option><option value="combination">Combination</option><option value="normal">Normal</option><option value="sensitive">Sensitive</option></select></div></div><div id="productGrid" class="product-grid"></div><p class="notice">Product details are summarized from official brand pages and may change. Brand-listed skin types are not independent suitability assessments. Review the current full ingredient list and product label before buying or use.</p></section>
    <section class="card"><h3>Ingredient library</h3><p class="card-intro">Look up ingredient purpose, precautions, and source links.</p><form id="ingredientSearch" class="button-row"><div class="field" style="flex:1;margin:0"><label class="sr-only" for="ingredientQuery">Ingredient search</label><input id="ingredientQuery" placeholder="Try niacinamide or salicylic acid" /></div><button class="button" type="submit">Search</button></form><div id="ingredientResults" style="margin-top:16px"><div class="loading">Loading ingredient catalog…</div></div></section>
    <section class="card"><h3>Check an ingredient combination</h3><p class="card-intro">Enter 2–10 catalog ingredient names, IDs, or aliases. Your profile restrictions are considered.</p><form id="compatForm"><div class="field"><label for="compatIngredients">Ingredients, separated by commas</label><input id="compatIngredients" placeholder="niacinamide, salicylic acid" required /></div><button class="button" type="submit">Check combination</button><p id="compatStatus" class="inline-status" role="status"></p></form><div id="compatResult"></div></section>`);
  const productQuery = document.querySelector("#productQuery");
  const refreshProducts = () => renderProductCards(productQuery.value, document.querySelector("#productCategory").value, document.querySelector("#productSkinType").value);
  productQuery.addEventListener("input", debounce(refreshProducts, 150));
  document.querySelector("#productCategory").addEventListener("change", refreshProducts);
  document.querySelector("#productSkinType").addEventListener("change", refreshProducts);
  renderProductCards();
  document.querySelector("#ingredientSearch").addEventListener("submit", async (event) => { event.preventDefault(); await searchIngredients(document.querySelector("#ingredientQuery").value.trim()); });
  document.querySelector("#ingredientQuery").addEventListener("input", debounce((event) => searchIngredients(event.target.value.trim()), 300));
  document.querySelector("#compatForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const ingredients = document.querySelector("#compatIngredients").value.split(",").map((value) => value.trim()).filter(Boolean);
    const button = event.currentTarget.querySelector("button"); button.disabled = true;
    try {
      const data = await api("/api/ingredients/check", { method: "POST", body: JSON.stringify({ ingredients }) });
      document.querySelector("#compatResult").innerHTML = compatibilityMarkup(data);
      setStatus("compatStatus", "");
    } catch (error) { setStatus("compatStatus", error.message, "error"); }
    finally { button.disabled = false; }
  });
  await searchIngredients("");
}

function compatibilityMarkup(data) {
  const selected = data.selected_ingredients || [];
  const names = Object.fromEntries(selected.map((item) => [item.id, item.name]));
  const assessmentLabels = {
    user_restriction: "Profile restriction found",
    use_caution: "Use caution",
    formulation_dependent: "Depends on product formulation",
    evidence_limited: "No pair-specific guidance found",
    not_applicable: "No pair to assess",
  };
  const categoryLabels = {
    user_restricted: "Profile restriction",
    careful_introduction: "Introduce cautiously",
    formulation_dependent: "Formulation dependent",
    evidence_limited: "Evidence limited",
  };
  const pairs = (data.pair_assessments || []).map((pair) => {
    const pairNames = (pair.ingredient_ids || []).map((id) => names[id] || id.replaceAll("_", " "));
    const sources = (pair.source_urls || []).map((url) => `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`).join(" · ");
    return `<li><div class="pair-heading"><strong>${pairNames.map(escapeHtml).join(" + ")}</strong><span class="pill">${escapeHtml(categoryLabels[pair.category] || pair.category)}</span></div><h4>${escapeHtml(pair.title)}</h4><p>${escapeHtml(pair.explanation)}</p>${sources ? `<p class="pair-sources">${sources}</p>` : ""}</li>`;
  }).join("");
  const warnings = (data.irritation_concerns || []).map((warning) => {
    const ingredientName = names[warning.ingredient_id];
    return `<li><strong>${escapeHtml(ingredientName || (warning.category === "profile" ? "Profile note" : "General note"))}</strong><p>${escapeHtml(warning.message)}</p></li>`;
  }).join("");
  const acidsSelected = selected.some((item) => ["salicylic_acid", "lactic_acid", "glycolic_acid"].includes(item.id));
  const assessmentNotice = (data.precautions || []).find((note) => note.startsWith("Ingredient-name checks cannot"));
  const generalPrecautions = [...new Set((data.precautions || []).filter((note) =>
    !note.startsWith("Ingredient names alone cannot") &&
    !note.startsWith("Ingredient-name checks cannot") &&
    (acidsSelected || !note.startsWith("Use broad-spectrum sun protection when using exfoliating acids."))
  ))];
  const overall = assessmentLabels[data.overall_assessment] || data.overall_assessment.replaceAll("_", " ");
  return `<div class="compat-result">
    <div class="section-title"><div><div class="eyebrow">Combination check</div><h3>${escapeHtml(overall)}</h3></div><span class="pill">${escapeHtml(data.overall_assessment.replaceAll("_", " "))}</span></div>
    <div class="selected-ingredients"><span>Checked ingredients</span>${selected.map((item) => `<span class="ingredient-chip">${escapeHtml(item.name)}${item.user_restricted ? " · profile restriction" : ""}</span>`).join("")}</div>
    <ul class="list pair-list">${pairs}</ul>
    ${warnings ? `<details class="info-details"><summary>Ingredient and profile notes (${(data.irritation_concerns || []).length})</summary><ul class="list">${warnings}</ul></details>` : ""}
    ${generalPrecautions.length ? `<details class="info-details"><summary>General use reminders</summary><ul class="list">${generalPrecautions.map((note) => `<li><p>${escapeHtml(note)}</p></li>`).join("")}</ul></details>` : ""}
    <p class="notice">${escapeHtml(assessmentNotice || "Ingredient-name checks cannot determine product safety; concentration, formulation, schedule, and individual tolerance matter.")}</p>
  </div>`;
}

function debounce(fn, delay) { let timer; return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), delay); }; }

async function searchIngredients(query) {
  const target = document.querySelector("#ingredientResults");
  if (!target) return;
  target.innerHTML = `<div class="loading">Loading ingredients…</div>`;
  try {
    const path = query ? `/api/ingredients/search?q=${encodeURIComponent(query)}` : "/api/ingredients";
    const data = await api(path);
    target.innerHTML = data.ingredients?.length ? `<ul class="list">${data.ingredients.map((item) => `<li><strong>${escapeHtml(item.name)} <span class="pill">${escapeHtml(item.general_purpose)}</span></strong><p>${escapeHtml(item.suitability_note)}</p>${item.precautions?.length ? `<p style="margin-top:5px">Precautions: ${item.precautions.map(escapeHtml).join(" ")}</p>` : ""}${item.source_urls?.length ? `<p style="margin-top:5px">${item.source_urls.map((url) => `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`).join(" · ")}</p>` : ""}</li>`).join("")}</ul>` : `<div class="empty">No matching ingredients found.</div>`;
  } catch (error) { target.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`; }
}

const learningResources = [
  { title: "Acne care: gentle habits that help", source: "American Academy of Dermatology", topic: "Daily care", summary: "Gentle cleansing, avoiding scrubbing, and giving a routine time can help reduce irritation during acne care.", url: "https://www.aad.org/public/diseases/acne/skin-care/tips" },
  { title: "Why moisturizer can matter with acne", source: "American Academy of Dermatology", topic: "Moisturizing", summary: "Some acne treatments dry or irritate skin; dermatologists may include an oil-free or non-comedogenic moisturizer.", url: "https://www.aad.org/public/diseases/acne/skin-care/moisturizer" },
  { title: "How to choose acne-friendly skin care", source: "American Academy of Dermatology", topic: "Product labels", summary: "Look for non-comedogenic or oil-free labels and avoid products that irritate your skin.", url: "https://www.aad.org/public/diseases/acne/skin-care/habits-stop" },
  { title: "What to know about facial acids", source: "Cleveland Clinic", topic: "Ingredients", summary: "A plain-language overview of common facial acids and why formulation and individual tolerance matter.", url: "https://health.clevelandclinic.org/guide-to-facial-acids" },
  { title: "Build a skin care routine on a budget", source: "American Academy of Dermatology", topic: "Simple routines", summary: "A simple cleanser, moisturizer, and sunscreen routine can be a practical starting point; more products are not always needed.", url: "https://www.aad.org/public/everyday-care/skin-care-basics/care/skin-care-budget" },
  { title: "When acne needs professional care", source: "American Academy of Dermatology", topic: "Getting help", summary: "A dermatologist can help with persistent acne, painful lesions, or scarring and tailor a treatment plan.", url: "https://www.aad.org/public/diseases/acne/derm-treat/treat" },
];

function renderCommunityCards(query = "", topic = "all") {
  const target = document.querySelector("#learningGrid");
  if (!target) return;
  const term = query.trim().toLowerCase();
  const items = learningResources.filter((item) => (topic === "all" || item.topic === topic) && `${item.title} ${item.source} ${item.summary} ${item.topic}`.toLowerCase().includes(term));
  target.innerHTML = items.length ? items.map((item) => `<article class="resource-card"><span class="resource-topic">${escapeHtml(item.topic)}</span><h3>${escapeHtml(item.title)}</h3><p>${escapeHtml(item.summary)}</p><div class="resource-footer"><span>${escapeHtml(item.source)}</span><a href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">Read resource ↗</a></div></article>`).join("") : `<div class="empty">No learning resources match this search.</div>`;
}

function renderCommunity() {
  const topics = [...new Set(learningResources.map((item) => item.topic))];
  shell(`<section class="learning-banner"><div><span class="eyebrow">Community learning hub</span><h2>Small, steady habits count.</h2><p>Explore skin care explainers from dermatology and health organizations. This is an educational library, not a member discussion board.</p></div><div class="learning-mark">✳</div></section><section class="card"><div class="panel-heading"><div><span class="eyebrow">Browse and learn</span><h2>Skin care resources</h2></div><span class="catalog-count">${learningResources.length} resources</span></div><div class="product-filters resource-filters"><div class="field"><label for="resourceQuery">Search resources</label><input id="resourceQuery" placeholder="Try sunscreen, acne, or ingredients" /></div><div class="field"><label for="resourceTopic">Topic</label><select id="resourceTopic"><option value="all">All topics</option>${topics.map((topic) => `<option value="${escapeHtml(topic)}">${escapeHtml(topic)}</option>`).join("")}</select></div></div><div id="learningGrid" class="resource-grid"></div></section><p class="notice">Resources open on their original publisher websites. SkinSense AI does not diagnose skin conditions. For persistent, painful, or scarring acne, seek advice from a qualified healthcare professional.</p>`);
  const query = document.querySelector("#resourceQuery");
  const update = () => renderCommunityCards(query.value, document.querySelector("#resourceTopic").value);
  query.addEventListener("input", debounce(update, 150));
  document.querySelector("#resourceTopic").addEventListener("change", update);
  renderCommunityCards();
}

function updateNotificationBadge() {
  const badge = document.querySelector("#notificationsBadge");
  if (!badge) return;
  badge.textContent = state.unreadCount > 99 ? "99+" : String(state.unreadCount);
  badge.hidden = state.unreadCount === 0;
}

async function renderNotifications() {
  shell(`<section class="card">
    <div class="panel-heading"><div><span class="eyebrow">Account updates</span><h2>Notifications</h2><p id="notificationUnreadCount">Loading unread count…</p></div><button id="markAllNotificationsRead" class="button secondary" disabled>Mark all as read</button></div>
    <p id="notificationStatus" class="inline-status" role="status"></p>
    <div id="notificationsContent" class="loading" aria-live="polite">Loading notifications…</div>
  </section>`);
  await loadNotifications(state.notificationsPage);
}

async function loadNotifications(page = state.notificationsPage) {
  const target = document.querySelector("#notificationsContent");
  if (!target) return false;
  state.notificationsPage = Math.max(1, page);
  target.innerHTML = `<div class="loading">Loading notifications…</div>`;
  setStatus("notificationStatus", "");
  try {
    const [data, unread] = await Promise.all([
      api(`/api/notifications?page=${state.notificationsPage}&limit=20`),
      api("/api/notifications/unread-count"),
    ]);
    if (!document.querySelector("#notificationsContent")) return false;
    const lastPage = Math.max(1, data.total_pages);
    if (state.notificationsPage > lastPage) {
      return loadNotifications(lastPage);
    }
    state.notificationsPage = data.page;
    state.unreadCount = unread.unread_count;
    updateNotificationBadge();
    const unreadCount = document.querySelector("#notificationUnreadCount");
    if (unreadCount) unreadCount.textContent = `${state.unreadCount} unread`;
    const markAllButton = document.querySelector("#markAllNotificationsRead");
    if (markAllButton) markAllButton.disabled = state.unreadCount === 0;
    const items = data.items || [];
    target.innerHTML = items.length
      ? `<ul class="list notifications-list">${items.map((item) => `<li class="notification-card ${item.is_read ? "" : "is-unread"}">
          <div class="notification-heading"><span class="notification-indicator" aria-hidden="true"></span><div><div class="notification-title-row"><strong>${escapeHtml(item.title)}</strong><span class="notification-read-state">${item.is_read ? "Read" : "Unread"}</span></div><span class="pill">${escapeHtml(item.notification_type.replaceAll("_", " "))}</span></div></div>
          <p>${escapeHtml(item.message)}</p>
          <p class="muted-copy"><time datetime="${escapeHtml(item.created_at)}">${escapeHtml(new Date(item.created_at).toLocaleString())}</time>${item.related_analysis_id ? ` · Analysis ${escapeHtml(item.related_analysis_id)}` : ""}</p>
          <div class="button-row" style="margin-top:10px">
            ${item.is_read ? "" : `<button class="button secondary notification-action" data-action="read" data-id="${escapeHtml(item.notification_id)}" aria-label="Mark ${escapeHtml(item.title)} as read">Mark as read</button>`}
            <button class="button danger notification-action" data-action="delete" data-id="${escapeHtml(item.notification_id)}" aria-label="Delete ${escapeHtml(item.title)}">Delete</button>
          </div>
        </li>`).join("")}</ul>
        <div class="button-row" style="margin-top:14px"><button id="previousNotifications" class="button secondary" ${data.page <= 1 ? "disabled" : ""}>Previous</button><span class="profile-chip">Page ${data.page} of ${lastPage}</span><button id="nextNotifications" class="button secondary" ${data.page >= lastPage ? "disabled" : ""}>Next</button></div>`
      : `<div class="empty">You have no notifications.</div>`;
    document.querySelector("#markAllNotificationsRead")?.addEventListener("click", () => updateNotification("all"));
    document.querySelectorAll(".notification-action").forEach((button) => button.addEventListener("click", () => updateNotification(button.dataset.action, button.dataset.id)));
    document.querySelector("#previousNotifications")?.addEventListener("click", () => loadNotifications(state.notificationsPage - 1));
    document.querySelector("#nextNotifications")?.addEventListener("click", () => loadNotifications(state.notificationsPage + 1));
    return true;
  } catch (error) {
    const currentTarget = document.querySelector("#notificationsContent");
    if (currentTarget) currentTarget.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`;
    setStatus("notificationStatus", error.message, "error");
    return false;
  }
}

async function updateNotification(action, notificationId = "") {
  const requests = {
    all: ["/api/notifications/read-all", "PATCH"],
    read: [`/api/notifications/${encodeURIComponent(notificationId)}/read`, "PATCH"],
    delete: [`/api/notifications/${encodeURIComponent(notificationId)}`, "DELETE"],
  };
  const request = requests[action];
  if (!request) return;
  try {
    await api(request[0], { method: request[1] });
    if (await loadNotifications(state.notificationsPage)) {
      setStatus("notificationStatus", action === "delete" ? "Notification deleted." : "Notification status updated.");
    }
  } catch (error) {
    setStatus("notificationStatus", error.message, "error");
  }
}

function analysisComparisonMarkup(result) {
  const earlier = result.earlier_analysis;
  const later = result.later_analysis;
  const change = result.detection_count_change;
  const changeText = change == null ? "Not available" : `${change > 0 ? "+" : ""}${change}`;
  const confidenceChange = result.average_confidence_change;
  const confidenceText = confidenceChange == null
    ? "Not available"
    : `${confidenceChange > 0 ? "+" : ""}${(confidenceChange * 100).toFixed(1)} percentage points`;
  const analysisSummary = (label, item) => `<div class="metric"><span>${label}</span><strong>${item.detection_count ?? "—"}</strong><small>${escapeHtml(new Date(item.timestamp).toLocaleString())}</small></div>`;
  return `<div class="section-title"><div><div class="eyebrow">Saved model observations</div><h3>Analysis comparison</h3></div><span class="pill">${escapeHtml(result.model_comparison_status.replaceAll("_", " "))}</span></div>
    <div class="grid-2">${analysisSummary("Earlier · detections", earlier)}${analysisSummary("Later · detections", later)}</div>
    <ul class="list" style="margin-top:12px">
      <li><strong>Time between analyses</strong><p>${Number(result.time_interval_days).toFixed(1)} days</p></li>
      <li><strong>Detection-count change</strong><p>${escapeHtml(changeText)}</p></li>
      <li><strong>Average-confidence change</strong><p>${escapeHtml(confidenceText)}</p></li>
      <li><strong>Comparison available</strong><p>${result.comparison_available ? "Yes" : "No"}</p></li>
    </ul>
    ${(result.notes || []).length ? `<ul class="list" style="margin-top:12px">${result.notes.map((note) => `<li><p>${escapeHtml(note)}</p></li>`).join("")}</ul>` : ""}
    <p class="notice">${escapeHtml(result.limitation_notice)}</p>`;
}

async function renderProgress() {
  shell(`<section id="progressSummary" class="grid-3"><div class="card loading">Loading progress…</div></section>
    <section class="card"><div class="panel-heading"><div><h3>Detection-count chart</h3><p>Saved acne-model observations over time.</p></div></div><div id="progressChart" class="chart-loading">Loading chart data…</div></section>
    <section class="card"><h3>Observation history</h3><div id="progressHistory" class="loading">Loading saved observations…</div></section>
    <section class="card"><h3>Compare saved analyses</h3><p class="card-intro">Compare two model observations. Detection counts are not clinical severity scores or proof of improvement.</p><form id="analysisCompareForm"><div class="grid-2"><div class="field"><label for="compareAnalysis1">Analysis one</label><select id="compareAnalysis1" required></select></div><div class="field"><label for="compareAnalysis2">Analysis two</label><select id="compareAnalysis2" required></select></div></div><button id="compareAnalyses" class="button" type="submit">Compare analyses</button><p id="comparisonStatus" class="inline-status" role="status"></p></form><div id="comparisonResult"></div></section>`);
  try {
    const [summary, history, chart] = await Promise.all([
      api("/api/progress/summary"),
      api("/api/progress/history?page=1&limit=50"),
      api("/api/progress/chart-data?page=1&limit=100"),
    ]);
    document.querySelector("#progressSummary").innerHTML = `<div class="metric"><span>Saved analyses</span><strong>${summary.total_analyses}</strong></div><div class="metric"><span>Latest detections</span><strong>${summary.latest_detection_count ?? "—"}</strong></div><div class="metric"><span>Change from prior</span><strong>${summary.detection_count_change == null ? "—" : `${summary.detection_count_change > 0 ? "+" : ""}${summary.detection_count_change}`}</strong></div>`;
    document.querySelector("#progressChart").innerHTML = dashboardChartMarkup(chart.items);
    document.querySelector("#progressHistory").innerHTML = history.items?.length ? `<div class="table-wrap"><table><thead><tr><th>Date</th><th>Detections</th><th>Average confidence</th></tr></thead><tbody>${history.items.map((item) => `<tr><td>${new Date(item.timestamp).toLocaleDateString()}</td><td>${item.detection_count ?? "—"}</td><td>${item.average_confidence == null ? "—" : `${Math.round(item.average_confidence * 100)}%`}</td></tr>`).join("")}</tbody></table></div><p class="notice">${escapeHtml(history.limitation_notice)}</p>` : `<div class="empty">Save a few analyses to see your history here.</div>`;
    document.querySelector("#progressSummary").insertAdjacentHTML("afterend", `<p class="notice">${escapeHtml(summary.limitation_notice)} ${summary.notes?.map(escapeHtml).join(" ") || ""}</p>`);
    const analyses = history.items || [];
    const options = analyses.map((item) => `<option value="${escapeHtml(item.analysis_id)}">${escapeHtml(new Date(item.timestamp).toLocaleString())} · ${escapeHtml(item.analysis_id.slice(0, 8))}</option>`).join("");
    document.querySelector("#compareAnalysis1").innerHTML = `<option value="">Choose an analysis</option>${options}`;
    document.querySelector("#compareAnalysis2").innerHTML = `<option value="">Choose an analysis</option>${options}`;
    if (analyses.length >= 2) {
      document.querySelector("#compareAnalysis1").value = analyses[1].analysis_id;
      document.querySelector("#compareAnalysis2").value = analyses[0].analysis_id;
    }
    document.querySelector("#compareAnalyses").disabled = analyses.length < 2;
    if (analyses.length < 2) setStatus("comparisonStatus", "At least two saved analyses are required.");
    document.querySelector("#analysisCompareForm").addEventListener("submit", async (event) => {
      event.preventDefault();
      const firstId = document.querySelector("#compareAnalysis1").value;
      const secondId = document.querySelector("#compareAnalysis2").value;
      if (!firstId || !secondId || firstId === secondId) {
        setStatus("comparisonStatus", "Choose two different saved analyses.", "error");
        return;
      }
      const button = document.querySelector("#compareAnalyses");
      button.disabled = true;
      try {
        const result = await api(`/api/progress/compare/${encodeURIComponent(firstId)}/${encodeURIComponent(secondId)}`);
        document.querySelector("#comparisonResult").innerHTML = analysisComparisonMarkup(result);
        setStatus("comparisonStatus", "");
      } catch (error) {
        setStatus("comparisonStatus", error.message, "error");
      } finally {
        if (document.querySelector("#compareAnalyses")) document.querySelector("#compareAnalyses").disabled = false;
      }
    });
  } catch (error) {
    const target = document.querySelector("#progressSummary");
    if (target) target.innerHTML = `<div class="notice error">${escapeHtml(error.message)}</div>`;
  }
}

function renderProfile() {
  const profile = state.profile || {};
  const commaList = (items) => Array.isArray(items) ? items.join(", ") : "";
  shell(`<form id="profileForm" class="card"><h3>About your skin</h3><p class="card-intro">These details are optional and can guide recommendations. Avoid entering information you don't want saved to your account.</p><div class="grid-2"><div class="field"><label for="skinType">Skin type</label><select id="skinType"><option value="">Not set</option>${["oily", "dry", "combination", "normal", "sensitive"].map((value) => `<option value="${value}" ${profile.skin_type === value ? "selected" : ""}>${value[0].toUpperCase() + value.slice(1)}</option>`).join("")}</select></div><div class="field"><label for="age">Age (optional)</label><input id="age" type="number" min="0" max="130" value="${profile.age ?? ""}" /></div><div class="field"><label for="gender">Gender (optional)</label><select id="gender"><option value="">Prefer not to say</option>${[["female","Female"],["male","Male"],["other","Another identity"]].map(([v,l]) => `<option value="${v}" ${profile.gender === v ? "selected" : ""}>${l}</option>`).join("")}</select></div><div class="field"><label for="concerns">Skin concerns</label><input id="concerns" value="${escapeHtml(commaList(profile.skin_concerns))}" placeholder="acne, dryness" /></div><div class="field"><label for="goals">Skincare goals</label><input id="goals" value="${escapeHtml(commaList(profile.skincare_goals))}" placeholder="hydration, simple routine" /></div><div class="field"><label for="allergies">Allergies</label><input id="allergies" value="${escapeHtml(commaList(profile.allergies))}" placeholder="fragrance" /></div><div class="field"><label for="restrictions">Ingredient restrictions</label><input id="restrictions" value="${escapeHtml(commaList(profile.ingredient_restrictions))}" placeholder="retinoids" /></div></div><button class="button" type="submit">Save profile</button><p id="profileStatus" class="inline-status" role="status"></p></form>`);
  document.querySelector("#profileForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const list = (id) => document.querySelector(`#${id}`).value.split(",").map((item) => item.trim()).filter(Boolean);
    const ageValue = document.querySelector("#age").value;
    const payload = {
      skin_type: document.querySelector("#skinType").value || null,
      gender: document.querySelector("#gender").value || null,
      age: ageValue ? Number(ageValue) : null,
      skin_concerns: list("concerns"), skincare_goals: list("goals"),
      allergies: list("allergies"), ingredient_restrictions: list("restrictions"),
    };
    const button = event.currentTarget.querySelector("button"); button.disabled = true;
    try { state.profile = await api("/users/me", { method: "PUT", body: JSON.stringify(payload) }); setStatus("profileStatus", "Profile saved."); }
    catch (error) { setStatus("profileStatus", error.message, "error"); }
    finally { button.disabled = false; }
  });
}

function render() {
  if (state.page !== "analyze") clearSelectedPreview();
  if (state.page !== "history") clearDetailImage();
  if (!state.token) { if (state.page === "auth") renderAuth(); else renderLanding(); return; }
  const renderers = { onboarding: renderOnboarding, dashboard: renderDashboard, analyze: renderAnalyze, history: renderHistory, care: renderCare, ingredients: renderIngredients, progress: renderProgress, notifications: renderNotifications, profile: renderProfile, community: renderCommunity };
  (renderers[state.page] || renderAnalyze)();
}

async function start() {
  if (state.token) {
    try { state.profile = await api("/users/me"); }
    catch { state.profile = null; }
  }
  render();
}

start();
