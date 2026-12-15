"use strict";
const el = id => document.getElementById(id);
const examples = [
  ["Payment is due within 30 days.\n\nRefunds are available within 14 days.\n\nThe service fee is $250.",
   "Payment is due within 14 days.\n\nRefunds are available within 30 days.\n\nThe service fee is $250."],
  ["Annual salary $150,000.\n\nBonus 15%.\n\nPaid leave 30 days.",
   "Annual salary $120,000.\n\nBonus up to 15%.\n\nPaid leave 30 days.\n\n## Concerns\nPlease review salary."],
  ["Company shall reimburse employee.", "Employee shall reimburse company."]
];
let result, revision = 0, target;
function invalidate() {
  revision++;
  el("result").hidden = true;
  el("status").textContent = "";
  result = null;
}
function load(pair) {
  invalidate();
  [el("old").value, el("new").value] = pair;
  el("example").value = "";
}
el("clear").onclick = () => load(["", ""]);
el("example").onchange = e => {
  if (e.target.value !== "") { load(examples[e.target.value]); compare(); }
};
for (const id of ["old", "new"]) el(id).oninput = invalidate;
for (const button of document.querySelectorAll("[data-open]")) {
  button.onclick = () => { target = button.dataset.open; el("file").click(); };
}
el("file").onchange = async e => {
  const file = e.target.files[0], id = target;
  if (!file) return;
  e.target.value = "";
  invalidate();
  const token = revision;
  if (file.size > 200000 || !/\.(md|txt)$/i.test(file.name)) {
    el("status").textContent = "Choose a small Markdown or plain text document.";
    return;
  }
  try {
    const value = await file.text();
    if (revision === token) el(id).value = value;
  } catch { el("status").textContent = "Unable to read this file."; }
};
function node(tag, text, cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function save(name, data, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], {type}));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
el("lock").onclick = () => save("approved.redline.json", JSON.stringify(result.lock, null, 2), "application/json");
el("report").onclick = () => save("review.html", result.html, "text/html");
el("save").onclick = () => save("draft.md", el("new").value, "text/plain");
function render() {
  const {report, code, edits} = result, s = report.summary;
  el("lock").hidden = !result.lock.terms.length;
  el("title").textContent = ["No automated findings", "Changes detected", "", "Review required"][code];
  el("stats").textContent = [s.silent_changes+" silent changes", s.to_review+" to review",
    s.flagged_in_notes+" disclosed", s.kept+" kept"].join("  ·  ");
  el("rows").replaceChildren();
  for (const f of [...report.findings].sort((a,b) => Number(a.status==="kept")-Number(b.status==="kept"))) {
    const row = node("div", "", "row"), body = node("div", "");
    const status = f.disclosed ? "disclosed" : f.confidence === "review" ? "review" : f.status;
    row.append(node("span", status, "tag "+status), body);
    body.append(node("strong", f.term+"  "));
    if (status==="kept") body.append(" · "+f.found);
    else {
      if (f.expected) body.append(node("del", f.expected), " → ");
      body.append(node("span", f.found || "missing"), node("small", f.why));
      if (f.snippet && f.snippet !== f.found) body.append(node("small", f.snippet));
    }
    const edit = edits.find(([a,b]) => f.span && f.span[0]===a && f.span[1]===b);
    if (edit) {
      const button = node("button", "Restore "+edit[2]);
      button.onclick = () => {
        const chars = Array.from(el("new").value);
        chars.splice(edit[0], edit[1]-edit[0], edit[2]);
        el("new").value = chars.join("");
        compare();
      };
      row.append(button);
    }
    el("rows").append(row);
  }
  el("diff").replaceChildren();
  for (const change of report.sentence_changes) {
    const p = node("p", "");
    p.append(node("del", change.old.join(" ")), " ", node("ins", change.new.join(" ")));
    el("diff").append(p);
  }
  el("diff").parentElement.hidden = !report.sentence_changes.length;
  el("result").hidden = false;
}
async function compare() {
  invalidate();
  const token = revision;
  el("status").textContent = "Checking…";
  try {
    const response = await fetch("/review", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({old:el("old").value, new:el("new").value})});
    const data = await response.json();
    if (token !== revision) return;
    if (!response.ok) throw Error(data.error);
    result = data;
    el("status").textContent = "";
    render();
  } catch (error) {
    if (token === revision) el("status").textContent = error.message || "Check the local server.";
  }
}
el("run").onclick = compare;
load(examples[0]);
compare();
