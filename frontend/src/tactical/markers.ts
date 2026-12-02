import type { Agent } from "../Radar";
import type { Pose } from "../playback";
import type { Project } from "./overlay";

type Label = {
  x: number;
  y: number;
  name: string;
  color: string;
  selected: boolean;
  hp?: number;
  weapon?: string;
};
export function drawMarker(
  ctx: CanvasRenderingContext2D,
  project: Project,
  agent: Agent,
  p: Pose,
  own: boolean,
  selected: boolean,
  size: number,
  scale: number,
  tick: number,
): Label {
  const pos = project(p.x, p.y, p.z! + 2.6 * size);
  const ahead = project(
    p.x + Math.cos(p.heading),
    p.y + Math.sin(p.heading),
    p.z! + 2.6 * size,
  );
  const heading = Math.atan2(ahead.y - pos.y, ahead.x - pos.x),
    color = own ? "#caef95" : "#ffad72";
  const r = Math.min(19, Math.max(selected ? 8 : 6, size * scale * 1.65));
  ctx.save();
  ctx.translate(pos.x, pos.y);
  ctx.rotate(heading);
  ctx.strokeStyle = "#171b20";
  ctx.lineWidth = 2;
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(r + 6, 0);
  ctx.lineTo(r - 1, -3);
  ctx.lineTo(r - 1, 3);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.rotate(-heading);
  ctx.beginPath();
  if (agent.team === "CT") ctx.arc(0, 0, r, 0, Math.PI * 2);
  else {
    ctx.moveTo(0, -r);
    ctx.lineTo(r, 0);
    ctx.lineTo(0, r);
    ctx.lineTo(-r, 0);
    ctx.closePath();
  }
  ctx.strokeStyle = color;
  ctx.lineWidth = selected ? 2 : 1.2;
  ctx.stroke();
  if (agent.flashLevel && agent.flashLevel > 0.01) {
    ctx.strokeStyle =
      "rgba(255,255,255," + Math.max(0.35, agent.flashLevel) + ")";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.arc(
      0,
      0,
      r + 3,
      -Math.PI / 2,
      -Math.PI / 2 + Math.PI * 2 * Math.min(1, agent.flashLevel),
    );
    ctx.stroke();
  }
  const shot = agent.poseV1?.lastShot;
  if (shot !== undefined && shot >= 0 && tick >= shot && tick < shot + 1.5) {
    ctx.rotate(heading);
    ctx.fillStyle = "#ffedbd";
    ctx.beginPath();
    ctx.moveTo(r, 0);
    ctx.lineTo(r + 3, -2.5);
    ctx.lineTo(r + 10, 0);
    ctx.lineTo(r + 3, 2.5);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
  return {
    ...pos,
    name: agent.name,
    color,
    selected,
    hp: agent.hp,
    weapon: p.motionV1?.equipped ?? agent.weapon,
  };
}

export function drawLabels(
  ctx: CanvasRenderingContext2D,
  labels: Label[],
  width: number,
  height: number,
) {
  const occupied: { x: number; y: number; w: number; h: number }[] = [];
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  labels.sort((a, b) => Number(b.selected) - Number(a.selected));
  for (const l of labels) {
    if (l.x < 0 || l.y < 0 || l.x > width || l.y > height) continue;
    ctx.font = "600 11px sans-serif";
    const showWeapon = l.weapon && (l.selected || width > 650);
    const w = Math.min(
      width,
      Math.max(
        ctx.measureText(l.name).width,
        showWeapon ? ctx.measureText(l.weapon!).width : 0,
      ) + 12,
    );
    const h = showWeapon ? 28 : 16;
    let box;
    // Search above and below the marker first, then to either side. A leader
    // connects displaced labels in a group back to their actual screen positions.
    for (let n = 0; n < 12 && !box; n++) {
      for (const dx of [0, -w - 3, w + 3]) {
        const x = Math.max(w / 2, Math.min(width - w / 2, l.x + dx));
        const y =
          l.y + (n % 2 ? 1 : -1) * (12 + h / 2 + Math.floor(n / 2) * (h + 3));
        if (y < h / 2 || y > height - h / 2) continue;
        if (
          occupied.every(
            (o) =>
              Math.abs(y - o.y) > (h + o.h) / 2 + 1 ||
              Math.abs(x - o.x) > (w + o.w) / 2 + 2,
          )
        ) {
          box = { x, y, w, h };
          break;
        }
      }
    }
    if (!box) continue;
    occupied.push(box);
    const { x, y } = box,
      top = y - h / 2;
    ctx.strokeStyle = l.color;
    ctx.globalAlpha = 0.6;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(l.x, l.y);
    ctx.lineTo(x, y);
    ctx.stroke();
    ctx.globalAlpha = 1;
    ctx.fillStyle = "#15191ef0";
    ctx.fillRect(x - w / 2, top, w, h);
    ctx.fillStyle = l.color;
    ctx.fillText(l.name, x, top + 7);
    if (l.hp !== undefined) {
      ctx.fillStyle = "#4b5255";
      ctx.fillRect(x - w / 2, top + h - 2, w, 2);
      ctx.fillStyle = l.color;
      ctx.fillRect(
        x - w / 2,
        top + h - 2,
        w * Math.max(0, Math.min(1, l.hp / 100)),
        2,
      );
    }
    if (showWeapon && l.weapon) {
      ctx.fillStyle = "#e1e3df";
      ctx.font = "9px monospace";
      ctx.fillText(l.weapon, x, top + 20);
    }
  }
}
