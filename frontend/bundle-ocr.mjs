// Copy the browser-only OCR runtime into the static Hugging Face deployment.
import { copyFileSync, mkdirSync } from "node:fs";
const modules = new URL("./node_modules/", import.meta.url);
const target = new URL("./public/ocr/", import.meta.url);
mkdirSync(target, {recursive:true});
function copy(source, name) {
  copyFileSync(new URL(source, modules), new URL(name, target));
}
copy("tesseract.js/dist/tesseract.esm.min.js", "tesseract.js");
copy("tesseract.js/dist/worker.min.js", "worker.min.js");
copy("tesseract.js/dist/worker.min.js.LICENSE.txt", "worker.min.js.LICENSE.txt");
copy("tesseract.js/dist/tesseract.min.js.LICENSE.txt", "tesseract.min.js.LICENSE.txt");
copy("tesseract.js/LICENSE.md", "LICENSE.md");
copy("tesseract.js-core/LICENSE", "LICENSE-core");
copy("tesseract.js-core/tesseract-core-lstm.wasm.js", "core.js");
copy("@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz", "eng.traineddata.gz");
