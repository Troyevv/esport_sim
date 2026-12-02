import { useEffect, useMemo, useReducer } from "react";
import type { Frame } from "../session";
import type { Clip } from "./episode";

// Keep a single observer's in-memory recording when a connection or panel remounts.
// Changing the observer, match or map drops both buffers, including any full-view frames.
type Recording = { scope: string; active?: Clip; saved?: Clip };
let current: Recording | undefined;

export function useEpisode(frame: Frame) {
  const world = frame.world;
  const scope = JSON.stringify([
    frame.context,
    world.observerClub ? ["club", world.observerClub] : world.view,
    world.map.id,
    world.map.version,
  ]);
  const session = useMemo(() => {
    if (current?.scope !== scope) current = { scope };
    return current;
  }, [scope]);
  const [, refresh] = useReducer((n: number) => n + 1, 0);
  function finish() {
    if (!session.active) return;
    session.saved = session.active;
    session.active = undefined;
    refresh();
  }
  function begin() {
    session.active = {
      format: "esport-tactical-episode.1",
      map: world.map.id,
      build: Number(world.map.version),
      seed: world.seed,
      rules: world.match!.rules,
      ...(frame.careerId && frame.fixtureId
        ? { fixture: { careerId: frame.careerId, fixtureId: frame.fixtureId } }
        : {}),
      frames: [{ world }],
    };
    refresh();
  }
  useEffect(() => {
    if (!session.active) return;
    const frames = session.active.frames;
    const previous = frames[frames.length - 1].world;
    const duration = world.tick - frames[0].world.tick;
    if (world.tick < previous.tick || duration > 1800) {
      finish();
      return;
    }
    if (world.tick > previous.tick) frames.push({ world });
    if (duration === 1800 || world.match?.phase === "finished") finish();
  }, [world, session]);
  return { recording: !!session.active, saved: session.saved, begin, finish };
}
