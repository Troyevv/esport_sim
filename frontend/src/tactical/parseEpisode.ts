import type { Clip } from "./episode";

type Check = (value: unknown) => boolean;
type Fields = Record<string, Check>;
const object = (v: unknown): v is Record<string, unknown> =>
  v !== null && typeof v === "object" && !Array.isArray(v);
const string: Check = (v) => typeof v === "string";
const number: Check = (v) => typeof v === "number" && Number.isFinite(v);
const tick: Check = (v) => Number.isSafeInteger(v) && Number(v) >= 0;
const positive: Check = (v) => number(v) && Number(v) > 0;
const bool: Check = (v) => typeof v === "boolean";
const side: Check = (v) => v === "CT" || v === "T";
const optional =
  (test: Check): Check =>
  (v) =>
    v === undefined || test(v);
const nullable =
  (test: Check): Check =>
  (v) =>
    v === null || test(v);
const list =
  (test: Check): Check =>
  (v) =>
    Array.isArray(v) && v.every(test);
const values =
  (test: Check): Check =>
  (v) =>
    object(v) && Object.values(v).every(test);
const shape =
  (fields: Fields): Check =>
  (v) =>
    object(v) && Object.entries(fields).every(([key, test]) => test(v[key]));
const vector =
  (size: number): Check =>
  (v) =>
    Array.isArray(v) && v.length === size && v.every(number);
const xyz = vector(3);
const position = { x: number, y: number, z: optional(number) };
const rect = { ...position, w: number, h: number };
const map = shape({
  name: string,
  width: positive,
  height: positive,
  walls: list(shape(rect)),
  zones: list(shape({ ...rect, name: string })),
  spawns: list(shape({ ...position, team: side })),
  layers: optional(
    (v) =>
      object(v) &&
      Object.keys(v).every((k) => k === "default" || k === "lower") &&
      values(shape({ AltitudeMin: string, AltitudeMax: string }))(v),
  ),
});
const movementFields = {
  mode: (v: unknown) => ["idle", "run", "walk", "crouch"].some((mode) => mode === v),
  speed: (v: unknown) => number(v) && Number(v) >= 0,
  equipped: string,
  scoped: bool,
};
const movement: Check = (v) =>
  object(v) && Object.keys(v).length === 4 && shape(movementFields)(v);
const actor = shape({
  ...position,
  id: string,
  name: string,
  team: side,
  heading: number,
  status: string,
  alive: bool,
  visible: list(string),
  knowledge: list(shape({ ...position, id: string, tick })),
  weapon: optional(nullable(string)),
  flashLevel: optional(number),
  hp: optional(number),
  motionV1: optional(movement),
  poseV1: optional(shape({ lastShot: number, reloadUntil: number })),
});
const club = shape({ id: string, name: string, side, score: tick });
const effect = shape({
  ...position,
  kind: string,
  start: tick,
  end: tick,
  land: tick,
  radius: number,
  sx: number,
  sy: number,
  player: optional(nullable(string)),
  team: optional(side),
  trajectory: optional(list(xyz)),
  volume: optional(list(vector(4))),
  spatial: optional(bool),
  burstTick: optional(tick),
});
const stats = shape({
  id: string,
  name: string,
  teamId: string,
  team: side,
  role: string,
  club: tick,
  k: tick,
  d: tick,
  a: tick,
  damage: number,
  spent: nullable(number),
});
const round = shape({
  round: tick,
  winnerTeamId: string,
  side,
  score: vector(2),
  economy: values(number),
  duration: number,
  reason: string,
});
const kill = shape({
  id: tick,
  tick,
  player: string,
  target: string,
  weapon: string,
});
const match = shape({
  rules: string,
  round: tick,
  phase: string,
  clock: number,
  coachTeamId: string,
  clubs: list(club),
  score: vector(2),
  plans: values(object),
  stats: list(stats),
  history: list(round),
  effects: list(effect),
  shots: list(
    shape({ ...position, tx: number, ty: number, tz: optional(number), tick }),
  ),
  kills: list(kill),
  groundWeapons: list(shape({ ...position, weapon: string })),
  bomb: nullable(
    shape({ ...position, carrier: nullable(string), site: nullable(string) }),
  ),
  action: nullable(
    shape({ player: string, kind: string, start: tick, end: tick }),
  ),
  resolution: optional(nullable(shape({ kind: string, tick }))),
});
const event = shape({
  tick,
  text: string,
  kind: optional(string),
  team: nullable(side),
});
const evidence = shape({
  navArea: number,
  visible: list(string),
  rays: list(shape({ point: xyz, material: nullable(string) })),
  path: list(xyz),
  contacts: list(xyz),
  goal: nullable(xyz),
  cover: nullable(xyz),
  decision: nullable(object),
  knowledge: object,
  group: nullable(object),
  order: object,
});
const pose: Check = (v) =>
  Array.isArray(v) && (v.length === 3 || v.length === 4) && v.every(number);
const motion = shape({ startTick: tick, tracks: values(list(pose)), statesV1: optional(values(list(movement))) });

function requireField(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

export function parseEpisode(text: string): Clip {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error("Файл записи содержит некорректный JSON.");
  }
  requireField(
    object(data) &&
      (data.format === "esport-tactical-episode.1" ||
        data.format === "esport-tactical-review.1"),
    "Неизвестный формат или версия записи.",
  );
  requireField(
    typeof data.map === "string" &&
      /^de_[a-z0-9]+$/.test(data.map) &&
      tick(data.build) &&
      positive(data.build) &&
      tick(data.seed) &&
      typeof data.rules === "string" &&
      Array.isArray(data.frames) &&
      data.frames.length,
    "Неполный заголовок записи.",
  );
  requireField(
    optional(shape({ careerId: string, fixtureId: string }))(data.fixture),
    "Некорректная ссылка на матч карьеры.",
  );
  const review = data.format === "esport-tactical-review.1";
  requireField(
    data.nav === undefined || (review && values(list(xyz))(data.nav)),
    "Некорректная диагностическая геометрия записи.",
  );
  let previousTick = -1;
  let previousRound = 0;
  let scope: string | undefined;
  let teams: string | undefined;
  for (const [index, row] of data.frames.entries()) {
    const invalid = `Некорректные данные кадра ${index + 1}.`;
    requireField(object(row) && object(row.world), invalid);
    const w = row.world;
    requireField(
      object(w.map) &&
        map(w.map) &&
        w.map.id === data.map &&
        w.map.version === data.build,
      `Карта или сборка не совпадает в кадре ${index + 1}.`,
    );
    requireField(
      typeof w.tick === "number" &&
        tick(w.tick) &&
        w.tick > previousTick &&
        number(w.time) &&
        w.seed === data.seed,
      `Нарушена последовательность матча в кадре ${index + 1}.`,
    );
    previousTick = w.tick;
    requireField(
      object(w.match) &&
        match(w.match) &&
        w.match.rules === data.rules &&
        Array.isArray(w.agents) &&
        list(actor)(w.agents) &&
        list(event)(w.events) &&
        optional(motion)(w.motion),
      invalid,
    );
    const world = (row as unknown as Clip["frames"][number]).world;
    const m = world.match!;
    requireField(m.round >= previousRound && m.round > 0, invalid);
    previousRound = m.round;
    const ids = new Set(world.agents.map((a) => a.id));
    requireField(
      ids.size === world.agents.length &&
        ids.size <= 10 &&
        m.clubs.length === 2 &&
        m.clubs[0].id !== m.clubs[1].id &&
        m.clubs[0].side !== m.clubs[1].side,
      invalid,
    );
    const teamIds = JSON.stringify(m.clubs.map((c) => c.id));
    requireField(
      teams === undefined || teams === teamIds,
      "В записи изменился состав клубов.",
    );
    teams = teamIds;
    requireField(w.view === "full" || side(w.view), invalid);
    requireField(
      w.observerClub === undefined ||
        (typeof w.observerClub === "string" &&
          m.clubs.some((c) => c.id === w.observerClub && c.side === w.view)),
      "Некорректная сторона клуба наблюдателя.",
    );
    const currentScope = JSON.stringify(
      w.observerClub === undefined
        ? ["view", w.view]
        : ["club", w.observerClub],
    );
    requireField(
      scope === undefined || scope === currentScope,
      "В записи изменилась область доступа наблюдателя.",
    );
    scope = currentScope;
    if (world.motion) {
      const { tracks, statesV1 } = world.motion;
      const span = world.tick - world.motion.startTick;
      requireField(
        span > 0 &&
          Object.entries(tracks).every(
            ([id, poses]) => ids.has(id) && poses.length === span,
          ) && Object.entries(statesV1 ?? {}).every(
            ([id, states]) => Object.hasOwn(tracks, id) && states.length === span,
          ),
        invalid,
      );
    }
    if (world.view !== "full") {
      const contacts = new Set(
        world.agents
          .filter((a) => a.team === world.view && a.alive)
          .flatMap((a) => a.visible),
      );
      requireField(
        world.agents.every(
          (a) =>
            a.team === world.view ||
            (contacts.has(a.id) &&
              a.alive &&
              !a.visible.length &&
              !a.knowledge.length &&
              ![
                "hp",
                "armor",
                "cash",
                "poseV1",
                "ammo",
                "reserve",
                "utility",
                "kit",
                "helmet",
                "primary",
                "secondary",
                "flashLevel",
                "equipmentValue",
                "playerId",
                "path",
                "decision",
                "dest",
              ].some((k) => k in a)),
        ) &&
          Object.keys(m.plans).every((s) => s === world.view) &&
          world.events.every((e) => e.team === null || e.team === world.view),
        "Кадр содержит закрытые данные соперника.",
      );
    }
    requireField(
      row.audit === undefined ||
        (review &&
          w.view === "full" &&
          values(evidence)(row.audit) &&
          Object.keys(row.audit as object).every((id) => ids.has(id))),
      invalid,
    );
    // File-supplied resource URLs never choose the assets used by the viewer.
    delete w.map.embeddedRadar;
    delete w.map.radar;
  }
  return data as unknown as Clip;
}
