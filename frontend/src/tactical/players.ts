import * as THREE from "three";
import type { Agent } from "../Radar";
import type { Pose } from "../playback";
import type { MatchView } from "../MatchCenter";

// Each body part is instanced across the two fives. Local +X is the aim direction.
export class Players {
  readonly root = new THREE.Group();
  private block = new THREE.BoxGeometry(1, 1, 1);
  private helmet = new THREE.IcosahedronGeometry(0.54, 1);
  private material = new THREE.MeshStandardMaterial({
    roughness: 0.88,
    flatShading: true,
  });
  private parts = [
    this.block,
    this.block,
    this.block,
    this.block,
    this.helmet,
    this.block,
    this.block,
  ].map((geometry) => {
    const mesh = new THREE.InstancedMesh(geometry, this.material, 10);
    mesh.receiveShadow = true;
    mesh.frustumCulled = false;
    mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    this.root.add(mesh);
    return mesh;
  });
  private local = new THREE.Object3D();
  private world = new THREE.Object3D();
  private matrix = new THREE.Matrix4();
  private color = new THREE.Color();
  private positions = new Map<
    string,
    {
      x: number;
      y: number;
      stride: number;
      weapon?: string;
      swap: number;
      death?: number;
    }
  >();
  private slot = 0;
  begin() {
    this.slot = 0;
  }
  add(
    a: Agent,
    p: Pose,
    tick: number,
    m: MatchView,
    friendly: boolean,
    size: number,
  ) {
    if (this.slot >= 10 || p.z === undefined) return;
    const motion = p.motionV1;
    const equipped = motion?.equipped ?? a.weapon;
    let last = this.positions.get(a.id);
    if (!last) {
      last = { x: p.x, y: p.y, stride: 0, weapon: equipped, swap: -100 };
      this.positions.set(a.id, last);
    }
    const moved = Math.hypot(p.x - last.x, p.y - last.y);
    const strideRate = motion?.mode === "run" ? 1.6 : 2;
    if (motion?.mode !== "idle") last.stride += Math.min(moved, 4) * strideRate;
    last.x = p.x;
    last.y = p.y;
    if (last.weapon !== equipped) {
      last.swap = tick;
      last.weapon = equipped;
    }
    // A buffered position can still blend after the confirmed agent has stopped.
    const amplitude = motion
      ? motion.mode === "idle" ? 0 : Math.min(1, motion.speed / 250) * 0.55
      : 0.36;
    const walk = moved > 0.001 ? Math.sin(last.stride) * amplitude : 0;
    const shot = a.poseV1?.lastShot;
    const recoil =
      shot !== undefined && shot >= 0 && tick >= shot
        ? Math.max(0, 1 - (tick - shot) / 1.5)
        : 0;
    const reload = a.poseV1 && a.poseV1.reloadUntil > tick;
    const tossing = m.effects.some(
      (f) => f.player === a.id && tick >= f.start && tick < f.start + 2,
    );
    const working =
      m.action?.player === a.id &&
      tick >= m.action.start &&
      tick < m.action.end;
    const dead = a.alive === false;
    if (dead && last.death === undefined) last.death = tick;
    if (!dead) last.death = undefined;
    const fall = dead
      ? Math.min(1, Math.max(0, (tick - last.death! + 1) / 3))
      : 0;
    this.world.position.set(p.x, p.z + 0.15, p.y);
    this.world.rotation.set(0, -p.heading, (fall * Math.PI) / 2, "YXZ");
    this.world.scale.setScalar(size);
    this.world.updateMatrix();
    const part = (
      index: number,
      color: number,
      x: number,
      h: number,
      y: number,
      l: number,
      t: number,
      w: number,
      angle = 0,
    ) => {
      this.local.position.set(x, h, y);
      this.local.scale.set(l, t, w);
      this.local.rotation.set(0, 0, angle);
      this.local.updateMatrix();
      const mesh = this.parts[index];
      mesh.setMatrixAt(
        this.slot,
        this.matrix.multiplyMatrices(this.world.matrix, this.local.matrix),
      );
      mesh.setColorAt(this.slot, this.color.setHex(color));
    };
    const cloth = friendly ? 0x97be69 : 0xe59a57;
    const height = working || motion?.mode === "crouch" ? 0.63 : 1;
    part(0, 0x293137, 0, 0.92 * height, -0.47, 0.76, 1.9 * height, 0.7, walk);
    part(1, 0x293137, 0, 0.92 * height, 0.47, 0.76, 1.9 * height, 0.7, -walk);
    part(2, cloth, 0, 2.95 * height, 0, 1.4, 2.2, 2);
    part(3, 0x343e3e, -0.55, 3.2 * height, 0, 0.6, 1.5, 1.6);
    part(
      4,
      a.team === "CT" ? 0x55666a : 0xc39c7c,
      0.12,
      4.7 * height,
      0,
      1.52,
      1.52,
      1.52,
    );
    part(
      5,
      cloth,
      0.75,
      3.15 * height,
      0.64,
      1.45,
      0.64,
      0.65,
      tossing ? 0.95 : working ? -0.6 : 0,
    );
    const pistol = ["USP", "Glock", "Desert Eagle"].includes(equipped ?? "");
    const knife = equipped === "Knife";
    part(
      6,
      knife ? 0xa1acb2 : 0x252b30,
      (motion?.scoped ? 1.28 : 1.55) - recoil * 0.48,
      (motion?.scoped ? 3.75 : 3.22) * height,
      0.53,
      equipped ? (knife ? 1.12 : pistol ? 1.4 : 2.9) : 0,
      knife ? 0.22 : 0.46,
      knife ? 0.12 : 0.38,
      reload || tick - last.swap < 2 ? -0.6 : tossing ? 0.9 : recoil * 0.18,
    );
    this.slot++;
  }
  end(active: Set<string>) {
    for (const id of this.positions.keys())
      if (!active.has(id)) this.positions.delete(id);
    for (const mesh of this.parts) {
      mesh.count = this.slot;
      mesh.instanceMatrix.needsUpdate = true;
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
  }
  reset() {
    this.positions.clear();
  }
  dispose() {
    this.parts.forEach((mesh) => mesh.dispose());
    this.block.dispose();
    this.helmet.dispose();
    this.material.dispose();
  }
}
