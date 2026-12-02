import {
  lazy,
  Suspense,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Frame } from "../session";
import { EpisodeClock, saveEpisode, type Clip } from "./episode";
import TacticalView, { type TacticalProps } from "./TacticalView";
import { Icon } from "../approved/Shared";
import "./audit.css";

import { parseEpisode } from "./parseEpisode";

const Radar = lazy(() => import("../Radar"));
const clock = (ticks: number) =>
  Math.floor(ticks / 600) +
  ":" +
  String(Math.floor(ticks / 10) % 60).padStart(2, "0");
const eventNames: Record<string, string> = {
  kill: "Устранение",
  plant: "Установка",
  defuse: "Обезвреживание",
  explode: "Взрыв C4",
  round_end: "Конец раунда",
};
export default function Audit({
  initial,
  packages,
  onClose,
  radars,
}: {
  initial?: Clip;
  radars?: Record<string, string>;
  packages?: TacticalProps["packages"];
  onClose?: () => void;
}) {
  const [clip, setClip] = useState<Clip | undefined>(initial);
  const [index, seek] = useState(0),
    [running, play] = useState(false),
    [selected, select] = useState("");
  const [speed, rate] = useState(1),
    [mode, choose] = useState("tactical"),
    [error, setError] = useState("");
  const [mapUnavailable, setMapUnavailable] = useState(false);
  const loadId = useRef(0);
  const [audit, setAudit] = useState(false),
    [names, setNames] = useState(true),
    [effects, setEffects] = useState(true);
  const [toolbar, setToolbar] = useState<HTMLDivElement | null>(null);
  const [playback] = useState(() => new EpisodeClock());
  const startIndex = useRef(index);
  const anchor = useRef({ tick: 0, time: 0 });
  const record = clip?.frames[index];
  const actor =
    record?.world.agents.find((a) => a.id === selected) ??
    record?.world.agents[0];
  const frame = useMemo(
    () =>
      record &&
      ({
        world: {
          ...record.world,
          map: {
            ...record.world.map,
            radar: `/api/maps/${clip!.map}/${clip!.build}/radar.png`,
            embeddedRadar: radars,
          },
        },
        context: "offline",
        running,
        speed,
        sequence: index,
        revision: index,
        hasSave: false,
      } satisfies Frame),
    [clip, record, index, running, speed, radars],
  );
  // One wall-clock origin per play/speed change. A late browser paint can skip
  // confirmed frames without slowing the recorded match or inventing positions.
  useLayoutEffect(() => {
    if (running && clip) {
      anchor.current = {
        tick: clip.frames[startIndex.current].world.tick,
        time: performance.now(),
      };
    }
  }, [clip, running, speed]);
  useLayoutEffect(() => {
    startIndex.current = index;
    if (!record || !clip) return;
    const rate = running ? speed : 0;
    const at = running
      ? anchor.current.time +
        ((record.world.tick - anchor.current.tick) * 100) / speed
      : performance.now();
    playback.set(record.world, clip.frames[index + 1]?.world, rate, at);
  }, [record, clip, index, speed, running, playback]);
  useEffect(() => {
    if (!running || !clip) return;
    let i = startIndex.current;
    let timer: ReturnType<typeof setTimeout>;
    const { tick, time } = anchor.current;
    function step() {
      const frames = clip!.frames;
      const now = performance.now();
      const visibleTick = tick + ((now - time) * speed) / 100;
      while (i + 1 < frames.length && frames[i + 1].world.tick <= visibleTick)
        i++;
      seek(i);
      if (i === frames.length - 1) {
        play(false);
        return;
      }
      const next = time + ((frames[i + 1].world.tick - tick) * 100) / speed;
      timer = setTimeout(step, Math.max(1, next - now));
    }
    step();
    return () => clearTimeout(timer);
  }, [running, speed, clip]);
  function jump(i: number) {
    play(false);
    seek(i);
  }
  const navigation = useMemo(() => {
    const rounds = new Map<number, number>(),
      events = new Map<string, { index: number; label: string }>();
    if (clip)
      clip.frames.forEach(({ world }, i) => {
        const round = world.match!.round;
        if (!rounds.has(round)) rounds.set(round, i);
        for (const e of world.events) {
          if (
            !e.kind ||
            !(e.kind in eventNames) ||
            e.tick < clip.frames[0].world.tick
          )
            continue;
          const id = e.tick + "-" + e.text;
          if (!events.has(id))
            events.set(id, {
              index: i,
              label:
                clock(e.tick - clip.frames[0].world.tick) +
                " · " +
                (e.text || eventNames[e.kind]),
            });
        }
      });
    return { rounds: [...rounds], events: [...events.values()] };
  }, [clip]);
  async function load(file?: File) {
    if (!file) return;
    const id = ++loadId.current;
    try {
      const data = parseEpisode(await file.text());
      if (id !== loadId.current) return;
      setMapUnavailable(false);
      jump(0);
      setAudit(false);
      select("");
      choose("tactical");
      setError("");
      setClip(data);
    } catch (reason) {
      if (id === loadId.current)
        setError(
          reason instanceof Error
            ? reason.message
            : "Не удалось прочитать запись матча.",
        );
    }
  }
  const m = frame?.world.match;
  const evidence = actor && record?.audit?.[actor.id];
  const isReview = clip?.format === "esport-tactical-review.1";
  return (
    <main className="episode-screen">
      <header className="episode-title">
        <div>
          <small>МАТЧ-ЦЕНТР</small>
          <h1>Запись матча</h1>
        </div>
        {onClose && <button onClick={onClose}>Вернуться в матч</button>}
        {!initial && (
          <label className="episode-file">
            Открыть запись{" "}
            <input
              type="file"
              accept=".json"
              onChange={(e) => void load(e.target.files?.[0])}
            />
          </label>
        )}
      </header>
      {error && <p role="alert">{error}</p>}
      {frame && clip && m && (
        <>
          <section className="episode-score" aria-label="Счёт в записи">
            <b>{m.clubs[0].name}</b>
            <strong>
              {m.clubs[0].score} <i>:</i> {m.clubs[1].score}
            </strong>
            <b>{m.clubs[1].name}</b>
          </section>
          <section className="episode-stage">
            <header>
              <strong>{frame.world.map.name}</strong>
              <span>Раунд {m.round}</span>
              <select
                aria-label="Визуализация записи"
                value={mode}
                onChange={(e) => {
                  setMapUnavailable(false);
                  choose(e.target.value);
                  setError("");
                }}
              >
                <option value="tactical">2.5D</option>
                <option value="radar">2D HLTV</option>
              </select>
              <div ref={setToolbar} />
            </header>
            <div className="episode-map">
              {mapUnavailable ? (
                <p role="status">
                  Карта {clip.map} сборки {clip.build} недоступна. Счёт, события
                  и шкала записи доступны.
                </p>
              ) : mode === "tactical" ? (
                <TacticalView
                  key={clip.map + "/" + clip.build}
                  frame={frame}
                  playback={playback}
                  selected={actor?.id ?? null}
                  onSelect={select}
                  controlsHost={toolbar}
                  packages={packages}
                  showNames={names}
                  showGrenades={effects}
                  onFailure={() => {
                    choose("radar");
                    setError(
                      "2.5D недоступен. Используется радар той же сборки, если он установлен.",
                    );
                  }}
                  audit={
                    audit && evidence
                      ? { ...evidence, nav: clip.nav?.[evidence.navArea] }
                      : undefined
                  }
                />
              ) : (
                <Suspense fallback="Загрузка радара…">
                  <Radar
                    key={clip.map + "/" + clip.build}
                    onFailure={() => {
                      setMapUnavailable(true);
                      setError("");
                    }}
                    frame={frame}
                    playback={playback}
                    connected
                    selected={actor?.id ?? null}
                    onSelect={select}
                    controlsHost={toolbar}
                    showNames={names}
                    showGrenades={effects}
                  />
                </Suspense>
              )}
            </div>
            <div className="episode-player">
              <div className="episode-time">
                <b>{clock(frame.world.tick - clip.frames[0].world.tick)}</b>
                <span>
                  /{" "}
                  {clock(
                    clip.frames.at(-1)!.world.tick - clip.frames[0].world.tick,
                  )}
                </span>
                <small>Тик {frame.world.tick}</small>
              </div>
              <input
                type="range"
                min="0"
                max={clip.frames.length - 1}
                value={index}
                aria-label="Кадр записи"
                onChange={(e) => jump(+e.target.value)}
              />
              <div className="episode-transport">
                <button
                  aria-label="Назад"
                  disabled={!index}
                  onClick={() => jump(index - 1)}
                >
                  ‹
                </button>
                <button
                  className="episode-play"
                  aria-label={running ? "Пауза" : "Воспроизвести"}
                  onClick={() => {
                    if (index === clip.frames.length - 1) {
                      startIndex.current = 0;
                      seek(0);
                    }
                    play(!running);
                  }}
                >
                  <Icon name={running ? "pause" : "play"} size={18} />
                  {running ? "Пауза" : "Смотреть"}
                </button>
                <button
                  aria-label="Вперёд"
                  disabled={index >= clip.frames.length - 1}
                  onClick={() => jump(index + 1)}
                >
                  ›
                </button>
                <select
                  aria-label="Скорость записи"
                  value={speed}
                  onChange={(e) => rate(+e.target.value)}
                >
                  {[0.5, 1, 2, 4, 8].map((n) => (
                    <option key={n} value={n}>
                      {n}×
                    </option>
                  ))}
                </select>
              </div>
              <div className="episode-jump">
                <select
                  aria-label="Раунд записи"
                  value={m.round}
                  onChange={(e) =>
                    jump(
                      navigation.rounds.find(
                        ([r]) => r === +e.target.value,
                      )![1],
                    )
                  }
                >
                  {navigation.rounds.map(([r]) => (
                    <option key={r} value={r}>
                      Раунд {r}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Ключевые события"
                  value=""
                  disabled={!navigation.events.length}
                  onChange={(e) => jump(+e.target.value)}
                >
                  <option value="">
                    {navigation.events.length
                      ? "Ключевые события"
                      : "В этом фрагменте нет ключевых событий"}
                  </option>
                  {navigation.events.map((e, i) => (
                    <option key={i} value={e.index}>
                      {e.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </section>
          <section className="episode-options">
            <label>
              Игрок{" "}
              <select
                value={actor?.id ?? ""}
                onChange={(e) => select(e.target.value)}
              >
                {frame.world.agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={names}
                onChange={(e) => setNames(e.target.checked)}
              />{" "}
              Имена
            </label>
            <label>
              <input
                type="checkbox"
                checked={effects}
                onChange={(e) => setEffects(e.target.checked)}
              />{" "}
              Гранаты
            </label>
            <button onClick={() => saveEpisode(clip)}>Сохранить запись</button>
          </section>
          {isReview && (
            <details
              className="episode-audit"
              open={audit}
              onToggle={(e) => setAudit(e.currentTarget.open)}
            >
              <summary>
                Диагностика <span>Офлайн · Тик {frame.world.tick}</span>
              </summary>
              {audit && evidence && (
                <div>
                  <p>
                    <strong>{actor?.name}</strong> · {actor?.status} · NAV{" "}
                    {evidence.navArea}
                  </p>
                  <p>В поле зрения · {evidence.visible.join(", ") || "—"}</p>
                  {Object.entries({
                    "Лучи коллизий · срез на высоте глаз": evidence.rays,
                    Решение: evidence.decision,
                    "Причина отказа": evidence.refusal,
                    Группа: evidence.group,
                    "Команда IGL": evidence.order,
                    Восприятие: evidence.knowledge,
                  }).map(
                    ([name, value]) =>
                      value != null && (
                        <details key={name}>
                          <summary>{name}</summary>
                          <pre>{JSON.stringify(value, null, 2)}</pre>
                        </details>
                      ),
                  )}
                </div>
              )}
            </details>
          )}
        </>
      )}
    </main>
  );
}
