from __future__ import annotations

import html
import json
import re
from pathlib import Path

SIZE_LINE = re.compile(
    r"([0-9.]+)\s*cm\s*[×x]\s*([0-9.]+)\s*cm\s*[×x]\s*([0-9.]+)\s*cm\s*·\s*([0-9]+)\s*compartments",
    re.I,
)


def view_page(source_name: str, text: str) -> str:
    if source_name.lower().endswith(".json"):
        return _page_from_spec(text)
    if "<html" in text.lower() or "<canvas" in text.lower():
        rebuilt = _spec_from_page(text)
        return _page_from_spec(json.dumps(rebuilt)) if rebuilt else text
    return _page_from_spec(text)


def render_view(workspace_root: Path, source: Path) -> dict[str, str]:
    text = source.read_text(encoding="utf-8")
    page = view_page(source.name, text)
    html_path = workspace_root / "view.html"
    html_path.write_text(page, encoding="utf-8")
    return {
        "source_path": source.name,
        "html_path": html_path.name,
        "view": "yes",
    }


def lunchbox_html(
    *,
    title: str = "School lunchbox",
    width_cm: float = 18.0,
    depth_cm: float = 12.0,
    height_cm: float = 7.0,
    compartments: int = 3,
    note: str = "A school child can open the lid. A parent can wash the tray. Foods stay in separate compartments.",
) -> str:
    spec = {
        "title": title,
        "width_cm": width_cm,
        "depth_cm": depth_cm,
        "height_cm": height_cm,
        "compartments": compartments,
        "note": note,
    }
    return _page_from_spec(json.dumps(spec))


def _spec_from_page(text: str) -> dict[str, object] | None:
    match = SIZE_LINE.search(text)
    if not match:
        return None
    title = re.search(r"<h1>(.*?)</h1>", text, re.I | re.S)
    note = re.search(r"<h1>.*?</h1>\s*<p>(.*?)</p>", text, re.I | re.S)
    return {
        "title": html.unescape(title.group(1)).strip() if title else "Design view",
        "note": html.unescape(note.group(1)).strip() if note else "Wireframe view of the shared design.",
        "width_cm": float(match.group(1)),
        "depth_cm": float(match.group(2)),
        "height_cm": float(match.group(3)),
        "compartments": int(match.group(4)),
    }


def _page_from_spec(raw: str) -> str:
    try:
        spec = json.loads(raw)
    except json.JSONDecodeError:
        spec = {}
    if not isinstance(spec, dict):
        spec = {}
    title = html.escape(str(spec.get("title") or "Design view"))
    note = html.escape(str(spec.get("note") or "Wireframe view of the shared design."))
    width = float(spec.get("width_cm") or 18)
    depth = float(spec.get("depth_cm") or 12)
    height = float(spec.get("height_cm") or 7)
    compartments = max(1, min(int(spec.get("compartments") or 3), 6))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <title>{title}</title>
  <style>
    body {{ margin: 0; font-family: Georgia, serif; background: #f6f1e7; color: #1c1915; }}
    main {{ padding: 1.2rem; }}
    h1 {{ margin: 0 0 0.4rem; font-size: 1.4rem; }}
    p {{ margin: 0 0 0.8rem; }}
    canvas {{ display: block; width: 100%; max-width: 720px; height: auto; aspect-ratio: 16 / 9; background: #efe7da; border: 1px solid #1f4e79; }}
  </style>
</head>
<body>
  <main>
    <h1>{title}</h1>
    <p>{note}</p>
    <p>{width:g} cm × {depth:g} cm × {height:g} cm · {compartments} compartments</p>
    <canvas id="view" width="640" height="360"></canvas>
  </main>
  <script>
    const canvas = document.getElementById("view");
    const gl = canvas.getContext("webgl");
    const spec = {{ width: {width}, depth: {depth}, height: {height}, compartments: {compartments} }};
    function box(w, d, h) {{
      const x = w / 2, y = h / 2, z = d / 2;
      return [
        [-x,-y,-z],[x,-y,-z],[x,-y,-z],[x,-y,z],[x,-y,z],[-x,-y,z],[-x,-y,z],[-x,-y,-z],
        [-x,y,-z],[x,y,-z],[x,y,-z],[x,y,z],[x,y,z],[-x,y,z],[-x,y,z],[-x,y,-z],
        [-x,-y,-z],[-x,y,-z],[x,-y,-z],[x,y,-z],[x,-y,z],[x,y,z],[-x,-y,z],[-x,y,z]
      ];
    }}
    const verts = box(spec.width / 10, spec.depth / 10, spec.height / 10);
    const step = spec.width / spec.compartments;
    for (let i = 1; i < spec.compartments; i++) {{
      const x = -spec.width / 20 + (step * i) / 10;
      verts.push([x, -spec.height / 20, -spec.depth / 20], [x, spec.height / 20, -spec.depth / 20]);
      verts.push([x, -spec.height / 20, spec.depth / 20], [x, spec.height / 20, spec.depth / 20]);
    }}
    if (gl) {{
      const vs = gl.createShader(gl.VERTEX_SHADER);
      gl.shaderSource(vs, "attribute vec3 p; uniform float a; void main(){{ float c=cos(a), s=sin(a); vec3 r=vec3(c*p.x+s*p.z, p.y, -s*p.x+c*p.z); gl_Position=vec4(r.x*0.55, r.y*0.7, r.z*0.28, 1.0); }}");
      gl.compileShader(vs);
      const fs = gl.createShader(gl.FRAGMENT_SHADER);
      gl.shaderSource(fs, "precision mediump float; void main(){{ gl_FragColor=vec4(0.12,0.31,0.47,1.0); }}");
      gl.compileShader(fs);
      const prog = gl.createProgram();
      gl.attachShader(prog, vs); gl.attachShader(prog, fs); gl.linkProgram(prog); gl.useProgram(prog);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(verts.flat()), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, "p");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
      const angle = gl.getUniformLocation(prog, "a");
      let t = 0.6;
      function draw() {{
        t += 0.01;
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clearColor(0.94, 0.91, 0.85, 1);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform1f(angle, t);
        gl.drawArrays(gl.LINES, 0, verts.length);
        requestAnimationFrame(draw);
      }}
      draw();
    }}
  </script>
</body>
</html>
"""
