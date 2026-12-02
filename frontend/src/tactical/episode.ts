import type { Frame } from "../session";
import type { Pose, PresentationClock } from "../playback";
import type { TacticalAudit, AuditPoint } from "./TacticalView";

export type Evidence = TacticalAudit & {
  navArea: number;
  visible: string[];
  decision: Record<string, unknown> | null;
  knowledge: Record<string, unknown>;
  group: Record<string, unknown> | null;
  order: Record<string, unknown>;
  refusal?: unknown;
};
export type Clip = {
  format: string;
  map: string;
  build: number;
  seed: number;
  rules: string;
  fixture?: { careerId: string; fixtureId: string };
  nav?: Record<number, AuditPoint[]>;
  frames: { world: Frame["world"]; audit?: Record<string, Evidence> }[];
};

export class EpisodeClock implements PresentationClock {
  private present?: Frame["world"];
  private next?: Frame["world"];
  private since = 0;
  private speed = 0;
  private tracks = new Map<string, Pose[]>();
  set(
    a: Frame["world"],
    b: Frame["world"] | undefined,
    rate: number,
    since = performance.now(),
  ) {
    this.present = a;
    this.next = b;
    this.speed = rate;
    this.since = since;
    this.tracks.clear();
    const span = b ? b.tick - a.tick : 0;
    const same =
      b &&
      b.map.id === a.map.id &&
      b.map.version === a.map.version &&
      b.view === a.view &&
      b.match?.round === a.match?.round;
    for (const agent of a.agents) {
      const poses: Pose[] = [agent];
      const end =
        same &&
        b.agents.find((it) => it.id === agent.id && it.alive === agent.alive);
      const motion = b?.motion,
        samples = motion?.tracks[agent.id];
      if (
        end &&
        span > 0 &&
        (span === 1 ||
          (motion?.startTick === a.tick && samples?.length === span))
      ) {
        for (let i = 1; i < span; i++) {
          const [x, y, heading, z] = samples![i];
          poses.push({ x, y, z, heading, motionV1: motion?.statesV1?.[agent.id]?.[i] });
        }
        poses.push(end);
      }
      this.tracks.set(agent.id, poses);
    }
  }
  displayTick(now: number) {
    const t = this.present?.tick ?? 0;
    return Math.min(
      this.next?.tick ?? t,
      t + (Math.max(0, now - this.since) * this.speed) / 100,
    );
  }
  displayWorld() {
    return this.present;
  }
  has(id: string) {
    return this.tracks.has(id);
  }
  sample(id: string, now: number): Pose {
    const keys = this.tracks.get(id)!;
    const t = Math.min(
        keys.length - 1,
        this.displayTick(now) - (this.present?.tick ?? 0),
      ),
      i = Math.floor(t);
    const a = keys[i],
      b = keys[i + 1];
    if (!b) return a;
    const k = t - i;
    return {
      motionV1: a.motionV1,
      x: a.x + (b.x - a.x) * k,
      y: a.y + (b.y - a.y) * k,
      z: a.z === undefined || b.z === undefined ? a.z : a.z + (b.z - a.z) * k,
      heading:
        a.heading +
        k *
          Math.atan2(
            Math.sin(b.heading - a.heading),
            Math.cos(b.heading - a.heading),
          ),
    };
  }
}
export function saveEpisode(clip: Clip) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(clip)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = clip.map + "-" + clip.frames[0].world.tick + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
