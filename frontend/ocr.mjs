// Local FastAPI helper. PDF bytes arrive on stdin and never go to a remote OCR service.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createCanvas, DOMMatrix, ImageData, Path2D } from "@napi-rs/canvas";
import { createWorker } from "tesseract.js";
import "./public/compat.js";

Object.assign(globalThis, { DOMMatrix, ImageData, Path2D });
const { getDocument } = await import("pdfjs-dist/legacy/build/pdf.mjs");
const pdf = await getDocument({
  data: new Uint8Array(readFileSync(0)), isEvalSupported: false, verbosity: 0
}).promise;
const langPath = fileURLToPath(new URL("./node_modules/@tesseract.js-data/eng/4.0.0_best_int", import.meta.url));
const worker = await createWorker("eng", 1, {langPath, cacheMethod:"none"});
const result = {};
try {
  for (const number of JSON.parse(process.argv[2])) {
    const page = await pdf.getPage(number);
    const size = page.getViewport({scale:1});
    const viewport = page.getViewport({scale:1800 / Math.max(size.width, size.height)});
    const canvas = createCanvas(Math.ceil(viewport.width), Math.ceil(viewport.height));
    await page.render({canvasContext:canvas.getContext("2d"), viewport}).promise;
    const {data} = await worker.recognize(canvas.toBuffer("image/png"));
    result[number] = data.text.trim();
    page.cleanup();
  }
  console.log(JSON.stringify(result));
} finally {
  await worker.terminate();
  await pdf.destroy();
}
