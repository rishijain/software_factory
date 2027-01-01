// Everything from the orchestrator may be agent-written: it goes on the page with textContent only.
const COLUMNS = [
  ["waiting", "Not started"], ["queued", "Queued"], ["spec", "Spec"], ["build", "Build"], ["review", "Review"],
  ["approval", "Approval"], ["needs-human", "Needs human"], ["ready", "Ready"], ["merged", "Merged"],
  ["closed", "Closed"], ["rejected", "Rejected"],
];
const OPTIONAL = ["merged", "closed", "rejected"];
const $ = (id) => document.getElementById(id);
let state = null, last = "", openId = null, openFile = null, openLog = null, openProject = null;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function chips(verdicts, round) {
  const row = el("span", "round");
  row.append(el("span", "muted", `R${round}`));
  for (const kind of ["security", "ux", "ui", "code"]) {
    const verdict = verdicts[kind] || "pending";
    const chip = el("span", "chip" + (verdict === "PASS" ? " pass" : verdict === "CHANGES" ? " changes" : ""), kind);
    chip.title = `${kind}: ${verdict}`;
    chip.append(el("span", "sr", ` ${verdict}`));
    if (verdict !== "pending") chip.append(el("span", "", verdict === "PASS" ? " ✓" : " ✕"));
    row.append(chip);
  }
  return row;
}

function card(job) {
  const button = el("button", `card ${job.stage}`);
  button.type = "button";
  button.append(el("span", "muted", `${job.project || ""} · ${job.id.split("-")[0]}`), el("strong", "", job.title));
  job.rounds.forEach((verdicts, i) => button.append(chips(verdicts, i + 1)));
  if (job.round) button.append(el("span", "muted", `Round ${job.round} of ${job.round_limit}`));
  if (job.note) button.append(el("span", "note", job.note));
  // A ready job's note says these already.
  if (job.conflict && job.stage !== "ready") button.append(el("span", "note warn", "Merge conflict with the base branch"));
  if (job.base_red.length && job.stage !== "ready") {
    button.append(el("span", "note warn", `Red on the base: ${job.base_red.join(", ")}`));
  }
  button.addEventListener("click", () => open(job.id));
  return button;
}

function templateCard(template) {
  const building = template.status === "building";
  const card = el("div", `card template ${template.status}`);
  const log = el("button", "", "Build log");
  log.type = "button";
  log.addEventListener("click", () => showLog(template.project));
  card.append(el("strong", "", building ? `${template.project}: building its template` : `${template.project}: held`));
  if (!building) card.append(el("span", "note", `Its work starts once this is fixed. ${template.note}`));
  card.append(log);
  return card;
}

function redCard(base) {
  const card = el("div", "card template red");
  card.append(el("strong", "", `${base.project}: its base branch is red`),
              el("span", "note", `Failing there: ${base.checks.join(", ")}. Its jobs still start, and don't fix these.`));
  return card;
}

function projectCard(project) {
  const card = el("div", `card template ${project.status}`);
  const titles = {approval: "needs your approval", verifying: "setting up", unverified: "check its setup"};
  const review = el("button", "", project.status === "approval" ? "Review" : "Details");
  review.type = "button";
  review.addEventListener("click", () => showProject(project.project));
  card.append(el("strong", "", `${project.project}: ${titles[project.status]}`), el("span", "note", project.note), review);
  return card;
}

async function showProject(project) {
  openId = openFile = openLog = null;
  openProject = project;
  clearDecision();
  $("d-title").textContent = `${project}: project approval`;
  for (const id of ["d-meta", "d-note"]) $(id).textContent = "";
  $("d-pr").hidden = true;
  $("d-next").hidden = true;
  $("d-files").replaceChildren();
  $("d-doc").textContent = "Reading…";
  if (!$("details").open) $("details").showModal();
  const response = await fetch(`/api/projects/${project}`).catch(() => null);
  if (openProject !== project) return;
  if (!response || !response.ok) {
    $("d-doc").textContent = "Could not read the project.";
    return;
  }
  const found = await response.json();
  const part = (title, text) => text ? `== ${title} ==\n${text.trimEnd()}\n\n` : "";
  $("d-note").textContent = found.problem || (found.lapsed
    ? "Approving stores the declaration and the CI exposure exactly as shown here."
    : "Approved.");
  $("d-doc").textContent =
    part("What CI exposes to factory/ branches", found.exposure.join("\n")) +
    part(`factory/projects/${project}.toml`, found.toml || "") +
    part("Approved until now", found.approved_toml && found.approved_toml !== found.toml ? found.approved_toml : "") +
    part("Verification of the commands", found.verified
      ? `${found.verified.ok ? "Done" : "Failed"}. ${found.verified.report}` : "") +
    part("Tests not run, as they need a real key", found.not_run.join("\n")) +
    part(`factory/projects/${project}.md (for the agents; not part of the approval)`, found.project_md);
  if (found.lapsed && !found.problem) {
    const button = el("button", "approve", "Approve project");
    button.type = "button";
    button.addEventListener("click", () => approveProject(project, found.digest));
    $("d-actions").replaceChildren(button);
  }
}

async function approveProject(project, digest) {
  const response = await fetch(`/api/projects/${project}/approve`, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({digest}),
  }).catch(() => null);
  if (openProject !== project) return;
  if (response && response.ok) {
    await showProject(project);
  } else {
    $("d-error").textContent = response ? await response.text() : "The orchestrator isn't answering.";
  }
}

async function showLog(project) {
  const fresh = openLog !== project;
  openId = openFile = openProject = null;
  openLog = project;
  if (fresh) clearDecision();
  $("d-title").textContent = `${project}: template build log`;
  for (const id of ["d-meta", "d-note"]) $(id).textContent = "";
  $("d-pr").hidden = true;
  $("d-next").hidden = true;
  $("d-files").replaceChildren();
  if (fresh) $("d-doc").textContent = "";
  if (!$("details").open) $("details").showModal();
  const response = await fetch(`/api/templates/${project}/log`).catch(() => null);
  const text = response && response.ok ? await response.text() : "Could not read the log.";
  if (openLog === project) $("d-doc").textContent = text;
}

function render() {
  const columns = [];
  for (const [key, label] of COLUMNS) {
    const items = key === "waiting"
      ? state.waiting.map((w) => {
          const ghost = el("div", "card ghost");
          ghost.append(el("strong", "", w.line.replace(/^- \[ \] /, "")), el("span", "note", w.why));
          return ghost;
        })
      : state.jobs.filter((j) => j.stage === key).map(card);
    if (!items.length && OPTIONAL.includes(key)) continue;
    const column = el("section", `column ${key}${items.length ? "" : " empty"}`);
    column.append(el("h2", "", `${label} (${items.length})`), ...items);
    columns.push(column);
  }
  $("board").replaceChildren(...columns);
  $("problem").hidden = !state.problem;
  $("problem").textContent = state.problem || "";
  $("pause").hidden = false;
  $("pause").textContent = state.paused ? "Resume new work" : "Pause new work";
  $("paused").hidden = !state.paused;
  $("paused").textContent = state.paused ? "Paused: no new queue lines start. Jobs already taken carry on." : "";
  $("limit").hidden = !state.limit && !state.limit_near;
  const until = (seconds) => new Date(seconds * 1000).toLocaleString([], {
    weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
  $("limit").textContent = state.limit
    ? `Waiting until ${until(state.limit.until)}: ${state.limit.why}. It carries on by itself; publishing and CI don't wait.`
    : state.limit_near
      ? `A usage limit is near: no new jobs start until ${until(state.limit_near)}. Jobs already taken carry on.` : "";
  $("templates").replaceChildren(...state.projects.map(projectCard), ...state.red_bases.map(redCard),
                                 ...state.templates.map(templateCard));
  $("templates").hidden = !state.projects.length && !state.templates.length && !state.red_bases.length;
  if (openId) show();
}

function open(id) {
  openLog = openProject = null;
  openId = id;
  openFile = null;
  clearDecision();
  history.replaceState(null, "", "#" + id);
  show();
  if (!$("details").open) $("details").showModal();
}

const ACTIONS = {approve: "Approve", "request-changes": "Request changes", retry: "Retry", stop: "Stop",
  "mark-merged": "Mark merged", reject: "Reject"};

function actions(job) {
  const takesNote = job.actions.includes("retry") || job.actions.includes("request-changes");
  $("d-note-label").hidden = !takesNote;
  $("d-note-label").firstChild.textContent =
    job.actions.includes("retry") ? "Note for the agent (optional)" : "What should change";
  $("d-actions").replaceChildren(...job.actions.map((action) => {
    const button = el("button", action, ACTIONS[action]);
    button.type = "button";
    button.addEventListener("click", () => decide(job, action));
    return button;
  }));
}

async function decide(job, action) {
  if (action === "reject" && !confirm(`Reject "${job.title}"? This can't be undone.`)) return;
  if (action === "mark-merged" && !confirm(`Mark "${job.title}" as merged? This can't be undone.`)) return;
  const note = ["retry", "request-changes"].includes(action) ? $("d-input").value : "";
  const response = await fetch(`/api/jobs/${job.id}/${action}`, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({note}),
  }).catch(() => null);
  if (openId !== job.id) return;
  if (response && response.ok) {
    $("d-input").value = "";
    $("d-error").textContent = action === "stop" || action === "reject" ? "Asked. It can take a moment." : "";
  } else {
    $("d-error").textContent = response ? await response.text() : "The orchestrator isn't answering.";
  }
}

function clearDecision() {
  $("d-input").value = $("d-error").textContent = "";
  $("d-note-label").hidden = true;
  $("d-actions").replaceChildren();
  $("d-shots").replaceChildren();
}

// What the builder captured. Rebuilt only when the job changes, or the pictures would flicker.
function shots(job) {
  const key = `${job.id} ${job.updated} ${job.screenshots.join(" ")}`;
  if ($("d-shots").dataset.key === key && $("d-shots").childElementCount) return;
  $("d-shots").dataset.key = key;
  $("d-shots").replaceChildren(...job.screenshots.map((name) => {
    const figure = el("figure"), image = el("img");
    image.src = `/api/jobs/${job.id}/screenshots/${name}`;
    image.alt = `Screenshot: ${name.replace(/\.png$/, "").replaceAll("-", " ")}`;
    figure.append(el("figcaption", "muted", name.replace(/\.png$/, "")), image);
    return figure;
  }));
}

function show() {
  const job = state.jobs.find((j) => j.id === openId);
  if (!job) return;
  $("d-title").textContent = job.title;
  $("d-meta").textContent = [job.id, job.project, job.track && `track ${job.track}`, job.stage, job.branch].filter(Boolean).join(" · ");
  $("d-note").textContent = job.note;
  $("d-next").textContent = job.next_steps || "";
  $("d-next").hidden = !job.next_steps;
  const pr = String(job.pr_url || "");
  $("d-pr").hidden = !pr.startsWith("https://github.com/");  // never a script: address
  if (!$("d-pr").hidden) $("d-pr").firstChild.href = pr;
  actions(job);
  shots(job);
  if (!job.files.includes(openFile)) openFile = job.files.includes("decision.md") ? "decision.md" : job.files.at(-1) || null;
  $("d-files").replaceChildren(...job.files.map((name) => {
    const button = el("button", "", name.replace(/\.md$/, ""));
    button.type = "button";
    button.setAttribute("aria-pressed", name === openFile);
    button.addEventListener("click", () => { openFile = name; show(); });
    return button;
  }));
  load(job.id, openFile);
}

async function load(id, name) {
  let text = "No files yet.";
  if (name) {
    const response = await fetch(`/api/jobs/${id}/files/${name}`).catch(() => null);
    text = response && response.ok ? await response.text() : "Could not read this file.";
  }
  if (id === openId && name === openFile) $("d-doc").textContent = text;  // not if another was picked meanwhile
}

async function poll() {
  try {
    const response = await fetch("/api/state");
    if (!response.ok) throw new Error(response.status);
    const text = await response.text();
    $("status").textContent = "live";
    $("status").className = "live";
    if (text !== last) {
      state = JSON.parse(text);
      render();
      const linked = location.hash.slice(1);  // /#<job-id> opens that job
      if (!last && state.jobs.some((j) => j.id === linked)) open(linked);
      last = text;
    }
    if (openLog) showLog(openLog);  // a build's log grows without the state changing
  } catch (error) {
    $("status").textContent = "The orchestrator isn't answering. What you see may be out of date.";
    $("status").className = "off";
  }
  setTimeout(poll, 2000);
}

$("pause").addEventListener("click", async () => {
  const response = await fetch(`/api/${state.paused ? "resume" : "pause"}`, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: "{}",
  }).catch(() => null);
  if (!response || !response.ok) {
    $("problem").hidden = false;
    $("problem").textContent = response ? await response.text() : "The orchestrator isn't answering.";
  }
});
$("close").addEventListener("click", () => $("details").close());
$("details").addEventListener("close", () => {
  openId = openLog = openProject = null;
  history.replaceState(null, "", location.pathname);
});
poll();
