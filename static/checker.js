"use strict";

const byId = id => document.getElementById(id);
const form = byId("factForm");
const fields = ["subject", "predicate", "object"];
const exampleClaims = {
  exact: [
    "http://dbpedia.org/resource/Haunted_Valley",
    "http://dbpedia.org/ontology/director",
    "http://dbpedia.org/resource/George_Marshall_(director)"
  ],
  redirect: [
    "http://dbpedia.org/resource/St._Paul's_University_College",
    "http://dbpedia.org/ontology/affiliation",
    "http://dbpedia.org/resource/University_of_Waterloo"
  ]
};
const descriptions = {
  exact_match: "The original triple appears in the reference graph.",
  redirect_evidence: "A redirect leads to a matching triple. Review the stored links below.",
  ambiguous_evidence: "The redirect search could not establish a unique, unambiguous match. The claim remains unresolved.",
  insufficient_evidence: "The check found neither an exact match nor qualifying single-redirect evidence. The claim remains unresolved."
};
let copyText = "";
let ready = false;
let pending = null;

function make(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function rdf(terms) {
  return terms.map(term => "<" + term + ">").join(" ") + " .";
}

function showTrail(role, start, steps) {
  const trail = make("p", "", "trail");
  trail.append(make("strong", role));
  const term = identifier => {
    const node = make("span", identifier.split(/[/#]/).pop().replaceAll("_", " "), "trail-term");
    node.title = identifier;
    return node;
  };
  trail.append(term(start));
  for (const step of steps) {
    const forward = step.direction === "forward";
    const arrow = make("span", forward ? "→" : "←", "trail-arrow");
    arrow.setAttribute("role", "img");
    arrow.setAttribute("aria-label", forward ? "forward redirect" : "reverse redirect");
    trail.append(arrow, term(forward ? step.destination : step.source));
  }
  return trail;
}

function resetEvidence() {
  copyText = "";
  byId("result").hidden = true;
  byId("copy").hidden = true;
  byId("inputError").hidden = true;
  byId("verdict").textContent = "Submit a claim to inspect its evidence.";
  byId("copy-status").textContent = "";
}

function showEvidence(data) {
  byId("verdict").textContent = descriptions[data.status];
  byId("method").textContent = data.verification_method;
  byId("score").textContent = data.prediction_score;
  byId("membership").textContent = data.membership_score;
  byId("original").textContent = rdf(data.original_triple);
  const matching = byId("matching");
  matching.replaceChildren();
  const lines = new Set();
  if (data.matching_triple && data.found) {
    matching.append(make("h3", "Matching RDF triple"), make("code", rdf(data.matching_triple), "rdf"));
    lines.add(rdf(data.matching_triple));
  }
  if (data.evidence.length) {
    matching.append(make("h3", data.supported ? "Supporting redirect and graph triple" : "Candidate redirects and graph triples"));
    // Keep large proof sets navigable. All proof triples are included in the copy action.
    for (const [index, evidence] of data.evidence.entries()) {
      const path = make("ol", "", "proof-list");
      const trails = [];
      for (const role of ["subject", "object"]) {
        const steps = evidence[role + "_steps"];
        if (steps.length) {
          trails.push(showTrail(role, data.original_triple[role === "subject" ? 0 : 2], steps));
        }
        for (const step of steps) {
          const item = make("li");
          item.append(make("strong", role[0].toUpperCase() + role.slice(1) + " · " + step.direction + " traversal"),
                      make("code", rdf(step.triple), "rdf"));
          path.append(item);
          lines.add(rdf(step.triple));
        }
      }
      const triple = make("li");
      triple.append(make("strong", "Matching RDF triple"), make("code", rdf(evidence.matching_triple), "rdf"));
      path.append(triple);
      lines.add(rdf(evidence.matching_triple));
      const details = make("details", "", "record-proof");
      details.open = index === 0;
      details.append(make("summary", "Evidence " + (index + 1) + " · " + evidence.substitution + " substitution"), ...trails, path);
      matching.append(details);
    }
  }
  byId("alternatives").hidden = !data.alternative_objects.length;
  byId("objects").replaceChildren(...data.alternative_objects.map(object => make("li", object)));
  const notes = [];
  if (data.cycle) notes.push("A redirect cycle was detected and revisits were skipped.");
  if (data.ambiguous) notes.push("The search found competing interpretations or reached its limit.");
  if (data.truncated) notes.push("The search limit was reached. Displayed paths are partial.");
  byId("notes").textContent = notes.join(" ");
  copyText = [...lines].join("\n");
  byId("copy").hidden = lines.size === 0;
  byId("result").hidden = false;
}

async function setStatus() {
  const status = byId("status");
  try {
    const response = await fetch(form.dataset.statusUrl);
    const data = await response.json();
    ready = response.ok && data.ready;
    status.textContent = ready ? data.triples.toLocaleString("en") + " graph triples" : "Graph unavailable";
  } catch {
    status.textContent = "Connection unavailable";
  }
  status.classList.toggle("ready", ready);
  byId("check").disabled = !ready;
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  const controller = new AbortController();
  pending = controller;
  resetEvidence();
  byId("check").disabled = true;
  byId("verdict").textContent = "Checking the graph…";
  const input = Object.fromEntries(fields.map(key => [key, byId(key).value.trim()]));
  try {
    const response = await fetch(form.dataset.checkUrl, {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify(input), signal: controller.signal
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "The graph check failed.");
    if (pending === controller) showEvidence(data);
  } catch (error) {
    if (pending === controller) {
      byId("verdict").textContent = "The claim could not be checked.";
      byId("inputError").textContent = error.message;
      byId("inputError").hidden = false;
    }
  } finally {
    if (pending === controller) {
      pending = null;
      byId("check").disabled = !ready;
    }
  }
});

function clearCheck() {
  if (pending) pending.abort();
  pending = null;
  resetEvidence();
  byId("check").disabled = !ready;
}

form.addEventListener("reset", clearCheck);
for (const button of document.querySelectorAll(".example")) {
  button.addEventListener("click", () => {
    clearCheck();
    fields.forEach((field, position) => { byId(field).value = exampleClaims[button.dataset.example][position]; });
    byId("subject").focus();
  });
}
byId("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(copyText);
    byId("copy-status").textContent = "RDF copied.";
  } catch {
    const text = make("textarea");
    text.value = copyText;
    text.readOnly = true;
    text.setAttribute("aria-label", "RDF evidence to copy");
    byId("copy-status").replaceChildren(document.createTextNode("Select and copy the RDF below."), text);
    text.focus();
    text.select();
  }
});
setStatus();
