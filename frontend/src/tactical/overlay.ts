import type { MatchView } from "../MatchCenter";
import type { TacticalAudit } from "./TacticalView";
type Point = { x: number; y: number; z?: number };
export type Project = (
  x: number,
  y: number,
  z: number,
) => { x: number; y: number };

export function drawOverlay(
  ctx: CanvasRenderingContext2D,
  m: MatchView,
  tick: number,
  project: Project,
  visible: (z?: number) => boolean,
  scale: number,
  grenades: boolean,
  carrier: Point | undefined,
  audit?: TacticalAudit,
  actor?: Point,
) {
  function line(a: Point, b: Point, color: string, width: number, lift = 0) {
    if (a.z === undefined || b.z === undefined || !visible(a.z)) return;
    const start = project(a.x, a.y, a.z + lift),
      end = project(b.x, b.y, b.z + lift);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(start.x, start.y);
    ctx.lineTo(end.x, end.y);
    ctx.stroke();
  }
  function disk(
    x: number,
    y: number,
    z: number | undefined,
    r: number,
    color: string,
    outline = false,
  ) {
    if (z === undefined || !visible(z)) return;
    const p = project(x, y, z);
    ctx.beginPath();
    ctx.ellipse(
      p.x,
      p.y,
      Math.max(1, r * scale),
      Math.max(1, r * scale * 0.86),
      0,
      0,
      2 * Math.PI,
    );
    if (outline) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.stroke();
    } else {
      ctx.fillStyle = color;
      ctx.fill();
    }
  }
  if (grenades)
    for (const f of m.effects) {
      if (tick < f.start || tick >= f.end + 3) continue;
      if (tick < f.land) {
        const path = f.trajectory;
        if (!path?.length) continue;
        const pos = tick - f.start,
          i = Math.min(Math.floor(pos), path.length - 1);
        const a = path[i],
          b = path[Math.min(i + 1, path.length - 1)],
          t = pos % 1;
        const x = a[0] + (b[0] - a[0]) * t,
          y = a[1] + (b[1] - a[1]) * t,
          z = a[2] + (b[2] - a[2]) * t;
        if (!visible(z)) continue;
        for (let j = Math.max(1, i - 3); j <= i; j++) {
          const [ax, ay, az] = path[j - 1],
            [bx, by, bz] = path[j];
          line(
            { x: ax, y: ay, z: az },
            { x: bx, y: by, z: bz },
            "#e8c66daa",
            1.3,
          );
        }
        disk(x, y, z, 1.3, "#ffe483");
      } else if (f.burstTick !== undefined && tick >= f.burstTick) {
        if (f.volume && tick < f.end)
          for (const [x, y, z, r] of f.volume) {
            if (!visible(z) || r <= 0) continue;
            const p = project(x, y, z),
              radius = Math.max(1, r * scale),
              smoke = f.kind === "Дым";
            const glow = ctx.createRadialGradient(
              p.x,
              p.y,
              0,
              p.x,
              p.y,
              radius,
            );
            glow.addColorStop(0, smoke ? "#e1e6e5aa" : "#ffdc87dd");
            glow.addColorStop(0.55, smoke ? "#afbcbdaa" : "#f48b44bb");
            glow.addColorStop(1, smoke ? "#84909622" : "#dc572821");
            ctx.fillStyle = glow;
            ctx.beginPath();
            ctx.ellipse(p.x, p.y, radius, radius * 0.86, 0, 0, Math.PI * 2);
            ctx.fill();
          }
        const age = tick - f.burstTick;
        if (age < 4)
          disk(
            f.x,
            f.y,
            f.z,
            2 + 1.6 * age,
            f.kind === "Свет" ? "white" : "#ffba65",
            true,
          );
      }
    }
  for (const s of m.shots)
    if (tick >= s.tick && tick < s.tick + 3)
      line(s, { x: s.tx, y: s.ty, z: s.tz }, "#ffe29b", 1.5, 4.5);
  for (const gun of m.groundWeapons) {
    if (gun.z === undefined || !visible(gun.z)) continue;
    const p = project(gun.x, gun.y, gun.z + 0.2);
    ctx.fillStyle = "#d4e0df";
    ctx.fillRect(p.x - 4, p.y - 1, 8, 2);
    ctx.fillRect(p.x - 2, p.y + 1, 2, 2);
    if (scale > 3) {
      ctx.textAlign = "center";
      ctx.font = "9px sans-serif";
      ctx.fillText(gun.weapon, p.x, p.y + 8);
    }
  }
  const bomb = carrier ?? m.bomb;
  if (bomb?.z !== undefined && visible(bomb.z)) {
    const p = project(bomb.x, bomb.y, bomb.z + 2);
    ctx.fillStyle = "#f2ba62";
    ctx.fillRect(p.x - 8, p.y - 6, 16, 12);
    ctx.fillStyle = "#252821";
    ctx.font = "bold 9px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("C4", p.x, p.y + 3);
    if (m.action && tick >= m.action.start && tick < m.action.end) {
      const fraction =
        (tick - m.action.start) / Math.max(1, m.action.end - m.action.start);
      ctx.beginPath();
      ctx.arc(
        p.x,
        p.y,
        12,
        -Math.PI / 2,
        -Math.PI / 2 + fraction * 2 * Math.PI,
      );
      ctx.strokeStyle = m.action.kind === "defuse" ? "#a4e7d2" : "#ffd08d";
      ctx.lineWidth = 2;
      ctx.stroke();
    }
    if (
      m.resolution?.kind === "explode" &&
      tick >= m.resolution.tick &&
      tick - m.resolution.tick < 10
    )
      disk(
        bomb.x,
        bomb.y,
        bomb.z,
        2 + (tick - m.resolution.tick) * 4,
        "#ff9955",
        true,
      );
  }
  if (audit && actor) {
    if (actor.z !== undefined && audit.rays?.length) {
      const eye = project(actor.x, actor.y, actor.z + 64 / 12);
      ctx.beginPath();
      ctx.moveTo(eye.x, eye.y);
      for (const ray of audit.rays) {
        const p = project(...ray.point);
        ctx.lineTo(p.x, p.y);
      }
      ctx.closePath();
      ctx.fillStyle = "#a5d9ec24";
      ctx.fill();
      for (const ray of audit.rays)
        if (ray.material) disk(...ray.point, 0.5, "#f8bc79");
    }
    if (audit.nav?.length) {
      let [x, y, z] = audit.nav[audit.nav.length - 1];
      for (const p of audit.nav) {
        line({ x, y, z }, { x: p[0], y: p[1], z: p[2] }, "#aad789", 1);
        [x, y, z] = p;
      }
    }
    let last = actor;
    for (const [x, y, z] of audit.path ?? []) {
      line(last, { x, y, z }, "#68cff9", 2);
      last = { x, y, z };
    }
    for (const c of audit.contacts ?? [])
      line(actor, { x: c[0], y: c[1], z: c[2] }, "#ffae79", 1);
    if (audit.goal) disk(...audit.goal, 2, "#ffcf65", true);
    if (audit.cover) disk(...audit.cover, 2, "#8edba8", true);
  }
}
