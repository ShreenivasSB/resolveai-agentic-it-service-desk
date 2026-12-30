import { request, post, setToken } from "./api.js";
import { el, button, panel, empty, json, value, pairs, badge, field, select, table, collapsible } from "./dom.js";

const $ = id => document.getElementById(id);
const view = $("view");
let identity = null;
let revision = 0;
let busy = false;
let includeHistory = false;
let filters = { search: "", status: "", priority: "", offset: 0 };
const reviewer = () => ["admin", "reviewer"].includes(identity?.role);

function notice(message = "", error = false) {
  const box = $("notice");
  box.hidden = !message;
  box.className = error ? "error" : "";
  box.textContent = message;
}
function heading(title, subtitle, ...actions) {
  return el("header", { class: "heading" }, el("div", {}, el("h1", {}, title), el("p", {}, subtitle)), el("div", { class: "actions" }, actions));
}
function disconnect() {
  revision++;
  identity = null;
  setToken("");
  $("identity").textContent = "Disconnected";
  $("navigation").hidden = $("signout").hidden = view.hidden = true;
  $("login").hidden = false;
  view.replaceChildren();
  $("token").value = "";
  filters = { search: "", status: "", priority: "", offset: 0 };
  includeHistory = false;
  notice();
}
function failure(error) {
  if (error.status === 401) disconnect();
  notice(error.message, true);
}
function syncControls() {
  for (const control of document.querySelectorAll("button, input, select, textarea")) {
    if (busy && !control.disabled) {
      control.disabled = true;
      control.dataset.busy = "true";
    } else if (!busy && control.dataset.busy) {
      control.disabled = false;
      delete control.dataset.busy;
    }
  }
}
async function mutate(task, progress) {
  if (busy) return;
  busy = true;
  syncControls();
  notice(progress);
  try {
    await task();
  } catch (error) {
    failure(error);
  } finally {
    busy = false;
    syncControls();
  }
}
$("login-form").addEventListener("submit", event => {
  event.preventDefault();
  mutate(async () => {
    setToken($("token").value);
    identity = await request("/me");
    $("token").value = "";
    $("identity").textContent = identity.user_id + " · " + identity.role;
    $("navigation").hidden = $("signout").hidden = view.hidden = false;
    $("approvals-nav").hidden = !reviewer();
    $("login").hidden = true;
    await navigate("dashboard");
  }, "Connecting…");
});
$("signout").addEventListener("click", disconnect);
$("navigation").addEventListener("click", event => {
  const name = event.target.dataset.view;
  if (name && !busy) navigate(name);
});
async function navigate(name, id, message = "") {
  if (!identity) return;
  const sequence = ++revision;
  notice(message);
  for (const nav of $("navigation").querySelectorAll("button")) {
    if (nav.dataset.view === (name === "detail" ? "incidents" : name)) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
  }
  view.replaceChildren(empty("Loading…"));
  view.setAttribute("aria-busy", "true");
  try {
    const render = { dashboard, incidents, create, approvals, health, detail }[name];
    const contents = await render(id);
    if (sequence !== revision) return;
    view.replaceChildren(...contents);
    syncControls();
  } catch (error) {
    if (sequence !== revision) return;
    view.replaceChildren(empty("Unable to load this view."), button("Retry", () => navigate(name, id)));
    failure(error);
  } finally {
    if (sequence === revision) view.removeAttribute("aria-busy");
  }
}
const openIncident = item => button(item.incident_number, () => navigate("detail", item.id), "link");
const incidentTable = items => table(["Incident", "Title", "Employee", "Priority", "Status"], items.map(item =>
  [openIncident(item), item.title, item.employee_code, badge(item.priority), badge(item.status)]));
function distribution(title, entries) {
  const rows = Object.entries(entries).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...rows.map(row => row[1]));
  return panel(title, rows.length ? rows.map(([label, count]) => el("div", { class: "distribution" },
    el("span", {}, label), el("strong", {}, count), el("progress", { value: count, max, "aria-label": label + ": " + count }))) : empty("No incidents in this selection."));
}
async function dashboard() {
  const [stats, recent] = await Promise.all([
    request("/analytics", { query: { include_historical: includeHistory } }),
    request("/incidents", { query: { include_historical: includeHistory, limit: 5 } })
  ]);
  const toggle = el("input", { type: "checkbox", checked: includeHistory, onchange: event => {
    includeHistory = event.target.checked;
    navigate("dashboard");
  } });
  const metrics = [
    ["Total incidents", stats.total_incidents], ["Open / active", stats.open_incidents],
    ["Resolved / closed", stats.resolved_incidents], ["Escalated", stats.escalated_incidents],
    ["Pending approvals", stats.pending_approvals], ["Resolution rate", stats.resolution_rate_pct + "%"],
    ["Average resolution", stats.avg_resolution_time_minutes + " min"]
  ];
  return [
    heading("Service desk overview", "Track incident activity and resolution across your permitted scope.", button("New incident", () => navigate("create"), ""), button("Refresh", () => navigate("dashboard"))),
    el("p", { class: "muted" }, stats.synthetic_data_notice),
    el("label", { class: "actions panel" }, toggle, "Include seeded historical incidents"),
    el("div", { class: "metrics" }, metrics.map(([label, count]) => el("article", { class: "metric" }, el("span", {}, label), el("strong", {}, count)))),
    el("div", { class: "grid" }, distribution("By status", stats.by_status), distribution("By priority", stats.by_priority)),
    panel("Recent incidents", recent.items.length ? incidentTable(recent.items) : empty("No incidents yet. Submit an incident or include historical records."), button("View all incidents", () => navigate("incidents"))),
    distribution("By category", stats.by_category)
  ];
}
async function incidents() {
  const limit = 20;
  const data = await request("/incidents", { query: { ...filters, limit, include_historical: includeHistory } });
  const search = el("input", { name: "search", type: "search", placeholder: "Title, description or incident number", value: filters.search });
  const status = select("status", [["", "All statuses"], ...["Open", "Triaged", "Investigating", "Awaiting Clarification", "Awaiting Approval", "In Progress", "Resolved", "Escalated", "Closed"].map(x => [x, x])]);
  const priority = select("priority", [["", "All priorities"], ...["P1", "P2", "P3", "P4"].map(x => [x, x])]);
  status.value = filters.status;
  priority.value = filters.priority;
  const history = el("input", { type: "checkbox", checked: includeHistory });
  const form = el("form", { class: "filters", onsubmit: event => {
    event.preventDefault();
    filters = { search: search.value.trim(), status: status.value, priority: priority.value, offset: 0 };
    includeHistory = history.checked;
    navigate("incidents");
  } }, field("Search", search), field("Status", status), field("Priority", priority), el("button", { type: "submit" }, "Apply filters"), el("label", { class: "actions" }, history, "Include historical"));
  const previous = button("Previous", () => { filters.offset -= limit; navigate("incidents"); });
  const next = button("Next", () => { filters.offset += limit; navigate("incidents"); });
  previous.disabled = filters.offset === 0;
  next.disabled = filters.offset + limit >= data.total;
  return [heading("Incidents", "Search, filter and inspect persisted service desk tickets.", button("New incident", () => navigate("create"), "")),
    panel("Find incidents", form),
    panel("Results · " + data.total, data.items.length ? incidentTable(data.items) : empty("No matching incidents."),
      el("div", { class: "pagination" }, previous, el("span", {}, data.total ? (filters.offset + 1) + "–" + Math.min(filters.offset + limit, data.total) + " of " + data.total : "0 results"), next))];
}
async function create() {
  const employee = reviewer()
    ? select("employee", (await request("/environment")).employees.map(e => [e.employee_code, e.employee_code + " · " + e.full_name]))
    : el("input", { name: "employee", value: identity.user_id, readonly: true });
  const title = el("input", { name: "title", maxlength: 180, placeholder: "Optional short issue title" });
  const complaint = el("textarea", { name: "complaint", required: true, minlength: 3, maxlength: 2000, placeholder: "Describe the issue, affected service and what you observed." });
  const auto = el("input", { type: "checkbox", checked: true });
  const form = el("form", { onsubmit: event => {
    event.preventDefault();
    if (complaint.value.trim().length < 3) { notice("Enter at least three characters describing the issue.", true); return; }
    mutate(async () => {
      const result = await post("/incidents", { employee_code: employee.value, title: title.value.trim() || null, complaint: complaint.value.trim(), auto_investigate: auto.checked });
      await navigate("detail", result.incident_id, "Incident submitted.");
    }, "Submitting incident. Investigation can take a moment…");
  } }, field("Employee", employee), field("Title", title), field("Issue description", complaint),
    el("label", { class: "actions" }, auto, "Start investigation immediately"), el("button", { type: "submit" }, "Submit incident"));
  return [heading("New incident", "Record an IT issue and optionally run the ResolveAI workflow."), panel("Incident information", form)];
}
async function detail(id) {
  const [item, workflow, trace] = await Promise.all([request("/incidents/" + id), request("/incidents/" + id + "/workflow"), request("/incidents/" + id + "/trace")]);
  const actions = [button("Back to incidents", () => navigate("incidents")), button("Refresh", () => navigate("detail", id))];
  const controls = [];
  if (workflow.status === "not_started" && item.status === "Open") {
    controls.push(button("Start investigation", () => mutate(async () => {
      await post("/incidents/" + id + "/investigate");
      await navigate("detail", id, "Investigation finished or paused at a workflow gate.");
    }, "Running investigation…"), ""));
  }
  if (workflow.status === "awaiting_clarification") {
    const clarification = el("textarea", { required: true, minlength: 2, maxlength: 2000 });
    const question = [...item.notes].reverse().find(n => n.content.startsWith("Clarification requested:"));
    controls.push(el("form", { onsubmit: event => {
      event.preventDefault();
      if (clarification.value.trim().length < 2) { notice("Please provide additional details.", true); return; }
      mutate(async () => {
        await post("/incidents/" + id + "/clarify", { clarification: clarification.value.trim() });
        await navigate("detail", id, "Clarification submitted.");
      }, "Resuming investigation…");
    } }, field(question?.content || "Provide additional details", clarification), el("button", { type: "submit" }, "Send clarification")));
  }
  if (workflow.status === "awaiting_approval" && reviewer()) controls.push(button("Review approval request", () => navigate("approvals")));
  return [heading(item.incident_number, item.title, ...actions),
    panel("Incident overview", el("div", { class: "actions" }, badge(item.status), badge(item.priority)),
      pairs([["Employee", item.employee_code + " · " + item.employee_name], ["Category", item.category], ["Assigned to", item.assigned_to], ["Description", item.description], ["Created (UTC)", item.created_at], ["Resolved (UTC)", item.resolved_at]])),
    el("div", { class: "grid" },
      panel("Workflow progress", pairs([["Status", workflow.status], ["Current node", workflow.current_node], ["LLM mode", workflow.llm_mode], ["Latency (ms)", workflow.total_latency_ms], ["Tokens", workflow.total_tokens]]), controls,
        trace.node_trace.length ? el("ol", { class: "timeline" }, trace.node_trace.map(node => el("li", {}, el("strong", {}, node.node), el("p", {}, node.summary), el("small", { class: "muted" }, node.duration_ms + " ms")))) : empty("No workflow execution recorded.")),
      panel("Investigation and resolution", pairs([["Root cause", item.root_cause], ["Proposed action", item.proposed_action], ["Resolution", item.resolution_summary], ["Escalation", item.escalation_reason], ["Retrieval", trace.retrieval_strategy]]),
        collapsible("Verification evidence", item.tool_logs.filter(t => t.node_name.includes("verif")).length ?
          item.tool_logs.filter(t => t.node_name.includes("verif")).map(t => el("div", {}, el("h3", {}, t.tool_name), json(t.output))) : empty("No verification tool evidence recorded.")))),
    panel("Timeline notes", item.notes.length ? el("ol", { class: "timeline" }, item.notes.map(note => el("li", {}, el("strong", {}, note.note_type + " · " + note.author_id), el("p", {}, note.content), el("small", { class: "muted" }, note.created_at)))) : empty("No notes yet.")),
    panel("Diagnostic and remediation tools", item.tool_logs.length ? item.tool_logs.map(log => collapsible(log.node_name + " · " + log.tool_name + " · " + log.status, json({ args: log.args, output: log.output, error: log.error_message }))) : empty("No tool invocations yet.")),
    panel("Approval history", item.approvals.length ? table(["Action", "Target", "Status", "Executed", "Reviewer"], item.approvals.map(a => [a.action_name, a.target_id, badge(a.status), String(a.executed), value(a.reviewer_id)])) : empty("No approvals required or recorded.")),
    panel("Governance audit", trace.audit_events.length ? table(["Event", "Actor", "Action", "Decision", "Time"], trace.audit_events.map(a => [a.event_type, value(a.actor_id), value(a.action), value(a.decision), value(a.created_at)])) : empty("No audit events recorded."))];
}
async function approvals() {
  const data = await request("/approvals");
  const pending = data.items.filter(a => a.status === "pending");
  const history = data.items.filter(a => a.status !== "pending");
  return [heading("Approval centre", "Review sensitive simulated remediation requests and exact action parameters.", button("Refresh", () => navigate("approvals"))),
    el("h2", {}, "Pending requests · " + pending.length),
    pending.length ? el("div", {}, pending.map(a => {
      const comment = el("textarea", { maxlength: 1000, placeholder: "Optional review comment" });
      const decide = decision => mutate(async () => {
        const result = await post("/approvals/" + a.id + "/decide", { decision, review_comment: comment.value.trim() });
        await navigate("detail", result.incident_id, "Decision recorded: " + decision + ". Workflow: " + result.workflow_status + ".");
      }, "Recording decision and resuming workflow…");
      return panel(a.approval_code + " · " + a.action_name, button(a.incident_number + " · " + a.incident_title, () => navigate("detail", a.incident_id), "link"),
        pairs([["Target", a.target_id], ["Risk", a.risk_level], ["Evidence", a.evidence_summary], ["Action hash", a.action_hash]]),
        json(a.parameters), field("Reviewer comment", comment), el("div", { class: "actions" },
          button("Approve & execute", () => decide("approved"), ""), button("Reject & escalate", () => decide("rejected"), "danger"), button("Request more investigation", () => decide("investigate_more"))));
    })) : empty("No pending approvals."),
    panel("Decision history", history.length ? table(["Request", "Incident", "Decision", "Executed", "Reviewer", "Comment"], history.map(a => [a.approval_code, button(a.incident_number, () => navigate("detail", a.incident_id), "link"), badge(a.status), String(a.executed), value(a.reviewer_id), a.review_comment])) : empty("No completed approval decisions."))];
}
async function health() {
  const [health, evaluation] = await Promise.all([request("/health"), request("/evaluation/latest")]);
  const items = [heading("System health", "Inspect the backend runtime and archived evaluation.", button("Refresh", () => navigate("health"))),
    panel("API status", badge(health.status), pairs([["LLM mode", health.llm_mode], ["Live AI configured", String(health.is_live_ai)], ["Authentication", health.auth_enabled ? "Enabled" : "Disabled"], ["Synthetic environment", String(health.synthetic_environment)], ["Retrieval", health.retrieval_strategy], ["Embeddings", health.embedding_mode], ["Embedding fallback", String(health.embedding_fallback)]])),
    panel("Archived evaluation", evaluation.available ? collapsible("Saved results", json(evaluation.results)) : empty(evaluation.message))];
  if (reviewer()) {
    const environment = await request("/environment");
    items.push(panel("Simulated service health", table(["Service", "Status", "Department", "Error rate (%)"], environment.services.map(s => [s.name, badge(s.status), value(s.affected_department), s.error_rate_pct]))));
  }
  return items;
}
