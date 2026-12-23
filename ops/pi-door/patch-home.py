from pathlib import Path
import sys

p = Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
anchor = '    <div id="fridge" hidden>'
block = """    <div id="fridge" hidden>
      <!-- QR door controls: actual door closed state is not sensed. -->
      <p id="qr-door-mode" role="status" hidden></p>
      <section id="qr-door-controls" class="stack" hidden>
        <button id="qr-door-relock" type="button" class="secondary">\u624b\u52d5\u4e0a\u9396\u51b0\u7bb1</button>
        <p id="qr-door-status" role="status" aria-live="polite">\u95dc\u9580\u5f8c\u8acb\u624b\u52d5\u4e0a\u9396\u3002</p>
      </section>"""
script = """  <script defer src="{{ url_for('static', filename='door-home.js', v='20261224-4') }}"></script>"""
if 'id="qr-door-controls"' not in text:
    if text.count(anchor) != 1:
        raise SystemExit("Unexpected fridge template; no patch written")
    text = text.replace(anchor, block, 1)
elif 'id="qr-door-mode"' not in text:
    old = '      <section id="qr-door-controls" class="stack" hidden>'
    if text.count(old) != 1: raise SystemExit("Unexpected QR controls")
    text = text.replace(old, '      <p id="qr-door-mode" role="status" hidden></p>\n' + old)
if "filename='door-home.js'" not in text:
    if text.count("</head>") != 1:
        raise SystemExit("Unexpected head; no patch written")
    text = text.replace("</head>", script + "\n</head>", 1)
else:
    text = text.replace("filename='door-home.js', v='20261224-2'", "filename='door-home.js', v='20261224-4'")
text = text.replace("filename='mobile.js', v=build_id)", "filename='mobile.js', v=build_id ~ '-door4')")
text = text.replace("v=build_id ~ '-door3'", "v=build_id ~ '-door4'")
text = text.replace("filename='door-home.js', v='20261224-3'", "filename='door-home.js', v='20261224-4'")
js = Path(sys.argv[2])
source = js.read_text(encoding="utf-8")
changes = [
 ('async function refresh() {', 'if (window.LSADoorAccess) window.LSADoorAccess.onchange = data => {\n  if (current) { Object.assign(current, data); render(current); }\n};\n\nasync function refresh() {'),
 ("button.disabled = !item.can_take || current.busy;", "button.disabled = !item.can_take || current.busy || !current.door_editable;"),
 ("const op = state.pending;", "window.LSADoorAccess?.render(state);\n  const op = state.door_editable ? state.pending : null;"),
 ('byId("check-in").hidden = state.busy;', 'byId("check-in").hidden = state.busy || !state.door_editable;'),
 ('  login_required:', '  door_readonly: "\\u51b0\\u7bb1\\u9396\\u9580\\u6216\\u7531\\u5176\\u4ed6\\u4f7f\\u7528\\u8005\\u4f7f\\u7528\\uff0c\\u76ee\\u524d\\u53ea\\u80fd\\u67e5\\u770b\\u3002",\n  lock_before_logout: "\\u8acb\\u5148\\u624b\\u52d5\\u4e0a\\u9396\\u518d\\u767b\\u51fa\\u3002",\n  login_required:'),
]
for old,new in changes:
    if new not in source:
        if source.count(old) != 1: raise SystemExit("Unexpected mobile.js structure; no patch written")
        source=source.replace(old,new,1)
# script must load before mobile.js so its render function exists on first render.
lines = text.splitlines()
door_lines=[line for line in lines if "filename='door-home.js'" in line]
mobile_lines=[line for line in lines if "filename='mobile.js'" in line]
if len(door_lines)!=1 or len(mobile_lines)!=1: raise SystemExit("Unexpected scripts")
lines.remove(door_lines[0])
lines.insert(lines.index(mobile_lines[0]),door_lines[0])
text="\n".join(lines)+"\n"
js.write_text(source,encoding="utf-8",newline="\n")
p.write_text(text,encoding="utf-8",newline="\n")
