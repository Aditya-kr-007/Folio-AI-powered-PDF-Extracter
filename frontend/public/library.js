import "./compat.js";
import {getDocument, GlobalWorkerOptions, OPS} from "./pdf.js";
GlobalWorkerOptions.workerSrc = new URL("./worker.js", import.meta.url).href;
const library = new Map();
let enabled = true;
export const setAI = value => { enabled = value; };
export const aiEnabled = () => enabled;

async function add(file, progress = () => {}) {
  if (file.size > 15 * 1024 * 1024) throw Error("Maximum file size is 15 MB.");
  const bytes = await file.arrayBuffer();
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  const id = Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, "0")).join("");
  if (library.has(id)) return {id, duplicate:true};
  const task = getDocument({data:bytes, isEvalSupported:false, useSystemFonts:true});
  let reader;
  try {
    const pdf = await task.promise;
    if (pdf.numPages > 250) throw Error("Maximum 250 pages per file.");
    const parts = [];
    for (let page = 1; page <= pdf.numPages; page++) {
      const sheet = await pdf.getPage(page);
      const {items} = await sheet.getTextContent();
      let text = items.map(i => (i.str || "") + (i.hasEOL ? "\n" : " ")).join("").trim();
      if (text.length < 60) {
        const images = [OPS.paintImageXObject, OPS.paintInlineImageXObject, OPS.paintImageMaskXObject];
        if (!text || (await sheet.getOperatorList()).fnArray.some(op => images.includes(op))) {
          progress("Reading image text · Page " + page + " of " + pdf.numPages);
          if (!reader) {
            const {createReader} = await import("./scan.js");
            reader = await createReader();
          }
          const extra = await reader.read(sheet);
          if (extra && !text.includes(extra)) text = (text + "\n" + extra).trim();
        }
      }
      sheet.cleanup();
      for (let i = 0; i < text.length; i += 1050) {
        const part = text.slice(i, i+1250).trim();
        if (part) parts.push({name:file.name, page, text:part});
        if (parts.length > 500) throw Error("Split this PDF into smaller files.");
        if (i + 1250 >= text.length) break;
      }
    }
    if (!parts.length) throw Error("No readable text found after OCR.");
    if (library.has(id)) return {id, duplicate:true};
    library.set(id, {id, name:file.name, pages:pdf.numPages, parts});
    return {id};
  } finally {
    if (reader) await reader.close();
    await task.destroy();
  }
}

const stop = new Set("a an and or of the to for in on is be that which about how does do what are was were can you my me please give tell from with this these project document pdf it its has have list explain".split(" "));
function terms(text) {
  return (text.toLowerCase().normalize("NFKD").replace(/\p{M}/gu,"").match(/[\p{L}\p{N}]+/gu) || [])
    .filter(t => !stop.has(t)).map(t => t.length > 4 ? t.replace(/s$/, "") : t);
}
function retrieve(question, document) {
  const parts = [...library.values()].filter(d => !document || d.id === document).flatMap(d => d.parts);
  const query = new Set(terms(question));
  if (/\bprojects?\b/i.test(question)) query.add("project");
  const scores = parts.map(part => {
    const counts = new Map();
    for (const word of terms(part.text)) {
      if (query.has(word)) counts.set(word, (counts.get(word) || 0) + 1);
    }
    const score = counts.size * 4 + [...counts.values()].reduce((n, v) => n + Math.log(v), 0);
    return {part, score};
  });
  if (aiEnabled() && /summari[sz]|overview|main points/i.test(question) && parts.length > 10) {
    return Array.from({length:10}, (_, i) => parts[Math.round(i*(parts.length-1)/9)]);
  }
  const ranked = scores.filter(r => aiEnabled() || r.score > 0).sort((a,b) => b.score-a.score);
  const selected = new Set();
  for (const {part, score} of ranked) {
    selected.add(part);
    // Include an example immediately after a matching title in the same document.
    if (score && part.text.length <= 75) {
      const doc = [...library.values()].find(d => d.parts.includes(part));
      const next = doc.parts.find(p => p.page === part.page + 1);
      if (next) selected.add(next);
    }
    if (selected.size >= 10) break;
  }
  return [...selected].slice(0, aiEnabled() ? 10 : 5);
}

async function generate(question, sources) {
  if (!enabled) throw Error("Turn AI on to ask Gemini.");
  const response = await fetch("https://folio-pdf-chat-api-117.secretstoat32.chatgpt.site/answer", {
    method:"POST", headers:{"Content-Type":"application/json"}, credentials:"omit",
    body:JSON.stringify(sources ? {question,excerpts:sources.map(p => p.text)} : {question,general:true}),
    signal:AbortSignal.timeout(60000)
  });
  if (!response.ok) throw Error(response.status === 429 ? "AI usage limit reached. Try later or turn AI off for local search." : "AI unavailable. Try again or turn AI off for local search.");
  const result = await response.json();
  if (!sources) return result;
  if (!Array.isArray(result.sources) || typeof result.answer !== "string") throw Error("Invalid answer format. Retry.");
  const used = [...new Set(result.sources)].map(n => Number.isInteger(n) && sources[n-1]);
  if (used.some(s => !s)) throw Error("Invalid page reference. Retry.");
  if (!used.length || !result.answer.trim()) return {found:false,answer:"I couldn’t find an answer in the provided PDFs. Would you like an answer from general knowledge?"};
  return {found:true, answer:result.answer, sources:used};
}

export async function api(path, options = {}) {
  if (options.method === "DELETE") return library.delete(path.split("/")[1]);
  if (path === "documents") return options.body ? add(options.body.get("file"), options.progress) : [...library.values()];
  const {question, document} = JSON.parse(options.body);
  if (path === "general") return generate(question);
  const sources = retrieve(question, document);
  if (enabled && sources.length) return generate(question, sources);
  if (!sources.length) return {found:false,local:true,answer:"No matching text. Try different keywords or enable AI."};
  return {local:true,found:true,sources,answer:"Matching passages from your PDFs. Enable AI for a written answer."};
}
