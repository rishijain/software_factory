// Everything from the orchestrator may be agent-written: it goes on the page with textContent only.
const COLUMNS = [
  ["waiting", "Not started"], ["queued", "Queued"], ["spec", "Spec"], ["build", "Build"], ["review", "Review"],
  ["approval", "Approval"], ["needs-human", "Needs human"], ["ready", "Ready"], ["merged", "Merged"],
  ["closed", "Closed"], ["rejected", "Rejected"],
];
const OPTIONAL = ["merged", "closed", "rejected"];
const $ = (id) => document.getElementById(id);
let state = null, last = "", openId = null, openFile = null;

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
  button.addEventListener("click", () => open(job.id));
  return button;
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
  if (openId) show();
}

function open(id) {
  openId = id;
  openFile = null;
  history.replaceState(null, "", "#" + id);
  show();
  if (!$("details").open) $("details").showModal();
}

function show() {
  const job = state.jobs.find((j) => j.id === openId);
  if (!job) return;
  $("d-title").textContent = job.title;
  $("d-meta").textContent = `${job.id} · ${job.project} · ${job.stage} · ${job.branch}`;
  $("d-note").textContent = job.note;
  $("d-next").textContent = job.next_steps || "";
  $("d-next").hidden = !job.next_steps;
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
  } catch (error) {
    $("status").textContent = "The orchestrator isn't answering. What you see may be out of date.";
    $("status").className = "off";
  }
  setTimeout(poll, 2000);
}

$("close").addEventListener("click", () => $("details").close());
$("details").addEventListener("close", () => {
  openId = null;
  history.replaceState(null, "", location.pathname);
});
poll();
