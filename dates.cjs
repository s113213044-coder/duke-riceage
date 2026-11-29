const { join } = require("node:path");
const { createWorker, OEM, PSM } = require("tesseract.js");

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
  const contrast = process.argv[2] === "contrast";
  const dotPrint = process.argv[2] === "dot-print";
  const worker = await createWorker(dotPrint ? "eng" : contrast ? "chi_tra+eng" : "eng+chi_tra", OEM.LSTM_ONLY, {
    langPath: join(__dirname, "ocr-model"),
    cacheMethod: "none",
  });
  try {
    const mode = dotPrint ? PSM.SINGLE_LINE : contrast ? PSM.SINGLE_BLOCK : PSM.SPARSE_TEXT;
    await worker.setParameters(dotPrint
      ? { tessedit_pageseg_mode: mode, tessedit_char_whitelist: "0123456789./:- " }
      : { tessedit_pageseg_mode: mode });
    const { data } = await worker.recognize(Buffer.concat(chunks));
    process.stdout.write(JSON.stringify(data.text));
  } finally {
    await worker.terminate();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
