from __future__ import annotations

import html
import json
import re
from pathlib import Path

_HTML_VIEW = re.compile(r"<(?:html|canvas|svg|model-viewer)(?:\s|>)", re.IGNORECASE)


def view_page(source_name: str, text: str) -> str:
    name = source_name.lower()
    if name.endswith((".html", ".htm")) or (not name.endswith(".json") and _HTML_VIEW.search(text)):
        return text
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
    note: str = "A school-desk concept with a broad thumb latch and a lift-out tray.",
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
    labels = ("Sandwich", "Fruit", "Snack") if compartments == 3 else tuple(
        f"Bay {index}" for index in range(1, compartments + 1)
    )
    bays = "".join(f'<span class="bay">{label}</span>' for label in labels)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{title}</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: system-ui, sans-serif; background: #f4f3ec; color: #19372d; }}
    main {{ max-width: 960px; margin: auto; padding: clamp(1rem, 5vw, 2.2rem); }}
    h1 {{ margin: 0 0 .4rem; font-size: clamp(1.6rem, 4vw, 2.5rem); letter-spacing: -.035em; }}
    h2 {{ margin: 0 0 .65rem; font-size: .94rem; }}
    p {{ margin: 0 0 .75rem; line-height: 1.45; }}
    .envelope {{ color: #42665b; font-size: .9rem; }}
    .views {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 18rem), 1fr)); gap: 1rem; }}
    .view {{ min-width: 0; padding: 1.1rem; border: 1px solid #c4cfc0; border-radius: 14px; background: #fffdf6; }}
    .plan {{ display: grid; grid-template-columns: repeat({min(compartments, 3)}, minmax(0, 1fr)); gap: .32rem; border: 2px solid #315b4b; border-radius: 22px; padding: .55rem; background: #b2c8b6; aspect-ratio: {width:g} / {depth:g}; }}
    .plan[data-bays="3"] {{ grid-template-columns: 1.55fr 1fr; grid-template-rows: 1fr 1fr; }}
    .plan[data-bays="3"] .bay:first-child {{ grid-row: span 2; }}
    .bay {{ display: grid; place-items: center; border: 1px solid #7f9e87; border-radius: 13px; background: #edf0dc; box-shadow: inset 0 3px 6px #315b4b17; font-size: .82rem; font-weight: 650; }}
    .bay:nth-child(2) {{ background: #f0e4ae; }}
    .bay:nth-child(3) {{ background: #f3d6bb; }}
    .mechanism {{ position: relative; display: grid; align-content: end; min-height: clamp(9rem, 24vw, 12rem); padding: 1rem 1rem 1.35rem; overflow: hidden; border-radius: 10px; background: #e9eee2; }}
    .lid {{ height: 1.55rem; border: 2px solid #315b4b; border-radius: 8px; background: #cad9c1; transform: rotate(-13deg); transform-origin: left center; }}
    .lid::after {{ content: ""; position: absolute; right: .2rem; top: 100%; width: 19%; height: .55rem; border: 2px solid #763b22; border-radius: 0 0 5px 5px; background: #eab08c; }}
    .tray {{ margin: .65rem .6rem 0; height: .7rem; border: 1px solid #68866d; border-radius: 4px; background: #b2c8a9; }}
    .shell {{ height: 1.6rem; border: 2px solid #315b4b; border-radius: 2px 2px 12px 12px; background: #cad9c1; }}
    .steps {{ padding-left: 1.2rem; margin: .7rem 0 0; font-size: .82rem; line-height: 1.55; }}
    details {{ margin-top: 1rem; }}
    summary {{ width: fit-content; cursor: pointer; font-size: .86rem; font-weight: 600; }}
    summary:focus-visible {{ outline: 2px solid #315b4b; outline-offset: 3px; }}
    .dimension {{ margin: .7rem 0 0; color: #42665b; font-size: .78rem; }}
    canvas {{ display: block; margin-top: .65rem; width: 100%; max-width: 36rem; height: auto; aspect-ratio: 16 / 9; border-radius: 8px; background: #f6f1e7; }}
    canvas[hidden] {{ display: none; }}
  </style>
</head>
<body>
  <main>
    <h1>{title}</h1>
    <p>{note}</p>
    <p class="envelope">Concept envelope · {width:g} cm × {depth:g} cm × {height:g} cm · {compartments} compartments</p>
    <div class="views">
      <section class="view">
        <h2>Tray plan</h2>
        <div class="plan" data-bays="{compartments}" role="img" aria-label="Top view with {compartments} compartments: {', '.join(labels)}">{bays}</div>
        <p class="dimension">{width:g} cm wide × {depth:g} cm deep · schematic compartment layout</p>
      </section>
      <section class="view">
        <h2>Release and remove</h2>
        <div class="mechanism" role="img" aria-label="Schematic side view with a rear hinge at left, a front latch at right, and a tray above the base">
          <div class="lid"></div><div class="tray"></div><div class="shell"></div>
        </div>
        <ol class="steps">
          <li>Rest the base on a desk and release the front thumb latch.</li>
          <li>Lift the hinged lid and pull the tray straight up for washing.</li>
        </ol>
      </section>
    </div>
    <details>
      <summary>Inspect the outer shell wireframe</summary>
      <canvas id="view" width="640" height="360" aria-label="Rotating view of the outer shell">The tray plan is available above.</canvas>
      <p class="dimension" id="view-status">{height:g} cm outer height · WebGL view</p>
    </details>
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
      const shell = canvas.closest("details");
      const animated = !matchMedia("(prefers-reduced-motion: reduce)").matches;
      function draw() {{
        if (!shell.open) return;
        if (animated) t += 0.01;
        gl.viewport(0, 0, canvas.width, canvas.height);
        gl.clearColor(0.94, 0.91, 0.85, 1);
        gl.clear(gl.COLOR_BUFFER_BIT);
        gl.uniform1f(angle, t);
        gl.drawArrays(gl.LINES, 0, verts.length);
        if (animated) requestAnimationFrame(draw);
      }}
      shell.addEventListener("toggle", draw);
    }} else {{
      canvas.hidden = true;
      document.getElementById("view-status").textContent = "Use the tray plan and the release drawing above to inspect the concept.";
    }}
  </script>
</body>
</html>
"""
