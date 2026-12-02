import { isSynthetic } from "./FlamePortrait";
import templates from "../../backend/data/kit-templates.json";
import { useState } from "react";
import { resolvePortrait } from "./portraits";
import { GamePortrait, kitDesign, artwork } from "./GamePortrait";
import {
  playerAppearance, portraitCacheFor,
  teamKit,
  type Entity,
  type Pack,
} from "./databaseModel";

import { useGarment } from "./wardrobe";

function KitCredit({ kit }: { kit: ReturnType<typeof teamKit> }) {
  const art = artwork(kit);
  const personal = useGarment(kit?.design ? undefined : kit?.id);
  if (!kit) return <small>Нейтральная одежда</small>;
  if (personal)
    return (
      <small>
        <a href={personal.source} target="_blank" rel="noreferrer">
          Клубная форма · архив от {personal.observed}
        </a>
      </small>
    );
  return art?.source ? (
    <small>
      <a href={art.source} target="_blank" rel="noreferrer">
        Реконструкция по референсу
      </a>
    </small>
  ) : (
    <small>Игровой дизайн</small>
  );
}

export function KitPreview({
  pack,
  id,
  selected,
}: {
  pack: Pack;
  id: string;
  selected?: string | null;
}) {
  const [override, choose] = useState<string | null>(null);
  const [comparison, setComparison] = useState<string[] | null>(null);
  const player = pack.players[id] || pack.staff[id];
  const staff = !!pack.staff[id];
  const head = (staff ? player.appearance || portraitCacheFor(pack)[id] : playerAppearance(pack,id))?.image;
  const current = override ?? selected ?? "";
  const options = Object.entries(pack.teams).sort(([, a], [, b]) =>
    a.name.localeCompare(b.name),
  );
  return (
    <details className="kit-studio">
      <summary>Примерочная формы</summary>
      <div className="kit-tools">
        <button
          type="button"
          aria-pressed={comparison !== null}
          onClick={() => {
            if (comparison) setComparison(null);
            else
              setComparison(
                [
                  current,
                  ...options
                    .map(([key]) => key)
                    .filter((key) => key !== current),
                ].slice(0, 3),
              );
          }}
        >
          {comparison ? "Один комплект" : "Сравнить комплекты"}
        </button>
      </div>
      {comparison ? (
        <section
          className="kit-comparison"
          aria-label={"Сравнение формы · " + player.name}
        >
          <header>
            <h3>{player.name}</h3>
            <p>
              {player.realName || player.name} ·{" "}
              {isSynthetic(head) ? "Синтетический портрет" : head ? "Студийный портрет" : "Нейтральная внешность"}
            </p>
          </header>
          <div className="kit-cards">
            {comparison.map((value, i) => {
              const kit = teamKit(pack, value);
              const design = kitDesign(kit);
              return (
                <article
                  key={i}
                  className="kit-card"
                  style={{ borderColor: design.accent }}
                >
                  <GamePortrait
                    showShoulders
                    name={player.name}
                    head={head} fit={player.portraitFit} staff={staff}
                    kit={kit}
                  />
                  <label>
                    Комплект {i + 1}
                    <select
                      aria-label={"Команда комплекта " + (i + 1)}
                      value={value}
                      onChange={(e) =>
                        setComparison(
                          comparison.map((old, j) =>
                            j === i ? e.target.value : old,
                          ),
                        )
                      }
                    >
                      <option value="">Свободный агент</option>
                      {options.map(([key, t]) => (
                        <option value={key} key={key}>
                          {t.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <KitCredit kit={kit} />
                </article>
              );
            })}
          </div>
        </section>
      ) : (
        <div className="kit-preview">
          <GamePortrait
            showShoulders
            name={player.name}
            head={head} fit={player.portraitFit} staff={staff}
            kit={teamKit(pack, current)}
          />
          <div>
            <label>
              Комплект формы
              <select value={current} onChange={(e) => choose(e.target.value)}>
                <option value="">Свободный агент</option>
                {options.map(([k, t]) => (
                  <option key={k} value={k}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
            <KitCredit kit={teamKit(pack, current)} />
          </div>
        </div>
      )}
    </details>
  );
}

export function KitEditor({
  team,
  id,
  patch,
  currentBadge, palette,
}: {
  palette?: ReturnType<typeof kitDesign>;
  currentBadge?: ReturnType<typeof resolvePortrait>;
  team: Entity;
  id: string;
  patch: (values: Partial<Entity>) => void;
}) {
  const badge = currentBadge || resolvePortrait(team.logo);
  const kit = {
    id,
    name: team.name, palette,
    design: team.kit,
    badge: badge?.image,
    badgeLicense: badge?.license,
  };
  const design = kitDesign(kit);
  return (
    <details className="db-editor-extra">
      <summary>Форма команды</summary>
      <div className="kit-preview">
        <GamePortrait name={team.name} kit={kit} />
        <div>
          {(["primary", "accent"] as const).map((k) => (
            <label key={k}>
              {k === "primary" ? "Основной цвет" : "Отделка"}
              <input
                type="color"
                value={design[k]}
                onChange={(e) =>
                  patch({ kit: { ...design, [k]: e.target.value } })
                }
              />
            </label>
          ))}
          <label>
            Рисунок
            <select
              value={design.pattern}
              onChange={(e) =>
                patch({
                  kit: {
                    ...design,
                    pattern: e.target.value as typeof design.pattern,
                  },
                })
              }
            >
              {Object.entries(templates).map(([id,t])=><option key={id} value={id}>{t.name}</option>)}
            </select>
          </label>
        </div>
      </div>
    </details>
  );
}
