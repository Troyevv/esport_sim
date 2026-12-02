import * as THREE from "three";
import type { RadarMap } from "../Radar";

type Chunk = {
  layer: string;
  offset: number;
  vertices: number;
  indices: number;
};
type Site = { name: string; points: [number, number, number][] };
type Place = { name: string; point: [number, number, number] };
const architecture: Record<string, [string, string, string]> = {
  de_ancient: ["#92917c", "#b3b193", "#6d796c"],
  de_anubis: ["#c2aa81", "#d6bd93", "#798d8a"],
  de_cache: ["#91998e", "#b1b8aa", "#788878"],
  de_dust2: ["#c3ab85", "#dcc49b", "#8c938f"],
  de_inferno: ["#afa394", "#c8b49d", "#84877b"],
  de_mirage: ["#bcaa8b", "#d8bc92", "#70848a"],
  de_nuke: ["#a5aeb1", "#c5c7bb", "#678c9f"],
  de_train: ["#979b92", "#afa89c", "#71887d"],
  de_vertigo: ["#a8a99e", "#c1beb2", "#7c92a0"],
};
type Header = {
  lod: string;
  format: number;
  map: string;
  build: number;
  palette: string[];
  sites?: Site[];
  places?: Place[];
  chunks: Chunk[];
  atlas: Record<string, { size: number; offset: number }>;
};

export async function readMap(
  map: RadarMap,
  mobile: boolean,
  signal: AbortSignal,
  local?: Blob,
) {
  const url = `/api/maps/${encodeURIComponent(map.id)}/tactical/${map.version}/v1/${mobile ? "mobile" : "normal"}.mesh.gz`;
  const endpoint = new URL(
    url,
    import.meta.env.VITE_SERVER_URL || location.href,
  );
  let response = local
    ? new Response(local)
    : await fetch(endpoint, { signal, credentials: "include" });
  while (response.status === 202) {
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(() => {
        signal.removeEventListener("abort", stop);
        resolve();
      }, 1000);
      function stop() {
        clearTimeout(timer);
        reject(signal.reason);
      }
      signal.addEventListener("abort", stop, { once: true });
      if (signal.aborted) stop();
    });
    response = await fetch(endpoint, { signal, credentials: "include" });
  }
  if (!response.ok || !response.body)
    throw new Error("Пакет карты отсутствует");
  const unpacked = response.body.pipeThrough(new DecompressionStream("gzip"));
  const buffer = await new Response(unpacked).arrayBuffer();
  const length = new DataView(buffer).getUint32(0, true);
  const header: Header = JSON.parse(
    new TextDecoder().decode(new Uint8Array(buffer, 4, length)),
  );
  if (
    header.format !== 1 ||
    header.map !== map.id ||
    header.build !== map.version ||
    header.lod !== (mobile ? "mobile" : "normal") ||
    !header.chunks.some((chunk) => chunk.layer === "default") ||
    (map.layers?.lower &&
      !header.chunks.some((chunk) => chunk.layer === "lower")) ||
    !header.chunks.length
  )
    throw new Error("Пакет карты несовместим с матчем");
  const tones = architecture[map.id];
  if (tones) {
    header.palette[0] = tones[0];
    header.palette[1] = tones[1];
    header.palette[4] = tones[2];
  }
  const colors = header.palette.map((hex) => new THREE.Color(hex));
  // Validate all ranges before allocating any GPU geometry.
  for (const c of header.chunks) {
    if (
      ![c.offset, c.vertices, c.indices].every(
        (n) => Number.isSafeInteger(n) && n >= 0,
      ) ||
      c.offset % 4 ||
      c.indices % 3 ||
      4 + length + c.offset + c.vertices * 8 + c.indices * 4 > buffer.byteLength
    )
      throw new Error("Повреждён пакет карты");
  }
  for (const atlas of Object.values(header.atlas)) {
    if (
      !Number.isSafeInteger(atlas.size) ||
      atlas.size <= 0 ||
      !Number.isSafeInteger(atlas.offset) ||
      atlas.offset < 0 ||
      4 + length + atlas.offset + atlas.size ** 2 * 4 > buffer.byteLength
    )
      throw new Error("Повреждён атлас карты");
  }
  const material = new THREE.MeshStandardMaterial({
    vertexColors: true,
    flatShading: true,
    side: THREE.DoubleSide,
    roughness: 1,
  });
  // World-space joint lines retain scale as the camera moves. Derivatives fade
  // the pattern at a distance; the source surface color remains visible.
  const textures: Record<string, THREE.DataTexture> = {};
  for (const [layer, a] of Object.entries(header.atlas)) {
    const bytes = new Uint8Array(
      buffer,
      4 + length + a.offset,
      a.size * a.size * 4,
    );
    const tex = new THREE.DataTexture(bytes, a.size, a.size);
    tex.magFilter = tex.minFilter = THREE.LinearFilter;
    tex.needsUpdate = true;
    textures[layer] = tex;
  }
  const floorAtlas = { value: textures.default };
  material.userData.atlas = floorAtlas;
  material.userData.textures = textures;
  material.addEventListener("dispose", () =>
    Object.values(textures).forEach((t) => t.dispose()),
  );
  const focus = new THREE.Vector3(0, -10000, 0);
  material.userData.focus = focus;
  material.onBeforeCompile = (shader) => {
    shader.uniforms.paving = { value: colors[0] };
    shader.uniforms.floorAtlas = floorAtlas;
    shader.uniforms.mapSpan = {
      value: new THREE.Vector2(map.width, map.height),
    };
    shader.uniforms.cutawayFocus = { value: focus };
    shader.vertexShader =
      "varying vec3 tacticalPosition;\n" +
      shader.vertexShader.replace(
        "#include <begin_vertex>",
        "#include <begin_vertex>\n tacticalPosition = position;",
      );
    shader.fragmentShader =
      "varying vec3 tacticalPosition; uniform vec3 cutawayFocus; uniform sampler2D floorAtlas; uniform vec3 paving; uniform vec2 mapSpan;\n" +
      shader.fragmentShader.replace(
        "#include <color_fragment>",
        `#include <color_fragment>
        vec3 p = tacticalPosition;
        if (p.y > cutawayFocus.y + 4.0 && distance(p.xz,cutawayFocus.xz) < 6.0) discard;
        vec3 n = abs(normalize(cross(dFdx(p),dFdy(p))));
        vec4 nav = texture2D(floorAtlas, p.xz / mapSpan);
        float ground = (255.0*nav.r + 65280.0*nav.g - 32768.0)/12.0;
        float rise = p.y-ground;
        float interior = smoothstep(0.39,0.54,nav.b);
        float floorMask = interior*(1.0-smoothstep(0.5,1.8,abs(rise)))*smoothstep(0.65,0.95,n.y);
        float trim = smoothstep(0.29,0.48,nav.b);
        if(nav.a < 0.02 && nav.b < 0.20) discard;
        diffuseColor.rgb = mix(diffuseColor.rgb, paving*(0.78+nav.a*0.8), floorMask*0.82);
        diffuseColor.rgb *= mix(0.76,1.0,trim);
        diffuseColor.rgb *= mix(0.73,1.0,smoothstep(0.0,2.4,rise)+(1.0-smoothstep(0.0,2.4,rise))*n.y);
        vec2 uv = n.y > 0.65 ? p.xz : vec2(n.x > n.z ? p.z : p.x, p.y);
        vec2 cell = uv / vec2(5.5, 3.2);
        cell.x += 0.5 * mod(floor(cell.y), 2.0);
        vec2 edge = abs(fract(cell + 0.5) - 0.5);
        vec2 px = max(fwidth(cell), vec2(0.001));
        float joint = min(edge.x / px.x, edge.y / px.y);
        float fade = 1.0 - smoothstep(0.08, 0.38, max(px.x, px.y));
        diffuseColor.rgb *= 1.0 - 0.16 * (1.0-smoothstep(0.15,0.9,joint)) * fade;
      `,
      );
  };
  const group = new THREE.Group();
  group.userData.sites = header.sites ?? [];
  group.userData.places = header.places ?? [];
  try {
    for (const c of header.chunks) {
      const offset = 4 + length + c.offset;
      const packed = new Int16Array(buffer, offset, c.vertices * 4);
      const positions = new Float32Array(c.vertices * 3),
        rgb = new Float32Array(c.vertices * 3);
      for (let i = 0; i < c.vertices; i++) {
        for (let k = 0; k < 3; k++)
          positions[3 * i + k] = packed[4 * i + k] / 12;
        colors[packed[4 * i + 3]].toArray(rgb, 3 * i);
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute(
        "position",
        new THREE.BufferAttribute(positions, 3),
      );
      geometry.setAttribute("color", new THREE.BufferAttribute(rgb, 3));
      geometry.setIndex(
        new THREE.BufferAttribute(
          new Uint32Array(buffer, offset + c.vertices * 8, c.indices),
          1,
        ),
      );
      geometry.computeVertexNormals();
      geometry.computeBoundingSphere();
      const mesh = new THREE.Mesh(geometry, material);
      mesh.name = c.layer;
      mesh.receiveShadow = mesh.castShadow = true;
      group.add(mesh);
    }
    return group;
  } catch (reason) {
    group.children.forEach((child) => (child as THREE.Mesh).geometry.dispose());
    material.dispose();
    throw reason;
  }
}
