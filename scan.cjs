const { readFileSync } = require("node:fs");
const { prepareZXingModule, readBarcodes } = require("zxing-wasm/reader");

async function main() {
  const wasmPath = require.resolve("zxing-wasm/reader/zxing_reader.wasm");
  prepareZXingModule({ overrides: { wasmBinary: readFileSync(wasmPath) } });

  // Read the pipe as a stream for compatibility with Windows.
  const chunks = [];
  for await (const chunk of process.stdin) {
    chunks.push(chunk);
  }
  const input = Buffer.concat(chunks);
  const variants = process.argv[2] === "variants";
  const images = variants ? JSON.parse(input).map((item) => Buffer.from(item, "base64")) : [input];
  const options = {
    formats: ["EAN-13", "EAN-8", "UPC-A"],
    tryHarder: true,
    tryRotate: true,
    tryInvert: true,
    tryDownscale: !variants,
  };
  const codes = new Set();
  for (const image of images) {
    const hits = await readBarcodes(image, options);
    for (const { text } of hits) codes.add(text.length === 12 ? "0" + text : text);
    if (codes.size > 1) break;
  }
  process.stdout.write(JSON.stringify([...codes].sort()));
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
