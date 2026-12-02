import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { onLayer } from "../mapLayer";
import type { Frame } from "../session";
import type { PresentationClock } from "../playback";
import type { TacticalCamera } from "./scene";
import "./tactical.css";

export type AuditPoint = [number, number, number];
export type TacticalAudit = {
  rays?: { point: AuditPoint; material: string | null }[];
  path?: AuditPoint[];
  goal?: AuditPoint;
  cover?: AuditPoint;
  nav?: AuditPoint[];
  contacts?: AuditPoint[];
};
export type TacticalProps = {
  frame: Frame;
  playback: PresentationClock;
  selected: string | null;
  onSelect: (id: string) => void;
  showNames: boolean;
  showGrenades: boolean;
  controlsHost: HTMLElement | null;
  onFailure: (message: string) => void;
  audit?: TacticalAudit;
  packages?: { mobile: Blob; normal: Blob };
};
export default function TacticalView(props: TacticalProps) {
  const [detail, setDetail] = useState(() =>
    matchMedia("(pointer:coarse)").matches ? "mobile" : "normal",
  );
  const [shadows, setShadows] = useState(detail === "normal");
  const [layer, setLayer] = useState("auto");
  const [ready, setReady] = useState(false);
  const [settings, setSettings] = useState(false);
  const [follow, setFollow] = useState(false),
    [incline, setIncline] = useState(36);
  const host = useRef<HTMLDivElement>(null),
    api = useRef<TacticalCamera | null>(null);
  const map = props.frame.world.map;
  const watched = props.frame.world.agents.find((a) => a.id === props.selected);
  const activeLayer =
    layer === "auto"
      ? map.layers?.lower &&
        watched?.z !== undefined &&
        onLayer(map, "lower", watched.z)
        ? "lower"
        : "default"
      : layer;
  const current = useRef({
    ...props,
    shadows,
    layer: activeLayer,
    follow,
    incline,
  });
  useEffect(() => {
    current.current = {
      ...props,
      shadows,
      layer: activeLayer,
      follow,
      incline,
    };
    api.current?.invalidate();
  }, [props, shadows, activeLayer, follow, incline]);
  useLayoutEffect(() => {
    const element = host.current!;
    const abort = new AbortController();
    setReady(false);
    setLayer("auto");
    async function mount() {
      const { createScene } = await import("./scene");
      if (abort.signal.aborted) return;
      const camera = await createScene(
        element,
        current,
        detail === "mobile",
        abort.signal,
      );
      if (abort.signal.aborted) {
        camera.destroy();
        return;
      }
      api.current = camera;
      setReady(true);
    }
    mount().catch(() => {
      if (!abort.signal.aborted)
        current.current.onFailure("2.5D недоступен. Открыт радар 2D.");
    });
    return () => {
      abort.abort();
      api.current?.destroy();
      api.current = null;
    };
  }, [map.id, map.version, detail]);
  function fit() {
    setFollow(false);
    api.current?.reset();
  }
  const controls = (
    <div className="tactical-camera" role="group" aria-label="Камера 2.5D">
      <button
        aria-label="Уменьшить карту"
        onClick={() => api.current?.zoom(0.8)}
      >
        −
      </button>
      <button
        aria-label="Увеличить карту"
        onClick={() => api.current?.zoom(1.25)}
      >
        +
      </button>
      <button aria-label="Центрировать карту" title="Вся карта" onClick={fit}>
        ⌖
      </button>
      <button
        aria-label="Настройки камеры"
        aria-expanded={settings}
        onClick={() => setSettings(!settings)}
      >
        ⚙
      </button>
    </div>
  );
  return (
    <div
      className="tactical-view"
      data-testid="tactical-view"
      data-ready={ready}
    >
      <div
        className="tactical-surface"
        tabIndex={0}
        role="group"
        aria-label="Тактическая карта 2.5D"
        ref={host}
      />
      {!ready && (
        <span className="tactical-loading" role="status">
          Загрузка геометрии…
        </span>
      )}
      {props.controlsHost
        ? createPortal(controls, props.controlsHost)
        : controls}
      {settings && (
        <div className="tactical-settings" aria-label="Настройки камеры">
          <label>
            Детализация{" "}
            <select
              aria-label="Детализация"
              value={detail}
              onChange={(e) => setDetail(e.target.value)}
            >
              <option value="mobile">Экономная</option>
              <option value="normal">Высокая</option>
            </select>
          </label>
          <label>
            <input
              type="checkbox"
              checked={shadows}
              onChange={(e) => setShadows(e.target.checked)}
            />{" "}
            Тени
          </label>
          <label>
            Наклон{" "}
            <input
              type="range"
              min="18"
              max="60"
              value={incline}
              onChange={(e) => setIncline(+e.target.value)}
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={follow}
              onChange={(e) => setFollow(e.target.checked)}
            />{" "}
            Следить за выбранным игроком
          </label>
          {map.layers?.lower && (
            <label>
              Этаж{" "}
              <select
                aria-label="Этаж"
                value={layer}
                onChange={(e) => setLayer(e.target.value)}
              >
                <option value="auto">По игроку</option>
                <option value="default">Верхний</option>
                <option value="lower">Нижний</option>
              </select>
            </label>
          )}
          <div>
            <button
              aria-label="Повернуть влево"
              onClick={() => api.current?.rotate(-1)}
            >
              ↶
            </button>
            <button
              aria-label="Повернуть вправо"
              onClick={() => api.current?.rotate(1)}
            >
              ↷
            </button>
            <button onClick={fit}>Вся карта</button>
          </div>
          <button onClick={() => setSettings(false)}>Закрыть</button>
        </div>
      )}
    </div>
  );
}
