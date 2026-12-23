from pathlib import Path
import sys

p = Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
anchor = '    <div id="fridge" hidden>'
block = """    <div id="fridge" hidden>
      <!-- QR door controls: actual door closed state is not sensed. -->
      <section id="qr-door-controls" class="stack" hidden>
        <button id="qr-door-relock" type="button" class="secondary">\u624b\u52d5\u4e0a\u9396\u51b0\u7bb1</button>
        <p id="qr-door-status" role="status" aria-live="polite">\u5df2\u767c\u9001\u89e3\u9396\u6307\u4ee4\uff1b\u95dc\u9580\u5f8c\u8acb\u624b\u52d5\u4e0a\u9396\u3002</p>
      </section>"""
script = """  <script defer src="{{ url_for('static', filename='door-home.js', v='20261224-2') }}"></script>"""
if 'id="qr-door-controls"' not in text:
    if text.count(anchor) != 1:
        raise SystemExit("Unexpected fridge template; no patch written")
    text = text.replace(anchor, block, 1)
if "filename='door-home.js'" not in text:
    if text.count("</head>") != 1:
        raise SystemExit("Unexpected head; no patch written")
    text = text.replace("</head>", script + "\n</head>", 1)
p.write_text(text, encoding="utf-8", newline="\n")
