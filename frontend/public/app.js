import {api, setAI, aiEnabled} from "./library.js";
const $ = selector => document.querySelector(selector);
const el = (tag, text, cls = "") => {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
};
let docs = [], selected = null, busy = false;
const statusLine = $("#status"), input = $("textarea"), thread = $("#thread");
$("#settings").onclick = () => {
  setAI(!aiEnabled());
  $("#settings").textContent = aiEnabled() ? "AI on" : "AI off";
  $("#settings").setAttribute("aria-pressed", String(aiEnabled()));
  $(".note").textContent = aiEnabled() ? "Gemini uses selected passages. Check answers against the excerpts." : "Local search only. Turn on AI for written answers.";
  $("#ideas button").textContent = aiEnabled() ? "Summarize the main points" : "What are the main findings?";
};
function render() {
  const library = $("#library");
  library.replaceChildren();
  if (!docs.some(d => d.id === selected)) selected = null;
  $("#count").textContent = docs.length;
  for (const d of [{id:null,name:"All documents"}, ...docs]) {
    const row = el("div", "", "row" + (selected === d.id ? " active" : ""));
    const choose = el("button", d.name);
    choose.title = d.name;
    choose.setAttribute("aria-pressed", selected === d.id);
    choose.onclick = () => { selected = d.id; render(); };
    if (d.id) choose.append(el("small", d.pages + (d.pages === 1 ? " page" : " pages")));
    row.append(choose);
    if (d.id) {
      const remove = el("button", "×", "remove");
      remove.title = "Remove " + d.name;
      remove.onclick = async () => {
        if (!confirm("Remove " + d.name + " from the index?")) return;
        try {
          await api("documents/" + d.id, {method:"DELETE"});
          await refresh();
        } catch (e) { statusLine.textContent = e.message; }
      };
      row.append(remove);
    }
    library.append(row);
  }
  $("#scope").textContent = "Searching · " + (docs.find(d => d.id === selected)?.name || "All documents");
  $("#hint").textContent = docs.length ? "Choose a document or search across your library." : "Add a text PDF to search its pages. No account required.";
  $("#send").disabled = busy || !docs.length;
}
async function refresh() {
  docs = await api("documents");
  render();
}
$("#add").onclick = () => $("#files").click();
$("#files").onchange = async event => {
  const queue = [...event.target.files], total = queue.length, errors = [];
  event.target.value = "";
  if (!total) return;
  $("#add").disabled = true;
  let done = 0, duplicates = 0, uploadedId = null;
  async function worker() {
    while (queue.length) {
      const file = queue.shift();
      statusLine.textContent = "Indexing PDFs · " + done + "/" + total;
      try {
        const body = new FormData();
        body.append("file", file);
        const info = await api("documents", {method:"POST", body});
        uploadedId = info.id;
        if (info.duplicate) duplicates++;
      } catch (e) { errors.push(file.name + " — " + e.message); }
      done++;
    }
  }
  await Promise.all([worker(), worker()]);
  const added = done - errors.length - duplicates;
  if (uploadedId) selected = total === 1 ? uploadedId : null;
  try { await refresh(); } catch (e) { errors.push(e.message); }
  statusLine.textContent = [added + " added · " + duplicates + " already indexed", ...errors].join("\n");
  $("#add").disabled = false;
};
$("#clear").onclick = () => {
  thread.querySelectorAll("article").forEach(node => node.remove());
  $("#intro").hidden = false;
  input.value = "";
  input.focus();
};
document.querySelectorAll("#ideas button").forEach(button => {
  button.onclick = () => { input.value = button.textContent; input.focus(); };
});
input.onkeydown = event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    $("form").requestSubmit();
  }
};
function showSources(reply, sources) {
  const list = el("div", "", "sources");
  list.append(el("strong", sources.length === 1 ? "Supporting page" : "Supporting pages"));
  for (const {name, page, text} of sources) {
    const card = el("figure", "", "source");
    const caption = el("figcaption", "");
    caption.append(el("strong", name), el("span", "Page " + page));
    const quote = el("blockquote", text);
    card.append(caption, quote);
    if (text.length > 260) {
      const preview = text.slice(0, 260).replace(/\s+\S*$/, "") + "…";
      quote.textContent = preview;
      const toggle = el("button", "Show full excerpt");
      toggle.type = "button";
      toggle.setAttribute("aria-expanded", "false");
      toggle.onclick = () => {
        const expand = toggle.getAttribute("aria-expanded") === "false";
        quote.textContent = expand ? text : preview;
        toggle.textContent = expand ? "Show less" : "Show full excerpt";
        toggle.setAttribute("aria-expanded", String(expand));
      };
      card.append(toggle);
    }
    list.append(card);
  }
  reply.append(list);
}

$("form").onsubmit = async event => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question || busy || !docs.length) return;
  busy = true;
  $("#send").disabled = $("#clear").disabled = true;
  $("#intro").hidden = true;
  input.value = "";
  const reply = el("article", "Searching documents…", "reply");
  thread.append(el("article", question, "question"), reply);
  thread.scrollTop = thread.scrollHeight;
  try {
    const data = await api("chat", {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({question, document:selected})});
    reply.textContent = data.answer;
    if (data.local && !data.found) return;
    if (!data.found) {
      const offer = el("button", "Answer from general knowledge", "offer");
      const note = el("div", "");
      reply.append(offer, note);
      offer.onclick = async () => {
        offer.disabled = true;
        note.textContent = "Generating…";
        try {
          const result = await api("general", {method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({question})});
          offer.remove();
          note.replaceChildren(el("strong", "General knowledge · Outside your PDFs"), el("p", result.answer));
        } catch (e) { note.textContent = e.message; offer.disabled = false; }
      };
      return;
    }
    reply.replaceChildren(el("strong", data.local ? "Search results" : "Answer", "answer-title"), el("p", data.answer, "answer-body"));
    showSources(reply, data.sources);
  } catch (e) { reply.textContent = e.message; } finally {
    busy = $("#clear").disabled = false;
    render();
    reply.scrollIntoView({block:reply.offsetHeight > thread.clientHeight ? "start" : "nearest"});
  }
};
render();
refresh().catch(e => { statusLine.textContent = e.message; });
