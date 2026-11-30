"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const view = $("#view");
const picker = $("#project-picker");
const notice = $("#notice");
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const labels = {
  overview: "Overview", projects: "Projects", studio: "Interview Studio",
  evidence: "Evidence Board", coach: "Voice Coach", new: "New project",
  interview: "Saved interview",
};
const statuses = ["Supported", "Contradicted", "Mixed evidence", "Insufficient evidence", "Untested"];
const draftInterviews = new Map();
const coachLogs = new Map();
const onboarding = {};
let projects = [];
let active = null;
let workspace = null;
let routeVersion = 0;
let recognition = null;
let captureCleanup = null;
let lastSpoken = "";

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function button(label, attributes = "", style = "") {
  return `<button type="button" class="button ${style}" ${attributes}>${esc(label)}</button>`;
}

function link(label, href, style = "") {
  return `<a class="button ${style}" href="${href}">${esc(label)}</a>`;
}

function tag(label, count = null) {
  return `<span class="tag ${label.toLowerCase().replaceAll(" ", "-")}">${esc(label)}${count === null ? "" : ` · ${count}`}</span>`;
}

function head(kicker, title, description) {
  return `<div class="page-head"><div class="kicker">${esc(kicker)}</div>
    <h1>${esc(title)}</h1><p>${esc(description)}</p></div>`;
}

function announce(message, error = false) {
  notice.textContent = message;
  notice.classList.toggle("error", error);
}

async function api(path, method = "GET", data = {}) {
  const options = { method };
  if (method !== "GET") {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(data);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed.");
  return result;
}

async function performing(control, work) {
  control.disabled = true;
  announce("");
  try {
    await work();
  } catch (error) {
    announce(error.message, true);
  } finally {
    control.disabled = false;
  }
}

function route() {
  const [page, id] = location.hash.slice(1).split("/");
  return { page: Object.hasOwn(labels, page) ? page : "overview", id };
}

function go(hash) {
  if (location.hash === hash) return render();
  location.hash = hash;
}

async function refreshProjects(preferred = active) {
  projects = await api("/api/projects");
  active = projects.some(project => project.id === preferred) ? preferred : projects[0]?.id;
  if (active) localStorage.setItem("proofbefore-project", active);
  picker.innerHTML = projects.length ? projects.map(project =>
    `<option value="${project.id}">${esc(project.name)}${project.demo ? " · Fictional" : ""}</option>`
  ).join("") : '<option>No projects</option>';
  picker.disabled = !projects.length;
  if (active) picker.value = active;
}

function context() {
  return workspace.project.name + (workspace.project.demo ? " · Fictional sample" : "");
}

function coverage(board) {
  return `<div class="card"><h2>Evidence coverage</h2>
    <div class="stat">${board.coverage}%</div>
    <progress value="${board.coverage}" max="100" aria-label="Evidence coverage"></progress>
    <p class="muted">${board.covered} of ${board.total} assumptions have relevant evidence.</p>
    <div class="legend">${statuses.map(status => tag(status, board.statuses[status] || 0)).join("")}</div></div>`;
}

function overview() {
  const metrics = workspace ? `<section class="section columns">${coverage(workspace.board)}
    <div class="card"><div class="kicker">Active project</div><h2>${esc(context())}</h2>
    <p>${esc(workspace.project.idea)}</p><p class="muted">${workspace.interviews.length} saved interviews</p>
    <div class="actions">${link("Evidence board", "#evidence")}${link("Voice coach", "#coach")}</div></div></section>` : "";
  return `<section class="hero"><div><div class="kicker">Customer discovery workspace</div>
    <h1>Turn conversations into evidence, not assumptions.</h1>
    <p>Capture interviews, check your assumptions, and find out what to ask next.</p>
    ${link(workspace ? "Open interview studio" : "Create a project", workspace ? "#studio" : "#new")}
    </div><div class="wave" aria-hidden="true">${"<i></i>".repeat(23)}</div></section>${metrics}
    ${workspace?.project.demo ? demoCard() : ""}`;
}

function demoCard() {
  const loaded = workspace.interviews.some(item => item.title === "Second interview · Behaviour and pushback");
  return `<section class="card section between"><div><div class="kicker">Fictional demo</div>
    <h2>Compare two CampusLoop interviews</h2><p class="muted">${loaded
      ? "Both sample interviews are saved. Review what changed on the evidence board."
      : "Review the first interview, then add the second to see how concrete examples change coverage."}</p></div>
    <div class="actions">${loaded ? link("Review evidence", "#evidence") : button("Add second sample", 'id="next-demo"', "primary")}</div></section>`;
}

function projectList() {
  return head("Workspace", "Projects", "Start with the customer and the problem you want to investigate.") +
    `<div class="grid">${projects.map(project => `<article class="card"><div class="kicker">${project.demo ? "Fictional sample" : "Discovery project"}</div>
      <h2>${esc(project.name)}</h2><p>${esc(project.idea)}</p>
      ${button("Open project", `data-project="${project.id}"`)}</article>`).join("")}
      <article class="card"><h2>Start from scratch</h2><p>Describe your idea and get an editable list of assumptions.</p>
        <div class="actions">${link("New project", "#new", "primary")}
        ${projects.some(project => project.demo) ? "" : button("Restore fictional demo", 'id="restore-demo"')}</div></article>
      </div>${workspace ? projectEditor() : ""}`;
}

function assumptionForm(assumption = {}) {
  const id = assumption.id || "new";
  return `<form class="card stack assumption-form" data-assumption="${id}">
    <div class="field"><label for="category-${id}">Category</label><select id="category-${id}" name="category">
      ${Object.entries(workspace.categories).map(([key, [title]]) =>
        `<option value="${key}" ${key === assumption.category ? "selected" : ""}>${esc(title)}</option>`).join("")}
    </select></div><div class="field"><label for="statement-${id}">Assumption</label>
    <textarea id="statement-${id}" name="statement" rows="2" required maxlength="2200">${esc(assumption.statement)}</textarea></div>
    <div class="actions"><button class="button primary" type="submit">${assumption.id ? "Save assumption" : "Add assumption"}</button>
    ${assumption.id ? button("Remove", `data-remove-assumption="${id}"`, "danger") : ""}</div></form>`;
}

function projectEditor() {
  return `<section class="section"><div class="between"><div><div class="kicker">Active project</div><h2>${esc(context())}</h2></div>
    ${button("Delete project", 'id="delete-project"', "danger")}</div>
    <article class="card"><p><strong>Target customer</strong> · ${esc(workspace.project.customer)}</p>
      <p><strong>Problem</strong> · ${esc(workspace.project.problem)}</p>
      <p><strong>Proposed solution</strong> · ${esc(workspace.project.solution)}</p></article>
    <div class="section"><h2>Assumptions to validate</h2><div class="grid">
      ${workspace.assumptions.map(assumptionForm).join("")}${assumptionForm()}</div></div></section>`;
}

const projectFields = [
  ["name", "Startup name"], ["idea", "Product idea"], ["customer", "Target customer"],
  ["problem", "Problem being addressed"], ["solution", "Proposed solution"],
];

function speechDisclosure(id) {
  return `<p class="muted" id="${id}">Browser speech recognition may require internet access and may send audio to your browser provider’s speech service. ProofBefore stores transcripts only. ${Recognition ? "" : "Speech recognition is unavailable here. You can type instead."}</p>`;
}

function consent(id, text) {
  return `<label class="checkbox"><input type="checkbox" id="${id}"> ${text}</label>`;
}

function newProject() {
  return head("Voice onboarding", "Create a project", "Speak or type each field. You can refine the suggested assumptions after saving.") +
    `<form id="new-project" class="card stack">
      ${speechDisclosure("onboarding-disclosure")}
      ${consent("onboarding-consent", "I agree to use my microphone for these project fields.")}
      <p id="dictation-status" role="status" class="muted"></p>
      ${projectFields.map(([key, label]) => `<div class="field"><label for="project-${key}">${label}</label>
        <div class="actions">
          <input id="project-${key}" name="${key}" required maxlength="${key === "name" ? 120 : 1500}" value="${esc(onboarding[key])}">
          ${button("Dictate " + label.toLowerCase(), `data-dictate="project-${key}" data-consent="onboarding-consent" ${Recognition ? "" : "disabled"}`)}
        </div></div>`).join("")}
      <div class="actions"><button type="submit" class="button primary">Create project</button>${link("Cancel", "#projects")}</div>
    </form>`;
}

function studio() {
  const draft = draftInterviews.get(active) || { title: "", transcript: "", elapsed: 0, speaker: "Founder" };
  draftInterviews.set(active, draft);
  return head(context(), "Interview Studio", "Prepare open-ended questions, capture a conversation, and review the transcript before analysing.") +
    `<div class="columns"><form class="card stack" id="capture">
      <h2>Capture an interview</h2>
      <div class="field"><label for="interview-title">Interview title</label>
        <input id="interview-title" name="title" maxlength="120" value="${esc(draft.title)}" required></div>
      ${speechDisclosure("capture-disclosure")}
      ${consent("capture-consent", "All participants agree to microphone capture and understand how transcription is processed.")}
      <div class="actions">${button("Start capture", 'id="start-capture"')}${button("Stop capture", 'id="stop-capture" disabled')}
        <output class="meter" id="timer">${formatTime(draft.elapsed)}</output></div>
      <p id="capture-status" role="status" class="muted">Capture idle.</p>
      <div class="actions" role="group" aria-label="Current speaker">
        ${["Founder", "Customer"].map(speaker => button(speaker,
          `data-speaker="${speaker}" aria-pressed="${draft.speaker === speaker}"`)).join("")}
      </div>
      <div class="field"><label for="transcript">Editable transcript</label>
        <textarea id="transcript" name="transcript" rows="10" maxlength="30000" required
          aria-describedby="transcript-help" placeholder="Founder: Tell me about the last time…&#10;Customer: Last week I…">${esc(draft.transcript)}</textarea>
        <small id="transcript-help">Switch speakers between turns. For manual entry, start turns with Founder: or Customer:.</small>
      </div>
      <div class="actions"><button type="submit" class="button primary" id="save-interview">Save and analyse</button></div>
    </form><div class="stack">
      <section class="card"><h2>Interview guide</h2><ul class="list">
        ${workspace.assumptions.map(assumption => `<li><strong>${esc(workspace.categories[assumption.category][1])}</strong>
          <p class="muted">${esc(assumption.statement)}</p></li>`).join("") ||
          '<li>Add assumptions in Projects to generate a guide.</li>'}
      </ul></section>
      <section class="card"><h2>Saved interviews</h2>${interviewList()}</section>
    </div></div>${workspace.project.demo ? demoCard() : ""}`;
}

function interviewList() {
  return workspace.interviews.length ? `<ul class="list">${workspace.interviews.map(item =>
    `<li><a href="#interview/${item.id}">${esc(item.title)}</a></li>`).join("")}</ul>` : '<p class="muted">No interviews saved yet.</p>';
}

function evidence() {
  return head(context(), "Evidence Board", "Review the evidence for each assumption across saved interviews. Coverage measures evidence gathered, including counterevidence.") +
    `<div class="columns">${coverage(workspace.board)}
      <section class="card"><h2>Interview sources</h2>${interviewList()}</section></div>
    <section class="section"><h2>Assumption evidence</h2><div class="grid">
      ${workspace.board.cards.map(card => `<article class="card">
        <div class="between"><div class="kicker">${esc(workspace.categories[card.category][0])}</div>${tag(card.status)}</div>
        <h3>${esc(card.statement)}</h3><p class="muted">${card.interview_count} ${card.interview_count === 1 ? "interview" : "interviews"} with relevant evidence</p>
        ${card.excerpts.length ? `<details><summary>View excerpts (${card.excerpts.length})</summary>
          ${card.excerpts.map(item => `<blockquote>${esc(item.excerpt)}</blockquote><p>
            <strong>${item.direction === "support" ? "Support" : "Counterevidence"}</strong> ·
            <a href="#interview/${item.interview_id}">${esc(item.title)}</a></p>`).join("")}</details>` : ""}
        <p class="section"><strong>Ask next</strong> · ${esc(card.next_action)}</p></article>`).join("") ||
        '<p>No assumptions yet. Add one in Projects.</p>'}</div></section>
    ${workspace.project.demo ? demoCard() : ""}`;
}

function interviewPage(result) {
  return head(context(), result.interview.title, "Review exact excerpts and suggested follow-up questions from the rules-based analysis.") +
    `<div class="columns"><section class="stack">
      <div class="between"><h2>Findings</h2><span class="tag">${result.findings.length}</span></div>
      ${result.findings.map(item => `<article class="card"><div class="kicker">${esc(item.kind)}</div>
        <h3>${esc(item.category)}</h3>${item.excerpt ? `<blockquote>${esc(item.excerpt)}</blockquote>` : '<p class="muted">No relevant excerpt found.</p>'}
        <p>${esc(item.explanation)}</p>
        <p><strong>Assumption</strong> · ${esc(item.assumption || "No matching assumption")}</p>
        <p><strong>Ask next</strong> · ${esc(item.followup)}</p></article>`).join("") || "<p>No findings matched the rules.</p>"}
    </section><aside class="card"><h2>Original transcript</h2><p class="transcript">${esc(result.interview.transcript)}</p>
      <div class="actions">${link("Evidence board", "#evidence")}${button("Delete interview", `data-delete-interview="${result.interview.id}"`, "danger")}</div>
    </aside></div>`;
}

const coachPrompts = [
  "What did I miss in this interview?", "Did I validate my startup idea?", "What should I ask next?",
  "Which assumptions remain untested?", "Did I ask any leading questions?",
  "What evidence do I have that customers will pay?", "What changed between my first and second interviews?",
];

function voiceCoach() {
  const log = coachLogs.get(active) || [];
  const selected = log.at(-1)?.interview;
  lastSpoken = log.at(-1)?.answer || "";
  return head(context(), "Voice Coach", "Ask about interview technique, payment evidence, and gaps in your assumptions. Answers use the saved evidence and matching rules.") +
    `<div class="columns"><section class="card stack">
      <div id="chat-log" class="chat-log" role="log" aria-label="Coaching conversation">${log.length ? log.map(chatMarkup).join("") : '<p class="muted">Ask a question to review your discovery evidence.</p>'}</div>
      <form id="coach-form" class="stack">
        <div class="field"><label for="coach-interview">Interview for review</label>
        <select id="coach-interview" name="interview">${workspace.interviews.map((item, index) =>
          `<option value="${item.id}" ${item.id === selected || !selected && index === workspace.interviews.length - 1 ? "selected" : ""}>${esc(item.title)}</option>`).join("") ||
          '<option value="">No interviews saved</option>'}</select></div>
        <div class="field"><label for="coach-question">Your question</label>
          <textarea id="coach-question" name="question" rows="2" required maxlength="1000"></textarea></div>
        ${speechDisclosure("coach-disclosure")}
        ${consent("coach-consent", "I agree to use my microphone to ask the coach a question.")}
        <p id="dictation-status" role="status" class="muted"></p>
        <label class="checkbox"><input type="checkbox" name="speak" ${window.speechSynthesis ? "" : "disabled"}> Read answers aloud</label>
        <div class="actions"><button class="button primary" type="submit">Ask coach</button>
          ${button("Dictate question", `data-dictate="coach-question" data-consent="coach-consent" ${Recognition ? "" : "disabled"}`)}
          ${button("Replay answer", `id="replay" ${lastSpoken && window.speechSynthesis ? "" : "disabled"}`)}
          ${button("Stop speaking", `id="stop-speaking" ${window.speechSynthesis ? "" : "disabled"}`)}</div>
      </form></section><aside class="card stack"><h2>Questions to try</h2>
        ${coachPrompts.map((question, index) => button(question, `data-question="${index}"`)).join("")}
      </aside></div>`;
}

function chatMarkup(item) {
  return `<div class="chat-message founder"><strong>You</strong><div>${esc(item.question)}</div></div>
    <div class="chat-message"><strong>ProofBefore</strong><div>${esc(item.answer)}</div></div>`;
}

async function render() {
  const version = ++routeVersion;
  captureCleanup?.();
  captureCleanup = null;
  stopRecognition();
  window.speechSynthesis?.cancel();
  const { page, id } = route();
  $("#breadcrumb").textContent = labels[page];
  document.querySelectorAll("nav a").forEach(anchor => {
    if (anchor.dataset.view === page) anchor.setAttribute("aria-current", "page");
    else anchor.removeAttribute("aria-current");
  });
  view.setAttribute("aria-busy", "true");
  try {
    const pid = active;
    const data = pid ? await api(`/api/projects/${pid}`) : null;
    const result = data && page === "interview" && /^\d+$/.test(id) ?
      await api(`/api/projects/${pid}/interviews/${id}`) : null;
    if (version !== routeVersion) return;
    workspace = data;
    const pages = { overview, projects: projectList, new: newProject, studio, evidence, coach: voiceCoach };
    if (!data && !["overview", "projects", "new"].includes(page)) {
      view.innerHTML = head("Workspace", labels[page], "Create a project to use this workspace.") + link("New project", "#new", "primary");
    } else if (page === "interview") {
      view.innerHTML = result ? interviewPage(result) : head("Workspace", "Saved interview", "Choose an interview from the studio.");
    } else {
      view.innerHTML = pages[page]();
    }
    if (page === "studio" && data) bindCapture(pid);
  } catch (error) {
    if (version !== routeVersion) return;
    view.replaceChildren();
    announce(error.message, true);
  } finally {
    if (version === routeVersion) view.setAttribute("aria-busy", "false");
  }
}

function formatTime(seconds) {
  return [Math.floor(seconds / 60), seconds % 60].map(part => String(part).padStart(2, "0")).join(":");
}

function stopRecognition() {
  if (recognition) {
    const current = recognition;
    recognition = null;
    current.abort();
  }
}

function dictate(control) {
  const status = $("#dictation-status");
  const input = document.getElementById(control.dataset.dictate);
  if (!Recognition || !document.getElementById(control.dataset.consent).checked) {
    status.textContent = "Enable microphone consent before dictating.";
    return;
  }
  if (recognition) {
    stopRecognition();
    status.textContent = "Dictation stopped.";
    return;
  }
  window.speechSynthesis?.cancel();
  const speech = new Recognition();
  recognition = speech;
  speech.lang = "en";
  const label = control.textContent;
  function reset() {
    control.textContent = label;
    if (recognition === speech) recognition = null;
  }
  speech.onstart = () => { if (recognition === speech) status.textContent = "Listening…"; };
  speech.onresult = event => {
    if (recognition !== speech) return;
    input.value = [input.value, event.results[0][0].transcript.trim()].filter(Boolean).join(" ").slice(0, input.maxLength);
    input.dispatchEvent(new Event("input", { bubbles: true }));
    status.textContent = "Dictation added. Review the text before submitting.";
  };
  speech.onerror = event => {
    if (recognition === speech) status.textContent = `Microphone unavailable (${event.error}). You can type instead.`;
  };
  speech.onend = () => {
    if (status.textContent === "Listening…") status.textContent = "Dictation ended.";
    reset();
  };
  try {
    control.textContent = "Stop dictation";
    speech.start();
  } catch {
    status.textContent = "Microphone could not start. You can type instead.";
    reset();
  }
}

function bindCapture(pid) {
  const draft = draftInterviews.get(pid);
  const title = $("#interview-title");
  const transcript = $("#transcript");
  const start = $("#start-capture");
  const stop = $("#stop-capture");
  const status = $("#capture-status");
  const timer = $("#timer");
  const save = $("#save-interview");
  let interval = null;
  let started = 0;
  let elapsedBefore = draft.elapsed;
  let speech = null;
  let stopping = false;
  let recognitionSpeaker = draft.speaker;

  function persist() {
    draft.title = title.value;
    draft.transcript = transcript.value;
    if (started) draft.elapsed = Math.min(86400, elapsedBefore + Math.floor((Date.now() - started) / 1000));
    timer.value = formatTime(draft.elapsed);
  }

  function finished(message) {
    persist();
    window.clearInterval(interval);
    started = 0;
    elapsedBefore = draft.elapsed;
    stopping = false;
    start.disabled = false;
    stop.disabled = true;
    save.disabled = false;
    status.textContent = message;
  }

  function listen() {
    recognitionSpeaker = draft.speaker;
    const current = new Recognition();
    speech = current;
    recognition = current;
    current.continuous = true;
    current.interimResults = true;
    current.lang = "en";
    current.onstart = () => {
      if (recognition === current && !stopping) status.textContent = `Listening · ${recognitionSpeaker}`;
    };
    current.onresult = event => {
      if (recognition !== current) return;
      const temporary = [];
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const text = event.results[i][0].transcript.trim();
        if (text && event.results[i].isFinal) {
          const prefix = transcript.value && !transcript.value.endsWith("\n") ? "\n" : "";
          transcript.value = (transcript.value + prefix + `${recognitionSpeaker}: ${text}`).slice(0, transcript.maxLength);
        } else if (text) temporary.push(text);
      }
      persist();
      if (!stopping) status.textContent = temporary.length
        ? `Listening · ${recognitionSpeaker} · ${temporary.join(" ")}`
        : `Listening · ${recognitionSpeaker}`;
    };
    current.onerror = event => {
      if (recognition !== current) return;
      recognition = null;
      speech = null;
      if (event.error === "no-speech" && !stopping && started) {
        listen();
        return;
      }
      finished(`Microphone paused (${event.error}). Review or type the transcript.`);
    };
    current.onend = () => {
      if (recognition !== current) return;
      recognition = null;
      speech = null;
      if (stopping) finished("Capture stopped. Review and correct the transcript before saving.");
      else if (started) listen();
    };
    try {
      current.start();
    } catch {
      recognition = null;
      speech = null;
      finished("Speech recognition could not start. You can type the transcript.");
    }
  }

  start.addEventListener("click", () => {
    if (!$("#capture-consent").checked) {
      status.textContent = "Confirm participant consent before starting capture.";
      return;
    }
    started = Date.now();
    start.disabled = true;
    stop.disabled = false;
    save.disabled = true;
    interval = window.setInterval(persist, 250);
    status.textContent = Recognition ? "Requesting microphone access…" : "Timer running · manual transcription mode.";
    if (Recognition) listen();
  });
  stop.addEventListener("click", () => {
    if (!speech) {
      finished("Capture stopped. Review and correct the transcript before saving.");
      return;
    }
    stopping = true;
    stop.disabled = true;
    status.textContent = "Finishing transcription…";
    speech.stop();
  });
  $("#capture-consent").addEventListener("change", event => {
    if (!event.target.checked && started) {
      stopRecognition();
      speech = null;
      finished("Consent withdrawn. Capture stopped.");
    }
  });
  view.querySelectorAll("[data-speaker]").forEach(control => control.addEventListener("click", () => {
    if (draft.speaker === control.dataset.speaker) return;
    draft.speaker = control.dataset.speaker;
    view.querySelectorAll("[data-speaker]").forEach(item => item.setAttribute("aria-pressed", String(item === control)));
    if (speech && !stopping) {
      status.textContent = `Switching to ${draft.speaker}…`;
      speech.stop();
    }
  }));
  title.addEventListener("input", persist);
  transcript.addEventListener("input", persist);
  captureCleanup = () => {
    persist();
    window.clearInterval(interval);
  };
}

function speak(text) {
  if (!window.speechSynthesis || !text) return;
  stopRecognition();
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "en";
  window.speechSynthesis.speak(utterance);
}

view.addEventListener("input", event => {
  if (event.target.form?.id === "new-project" && event.target.name) {
    onboarding[event.target.name] = event.target.value;
  }
});

view.addEventListener("change", event => {
  if (["onboarding-consent", "coach-consent"].includes(event.target.id) && !event.target.checked && recognition) {
    stopRecognition();
    $("#dictation-status").textContent = "Consent withdrawn. Dictation stopped.";
  }
});

view.addEventListener("click", event => {
  const control = event.target.closest("button");
  if (!control) return;
  const pid = active;
  if (control.dataset.dictate) dictate(control);
  if (control.id === "replay") speak(lastSpoken);
  if (control.id === "stop-speaking") window.speechSynthesis?.cancel();
  if (control.dataset.question !== undefined) {
    $("#coach-question").value = coachPrompts[control.dataset.question];
    $("#coach-question").focus();
  }
  if (control.dataset.project) performing(control, async () => {
    await refreshProjects(Number(control.dataset.project));
    await render();
  });
  if (control.id === "next-demo") performing(control, async () => {
    await api(`/api/projects/${pid}/demo`, "POST");
    await go("#evidence");
    announce("Second fictional interview added and analysed.");
  });
  if (control.id === "restore-demo") performing(control, async () => {
    const demo = await api("/api/demo", "POST");
    await refreshProjects(demo.id);
    await go("#overview");
  });
  if (control.dataset.removeAssumption) performing(control, async () => {
    if (!window.confirm("Remove this assumption from the evidence board?")) return;
    await api(`/api/projects/${pid}/assumptions/${control.dataset.removeAssumption}`, "DELETE");
    await render();
    announce("Assumption removed.");
  });
  if (control.id === "delete-project") performing(control, async () => {
    if (!window.confirm("Delete this project, its assumptions, and all of its interviews?")) return;
    await api(`/api/projects/${pid}`, "DELETE");
    await refreshProjects();
    await render();
    draftInterviews.delete(pid);
    coachLogs.delete(pid);
    announce("Project deleted.");
  });
  if (control.dataset.deleteInterview) performing(control, async () => {
    if (!window.confirm("Delete this saved interview and its evidence?")) return;
    await api(`/api/projects/${pid}/interviews/${control.dataset.deleteInterview}`, "DELETE");
    coachLogs.delete(pid);
    await go("#studio");
    announce("Interview deleted.");
  });
});

view.addEventListener("submit", event => {
  event.preventDefault();
  const form = event.target;
  const pid = active;
  const data = Object.fromEntries(new FormData(form));
  const control = event.submitter || $('button[type="submit"]', form);
  if (form.id === "new-project") performing(control, async () => {
    stopRecognition();
    const project = await api("/api/projects", "POST", data);
    for (const [key] of projectFields) delete onboarding[key];
    await refreshProjects(project.id);
    await go("#projects");
    announce("Project created with editable assumptions.");
  });
  if (form.classList.contains("assumption-form")) performing(control, async () => {
    const id = form.dataset.assumption;
    const path = `/api/projects/${pid}/assumptions`;
    await api(id === "new" ? path : `${path}/${id}`, id === "new" ? "POST" : "PATCH", data);
    await render();
    announce("Assumption saved.");
  });
  if (form.id === "capture" && !$("#save-interview").disabled) performing(control, async () => {
    data.duration = draftInterviews.get(pid).elapsed;
    const result = await api(`/api/projects/${pid}/interviews`, "POST", data);
    captureCleanup = null;
    draftInterviews.delete(pid);
    await go(`#interview/${result.id}`);
    announce("Interview saved and analysed.");
  });
  if (form.id === "coach-form") performing(control, async () => {
    stopRecognition();
    const version = routeVersion;
    const interview = Number(data.interview) || null;
    const result = await api(`/api/projects/${pid}/coach`, "POST", { question: data.question, interview_id: interview });
    const log = coachLogs.get(pid) || [];
    log.push({ question: data.question, answer: result.answer, interview });
    coachLogs.set(pid, log);
    if (version !== routeVersion) return;
    $("#chat-log").innerHTML = log.map(chatMarkup).join("");
    $("#coach-question").value = "";
    lastSpoken = result.answer;
    $("#replay").disabled = !window.speechSynthesis;
    if (data.speak) speak(lastSpoken);
  });
});

picker.addEventListener("change", async () => {
  active = Number(picker.value);
  localStorage.setItem("proofbefore-project", active);
  announce("");
  if (route().page === "interview") await go("#studio");
  else await render();
});

window.addEventListener("hashchange", render);
refreshProjects(Number(localStorage.getItem("proofbefore-project")))
  .then(render)
  .catch(error => {
    view.setAttribute("aria-busy", "false");
    announce(error.message, true);
  });
