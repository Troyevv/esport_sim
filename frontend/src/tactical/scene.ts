import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { RefObject } from "react";
import type { TacticalProps } from "./TacticalView";
import { onLayer } from "../mapLayer";
import { readMap } from "./mapMesh";
import { TerrainPass } from "./terrainPass";
import { Players } from "./players";
import { drawLabels, drawMarker } from "./markers";
import { drawOverlay } from "./overlay";

type State = TacticalProps & {
  layer: string;
  shadows: boolean;
  follow: boolean;
  incline: number;
};
export type TacticalCamera = {
  zoom: (factor: number) => void;
  rotate: (sign: number) => void;
  reset: () => void;
  destroy: () => void;
  invalidate: () => void;
};

export async function createScene(
  host: HTMLElement,
  latest: RefObject<State>,
  mobile: boolean,
  signal: AbortSignal,
): Promise<TacticalCamera> {
  const map = latest.current.frame.world.map;
  const terrain = await readMap(
    map,
    mobile,
    signal,
    latest.current.packages?.[mobile ? "mobile" : "normal"],
  );
  const terrainMaterial = (
    terrain.children[0] as THREE.Mesh<
      THREE.BufferGeometry,
      THREE.MeshStandardMaterial
    >
  ).material;
  function freeTerrain() {
    terrain.children.forEach((child) =>
      (child as THREE.Mesh).geometry.dispose(),
    );
    terrainMaterial.dispose();
  }
  let renderer: THREE.WebGLRenderer;
  try {
    signal.throwIfAborted();
    renderer = new THREE.WebGLRenderer({
      antialias: !mobile,
      alpha: true,
      powerPreference: mobile ? "low-power" : "high-performance",
    });
  } catch (reason) {
    freeTerrain();
    throw reason;
  }
  const hud = document.createElement("canvas");
  const ctx = hud.getContext("2d");
  if (!ctx) {
    freeTerrain();
    renderer.dispose();
    renderer.forceContextLoss();
    throw new Error("Нет контекста подписей");
  }
  const canvas = renderer.domElement;
  host.append(canvas, hud);
  const scene = new THREE.Scene(),
    camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 1800);
  scene.add(terrain, new THREE.HemisphereLight(0xfff0d8, 0x637583, 1.73));
  const sun = new THREE.DirectionalLight(0xffebce, 2.05);
  const bounds = new THREE.Box3().setFromObject(terrain),
    center = bounds.getCenter(new THREE.Vector3());
  const extent = bounds.getSize(new THREE.Vector3());
  const span = Math.max(extent.x, extent.z);
  sun.position.copy(center).add(new THREE.Vector3(-160, 290, -140));
  sun.target.position.copy(center);
  scene.add(sun, sun.target);
  sun.castShadow = true;
  sun.shadow.mapSize.setScalar(mobile ? 512 : 1024);
  Object.assign(sun.shadow.camera, {
    left: -span * 0.7,
    right: span * 0.7,
    top: span * 0.7,
    bottom: -span * 0.7,
    far: 900,
  });
  sun.shadow.normalBias = 0.22;
  sun.shadow.bias = -0.0002;
  renderer.shadowMap.autoUpdate = false;
  let shadowLayer = "";
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  const cachedMap = new TerrainPass();
  const actors = new Players();
  scene.add(actors.root);
  const controlsRoot = canvas.getRootNode();
  const controls = new OrbitControls(camera, canvas);
  let tilt = THREE.MathUtils.degToRad(latest.current.incline);
  controls.enableDamping = true;
  controls.dampingFactor = 0.18;
  controls.minPolarAngle = controls.maxPolarAngle = tilt;
  controls.minAzimuthAngle = -Math.PI * 0.26;
  controls.maxAzimuthAngle = Math.PI * 0.26;
  controls.minZoom = 0.72;
  controls.maxZoom = 8;
  controls.screenSpacePanning = false;
  controls.mouseButtons.LEFT = THREE.MOUSE.PAN;
  controls.mouseButtons.RIGHT = THREE.MOUSE.ROTATE;
  controls.touches.ONE = THREE.TOUCH.PAN;
  controls.touches.TWO = THREE.TOUCH.DOLLY_PAN;
  const vec = new THREE.Vector3(),
    offset = new THREE.Vector3();
  let width = 1,
    height = 1,
    dpr = 1,
    dirty = true,
    raf = 0,
    inView = true,
    disposed = false;
  let targetZoom: number | null = null,
    targetAngle: number | null = null,
    lastDraw = 0;
  let previousContext = "",
    previousTick = -1,
    previousRound = -1;
  let previousView: string | undefined;
  let picks: { id: string; x: number; y: number }[] = [];
  const project = (x: number, y: number, z: number) => {
    vec.set(x, z, y).project(camera);
    return { x: ((vec.x + 1) * width) / 2, y: ((1 - vec.y) * height) / 2 };
  };
  const layerCenters = new Map<string, THREE.Vector3>();
  for (const layer of new Set(terrain.children.map((tile) => tile.name))) {
    const box = new THREE.Box3();
    terrain.children
      .filter((tile) => tile.name === layer)
      .forEach((tile) => box.expandByObject(tile));
    layerCenters.set(layer, box.getCenter(new THREE.Vector3()));
  }
  let fittedLayer = latest.current.layer;
  function reset() {
    const center = layerCenters.get(latest.current.layer)!;
    controls.target.copy(center);
    camera.position.copy(center).add(new THREE.Vector3(65, 400, 225));
    targetZoom = null;
    targetAngle = null;
    camera.zoom = 1;
    camera.updateProjectionMatrix();
    controls.update();
    invalidate();
  }
  function resize() {
    if (disposed) return;
    width = Math.max(1, host.clientWidth);
    height = Math.max(1, host.clientHeight);
    dpr = Math.min(devicePixelRatio || 1, mobile ? 1.35 : 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(width, height, false);
    hud.width = Math.round(width * dpr);
    hud.height = Math.round(height * dpr);
    cachedMap.resize(hud.width, hud.height);
    // Fit the projected silhouette, including elevation and current aspect.
    camera.updateMatrixWorld();
    const right = new THREE.Vector3().setFromMatrixColumn(
      camera.matrixWorld,
      0,
    );
    const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
    let halfW = 0,
      halfH = 0;
    const center = layerCenters.get(latest.current.layer)!;
    for (const child of terrain.children) {
      if (child.name !== latest.current.layer) continue;
      const attr = (child as THREE.Mesh).geometry.getAttribute("position");
      for (let i = 0; i < attr.count; i += 4) {
        vec.fromBufferAttribute(attr, i).sub(center);
        halfW = Math.max(halfW, Math.abs(vec.dot(right)));
        halfH = Math.max(halfH, Math.abs(vec.dot(up)));
      }
    }
    const vertical = Math.max(2 * halfH, (2 * halfW * height) / width) * 1.035;
    camera.top = vertical / 2;
    camera.bottom = -camera.top;
    camera.right = (camera.top * width) / height;
    camera.left = -camera.right;
    camera.updateProjectionMatrix();
    invalidate();
  }
  function zoom(factor: number) {
    targetZoom = THREE.MathUtils.clamp(
      (targetZoom ?? camera.zoom) * factor,
      controls.minZoom,
      controls.maxZoom,
    );
    invalidate();
  }
  function rotate(sign: number) {
    targetAngle = THREE.MathUtils.clamp(
      (targetAngle ?? controls.getAzimuthalAngle()) + sign * 0.25,
      controls.minAzimuthAngle,
      controls.maxAzimuthAngle,
    );
    invalidate();
  }
  function key(e: KeyboardEvent) {
    const delta = (span * 0.06) / camera.zoom;
    if (e.key === "+" || e.key === "=") zoom(1.25);
    else if (e.key === "-") zoom(0.8);
    else if (e.key === "Home") {
      reset();
      resize();
    } else if (
      ["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key)
    ) {
      offset.set(
        e.key === "ArrowLeft" ? -delta : e.key === "ArrowRight" ? delta : 0,
        0,
        e.key === "ArrowUp" ? -delta : e.key === "ArrowDown" ? delta : 0,
      );
      controls.target.add(offset);
      camera.position.add(offset);
      controls.update();
      invalidate();
    } else return;
    e.preventDefault();
  }
  let down: { id: number; x: number; y: number } | undefined;
  const pointerDown = (e: PointerEvent) => {
    down = e.isPrimary
      ? { id: e.pointerId, x: e.clientX, y: e.clientY }
      : undefined;
  };
  const pointerUp = (e: PointerEvent) => {
    if (
      !down ||
      down.id !== e.pointerId ||
      Math.hypot(down.x - e.clientX, down.y - e.clientY) > 5
    )
      return;
    const rect = canvas.getBoundingClientRect(),
      x = e.clientX - rect.left,
      y = e.clientY - rect.top;
    let distance = 18,
      selected: string | undefined;
    for (const p of picks) {
      const d = Math.hypot(x - p.x, y - p.y);
      if (d < distance) {
        distance = d;
        selected = p.id;
      }
    }
    if (selected) latest.current.onSelect(selected);
    down = undefined;
  };
  function invalidate() {
    dirty = true;
    if (!raf && !disposed && inView && !document.hidden)
      raf = requestAnimationFrame(draw);
  }
  function draw(now: number) {
    raf = 0;
    if (!inView || document.hidden || disposed) return;
    const state = latest.current,
      { frame, playback, layer } = state;
    if (layer !== fittedLayer) {
      fittedLayer = layer;
      reset();
      resize();
    }
    const tick = playback.displayTick(now);
    const world = playback.displayWorld() ?? frame.world,
      match = world.match!;
    const permitted = new Set(frame.world.agents.map((a) => a.id));
    if (frame.context !== previousContext || tick < previousTick ||
        match.round !== previousRound || world.view !== previousView) {
      actors.reset();
    }
    previousContext = frame.context;
    previousTick = tick;
    previousRound = match.round;
    previousView = world.view;
    if (!dirty && !frame.running) return;
    dirty = false;
    const k = 1 - Math.exp(-Math.min(60, now - lastDraw) / 70);
    lastDraw = now;
    let movingCamera = false;
    if (targetZoom !== null) {
      camera.zoom = THREE.MathUtils.lerp(camera.zoom, targetZoom, k);
      if (Math.abs(camera.zoom - targetZoom) < 0.002) {
        camera.zoom = targetZoom;
        targetZoom = null;
      }
      camera.updateProjectionMatrix();
      movingCamera = true;
    }
    const goalTilt = THREE.MathUtils.degToRad(state.incline);
    if (Math.abs(goalTilt - tilt) > 0.001 || targetAngle !== null) {
      tilt = THREE.MathUtils.lerp(tilt, goalTilt, k);
      controls.minPolarAngle = controls.maxPolarAngle = tilt;
      const angle = controls.getAzimuthalAngle(),
        phi = THREE.MathUtils.lerp(angle, targetAngle ?? angle, k);
      if (targetAngle !== null && Math.abs(phi - targetAngle) < 0.001)
        targetAngle = null;
      offset.setFromSphericalCoords(
        camera.position.distanceTo(controls.target),
        tilt,
        phi,
      );
      camera.position.copy(controls.target).add(offset);
      movingCamera = true;
    }
    if (state.follow && state.selected && playback.has(state.selected)) {
      const p = playback.sample(state.selected, now);
      offset.set(p.x, p.z ?? center.y, p.y).sub(controls.target);
      if (offset.lengthSq() > 0.001) {
        offset.multiplyScalar(k);
        camera.position.add(offset);
        controls.target.add(offset);
        movingCamera = true;
      }
    }
    controls.update();
    camera.updateMatrixWorld();
    host.parentElement!.dataset.zoom = camera.zoom.toFixed(3);
    host.parentElement!.dataset.panX = controls.target.x.toFixed(3);
    terrain.children.forEach((child) => {
      child.visible = child.name === layer;
    });
    terrainMaterial.userData.atlas.value =
      terrainMaterial.userData.textures[layer];
    if (
      state.shadows &&
      (!renderer.shadowMap.enabled || shadowLayer !== layer)
    ) {
      renderer.shadowMap.needsUpdate = true;
      shadowLayer = layer;
    }
    renderer.shadowMap.enabled = state.shadows;
    const scale = (width * camera.zoom) / (camera.right - camera.left);
    const size = Math.max(1, 2.45 / scale);
    const visible = (z?: number) => onLayer(map, layer, z);
    const coachSide = match.clubs.find((c) => c.id === match.coachTeamId)?.side;
    ctx!.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx!.clearRect(0, 0, width, height);
    ctx!.textAlign = "center";
    ctx!.textBaseline = "middle";
    ctx!.font = "bold 14px sans-serif";
    for (const site of terrain.userData.sites as {
      points: [number, number, number][];
    }[]) {
      if (!visible(site.points[0]?.[2])) continue;
      ctx!.beginPath();
      site.points.forEach(([x, y, z], i) => {
        const p = project(x, y, z + 0.2);
        if (i) ctx!.lineTo(p.x, p.y);
        else ctx!.moveTo(p.x, p.y);
      });
      ctx!.closePath();
      ctx!.fillStyle = "#e9a95320";
      ctx!.fill();
      ctx!.strokeStyle = "#ffcc87ae";
      ctx!.lineWidth = 1.3;
      ctx!.setLineDash([5, 4]);
      ctx!.stroke();
      ctx!.setLineDash([]);
    }
    if (camera.zoom > 1.65) {
      ctx!.font = "500 10px sans-serif";
      ctx!.fillStyle = "#f1eee1";
      ctx!.strokeStyle = "#383933";
      ctx!.lineWidth = 2;
      for (const place of terrain.userData.places as {
        name: string;
        point: [number, number, number];
      }[]) {
        if (!visible(place.point[2])) continue;
        const p = project(...place.point);
        ctx!.strokeText(place.name, p.x, p.y);
        ctx!.fillText(place.name, p.x, p.y);
      }
    }
    ctx!.font = "bold 14px sans-serif";
    for (const site of map.zones) {
      if (site.z === undefined || !visible(site.z)) continue;
      const p = project(site.x + site.w / 2, site.y + site.h / 2, site.z + 0.2);
      ctx!.fillStyle = "#483421dc";
      ctx!.fillRect(p.x - 10, p.y - 10, 20, 20);
      ctx!.strokeStyle = "#ffcb80";
      ctx!.strokeRect(p.x - 10, p.y - 10, 20, 20);
      ctx!.fillStyle = "#ffda91";
      ctx!.fillText(site.name, p.x, p.y + 1);
    }
    const labels: ReturnType<typeof drawMarker>[] = [];
    const visibleIds = new Set<string>();
    let carrier, selectedPose;
    actors.begin();
    picks = [];
    for (const agent of world.agents) {
      if (!permitted.has(agent.id)) continue;
      const pose = playback.has(agent.id)
        ? playback.sample(agent.id, now)
        : agent;
      if (pose.z === undefined || !visible(pose.z)) continue;
      const own = agent.team === coachSide;
      visibleIds.add(agent.id);
      actors.add(agent, pose, tick, match, own, size);
      if (agent.id === match.bomb?.carrier) carrier = pose;
      if (agent.id === state.selected) selectedPose = pose;
      const p = project(pose.x, pose.y, pose.z + 2.6 * size);
      picks.push({ id: agent.id, ...p });
      const label = drawMarker(
        ctx!,
        project,
        agent,
        pose,
        own,
        agent.id === state.selected,
        size,
        scale,
        tick,
      );
      if (state.showNames || label.selected) labels.push(label);
    }
    const focus: THREE.Vector3 = terrainMaterial.userData.focus;
    const field = terrainMaterial.userData.atlas.value.image;
    if (selectedPose?.z !== undefined) {
      const ix = Math.floor((selectedPose.x / map.width) * field.width),
        iy = Math.floor((selectedPose.y / map.height) * field.height);
      const n = (iy * field.width + ix) * 4;
      const roof = (field.data[n] + 256 * field.data[n + 1] - 32768) / 12;
      if (roof > selectedPose.z + 4) {
        focus.set(
          Math.round(selectedPose.x / 2) * 2,
          selectedPose.z,
          Math.round(selectedPose.y / 2) * 2,
        );
      } else focus.set(0, -10000, 0);
    } else focus.set(0, -10000, 0);
    actors.end(visibleIds);
    drawOverlay(
      ctx!,
      match,
      tick,
      project,
      visible,
      scale,
      state.showGrenades,
      carrier,
      state.audit,
      selectedPose,
    );
    drawLabels(ctx!, labels, width, height);
    cachedMap.render(
      renderer,
      scene,
      camera,
      terrain,
      actors.root,
      [layer, state.shadows, focus.x, focus.y, focus.z].join("/"),
    );
    if (frame.running || movingCamera) invalidate();
  }
  const lost = (event: Event) => {
    event.preventDefault();
    latest.current.onFailure("Потерян контекст WebGL. Открыт радар 2D.");
  };
  const resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(host);
  const visibility = new IntersectionObserver((entries) => {
    inView = entries[0].isIntersecting;
    if (inView) invalidate();
  });
  visibility.observe(host);
  controls.addEventListener("change", invalidate);
  host.addEventListener("keydown", key);
  canvas.addEventListener("pointerdown", pointerDown);
  canvas.addEventListener("pointerup", pointerUp);
  canvas.addEventListener("webglcontextlost", lost);
  document.addEventListener("visibilitychange", invalidate);
  function destroy() {
    if (disposed) return;
    disposed = true;
    cancelAnimationFrame(raf);
    controls.removeEventListener("change", invalidate);
    // r180 binds these on the root at connect/key-down time. dispose() looks
    // up the root again and can also miss keyup if Ctrl is still held.
    const keys = controls as OrbitControls & {
      _interceptControlDown: EventListener;
      _interceptControlUp: EventListener;
    };
    controlsRoot.removeEventListener(
      "keydown",
      keys._interceptControlDown,
      true,
    );
    controlsRoot.removeEventListener("keyup", keys._interceptControlUp, true);
    controls.dispose();
    resizeObserver.disconnect();
    visibility.disconnect();
    host.removeEventListener("keydown", key);
    canvas.removeEventListener("pointerdown", pointerDown);
    canvas.removeEventListener("pointerup", pointerUp);
    canvas.removeEventListener("webglcontextlost", lost);
    document.removeEventListener("visibilitychange", invalidate);
    cachedMap.dispose();
    actors.dispose();
    freeTerrain();
    sun.shadow.dispose();
    renderer.dispose();
    renderer.forceContextLoss();
    canvas.remove();
    hud.remove();
  }
  try {
    reset();
    resize();
  } catch (error) {
    destroy();
    throw error;
  }
  return {
    zoom,
    rotate,
    reset: () => {
      reset();
      resize();
    },
    invalidate,
    destroy,
  };
}
