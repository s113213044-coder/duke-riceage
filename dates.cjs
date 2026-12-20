const { join } = require("node:path");
const { createWorker, OEM, PSM } = require("tesseract.js");

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
  const mode = process.argv[2];
  const dotPrint = mode === "dot-print" || mode === "dot-batch";
  // Barcode fallback: read the number printed under the bars. A digit whitelist
  // made the LSTM model misread printed EAN numbers, so the caller filters digits.
  const digits = mode === "digits";
  const batch = mode === "batch" || mode === "dot-batch" || digits;
  const worker = await createWorker(dotPrint || digits ? "eng" : "eng+chi_tra", OEM.LSTM_ONLY, {
    langPath: join(__dirname, "ocr-model"),
    cacheMethod: "none",
  });
  try {
    const pageMode = dotPrint ? PSM.SINGLE_LINE : mode === "contrast" ? PSM.SINGLE_BLOCK : PSM.SPARSE_TEXT;
    await worker.setParameters(dotPrint
      ? { tessedit_pageseg_mode: pageMode, tessedit_char_whitelist: "0123456789./:- " }
      : { tessedit_pageseg_mode: pageMode, thresholding_method: batch ? "2" : "0" });
    const input = Buffer.concat(chunks);
    const images = batch ? JSON.parse(input).map((image) => Buffer.from(image, "base64")) : [input];
    const text = [];
    for (const image of images) {
      const { data } = await worker.recognize(image);
      text.push(data.text);
    }
    process.stdout.write(JSON.stringify(batch ? text : text[0]));
  } finally {
    await worker.terminate();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
