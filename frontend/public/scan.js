// OCR runs in a separate browser worker. No page images leave the browser.
import Tesseract from "./ocr/tesseract.js";

export async function createReader() {
  const base = new URL("./ocr/", import.meta.url);
  const worker = await Tesseract.createWorker("eng", 1, {
    workerPath: new URL("worker.min.js", base).href,
    corePath: new URL("core.js", base).href,
    langPath: base.href,
    workerBlobURL: false,
    cacheMethod: "none"
  });
  return {
    async read(page) {
      const size = page.getViewport({scale: 1});
      const viewport = page.getViewport({scale: 1800 / Math.max(size.width, size.height)});
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      try {
        await page.render({canvasContext:canvas.getContext("2d"), viewport}).promise;
        const result = await worker.recognize(canvas);
        return result.data.text.trim();
      } finally {
        canvas.width = canvas.height = 0;
      }
    },
    close: () => worker.terminate()
  };
}
