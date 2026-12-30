"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { ProductModel } from "@/lib/lab-types";

export function ProductViewer({ models }: { models: ProductModel[] }) {
  const [index, setIndex] = useState(0);
  const [open, setOpen] = useState(85);
  const mount = useRef<HTMLDivElement>(null);
  const moveLid = useRef<(amount: number) => void>(null);
  const model = models[index] ?? models[0];

  useEffect(() => {
    const host = mount.current;
    if (!host || !model) return;
    const canvas = document.createElement("canvas");
    canvas.setAttribute("aria-label", "3D model of " + model.name);
    if (!canvas.getContext("webgl2", {antialias: true})) {
      host.textContent = "WebGL 2 is unavailable. Model dimensions and bay details are listed below.";
      return () => { host.textContent = ""; };
    }
    const renderer = new THREE.WebGLRenderer({canvas, antialias: true});
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setClearColor(0xeff4f6);
    host.appendChild(canvas);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(33, 1, 0.01, 40);
    const controls = new OrbitControls(camera, canvas);
    controls.enablePan = false;
    controls.minDistance = 0.8;
    controls.maxDistance = 7;
    const [width, depth, height] = model.envelope_mm;
    const [tw, td, th] = model.tray_mm;
    const root = new THREE.Group();
    root.scale.setScalar(1 / Math.max(width, depth, height));
    scene.add(root, new THREE.HemisphereLight(0xffffff, 0xb5c3ce, 2));
    const key = new THREE.DirectionalLight(0xfff6ed, 2.6);
    key.position.set(-2, 4, 3);
    scene.add(key);
    const paint = new THREE.Color(model.color);
    const rim = paint.clone().lerp(new THREE.Color(0xffffff), .48);
    function box(parent: THREE.Group, w:number, h:number, d:number, x:number, y:number, z:number, color:THREE.Color) {
      const geometry = new RoundedBoxGeometry(w, h, d, 3, Math.min(5, w/3, h/3, d/3));
      const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({color, roughness: .52}));
      mesh.position.set(x, y, z);
      parent.add(mesh);
    }
    function tray(w:number, h:number, d:number, x:number, z:number, color:THREE.Color) {
      const t = Math.min(w/5, d/5, h/5, 2);
      box(root,w,t,d,x,t/2,z,color);
      for (const side of [-1,1]) {
        box(root,t,h,d,x + side*(w-t)/2,h/2,z,color);
        box(root,w,h,t,x,h/2,z + side*(d-t)/2,color);
      }
    }
    tray(width,th,depth,0,0,paint);
    for (const bay of model.bays) {
      const [x,z] = bay.origin_mm, [w,d,h] = bay.clear_mm;
      tray(w,h,d,x+(w-tw)/2,z+(d-td)/2,rim);
    }
    const lid = new THREE.Group();
    root.add(lid);
    const thickness = Math.max(1, height-th);
    box(lid,width,thickness,depth,0,thickness/2,depth/2,paint);
    box(lid,width*.76,1,depth*.68,0,-.5,depth/2,rim);
    const draw = () => renderer.render(scene, camera);
    moveLid.current = amount => {
      lid.position.set(model.closure === "slide" ? width*.85*amount : 0,
        th + (model.closure === "lift" ? depth*.85*amount : 0), -depth/2);
      lid.rotation.x = model.closure === "hinge" ? -amount*1.95 : 0;
      draw();
    };
    controls.target.set(model.closure === "slide" ? .24 : 0, .24, 0);
    camera.position.set(1.12, 1.52, 1.78);
    controls.update();
    controls.addEventListener("change", draw);
    const resize = new ResizeObserver(() => {
      const w = host.clientWidth, h = host.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w,h);
      camera.aspect = w/h;
      camera.zoom = Math.min(1, camera.aspect * .7);
      camera.updateProjectionMatrix();
      draw();
    });
    resize.observe(host);
    return () => {
      resize.disconnect();
      moveLid.current = null;
      controls.dispose();
      scene.traverse(node => {
        if (node instanceof THREE.Mesh) { node.geometry.dispose(); node.material.dispose(); }
      });
      renderer.dispose();
      canvas.remove();
    };
  }, [model]);
  useEffect(() => { moveLid.current?.(open / 100); }, [open, model]);

  return <section className="grid gap-3 rounded-xl border p-4 text-sm">
    <h3 className="font-semibold">3D concepts · drag to rotate</h3>
    <div className="flex flex-wrap gap-2">{models.map((m,i) =>
      <button type="button" key={m.name} className="rounded-md border px-3 py-1.5 aria-pressed:bg-teal-800 aria-pressed:text-white" aria-pressed={m === model} onClick={() => setIndex(i)}>{m.name}</button>)}</div>
    <div className="h-80 w-full min-w-0 overflow-hidden rounded-lg bg-slate-100" ref={mount} />
    <label className="flex items-center gap-3">Open lid · {model.closure}<input type="range" className="min-w-0 flex-1 accent-teal-800" value={open} onChange={e => setOpen(Number(e.target.value))}/>{open}%</label>
    <p>{model.envelope_mm.join(" × ")} mm · {model.use} {model.tradeoff}</p>
    <p className="text-xs text-muted-foreground">{model.bays.map(b => b.id + " " + b.clear_mm.join(" × ") + " mm").join(" · ")}. Dimensions come from the submitted models. Wall thickness and lid motion are illustrative.</p>
  </section>;
}
