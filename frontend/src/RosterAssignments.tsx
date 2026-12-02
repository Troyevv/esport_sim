import { useState } from "react";
import type { Act, Career } from "./careerData";
import { mapNames } from "./databaseModel";

type Side = "T" | "CT";
type Duty = "igl" | "secondaryCaller" | "secondaryAwper" | "closer";
type Assignment = Record<Duty, boolean> & {
  primary: string; secondary: string; role: string; style: string; carrier: boolean;
};
type Scope = Partial<Record<Duty, string>> & { roles?: Record<string, string> };
export type RolePlan = {
  roles: Record<Side, Record<string, string>>; duties: Record<Duty, string>; styles: Record<string, string>;
  scopes: Record<string, Partial<Record<Side, Scope>>>;
  assignments: Record<string, Record<Side, Record<string, Assignment>>>;
};

export function RosterAssignments({ c, act, enabled }: { c: Career; act: Act; enabled: boolean }) {
  const [scope, setScope] = useState("default");
  const [side, setSide] = useState<Side>("T");
  const [player, setPlayer] = useState(c.roster[0].id);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const { rolePlan: plan } = c;
  const effective = (plan.assignments[scope] ?? plan.assignments.default)[side];
  const local = plan.scopes[scope]?.[side];
  const person = effective[player];
  const delegate = c.office.owners.roster;
  const locked = !enabled || saving;
  const manual = !locked && !delegate;
  const names = plan.roles[side];
  const playerOptions = c.roster.map(p => <option key={p.id} value={p.id}>{p.name}</option>);
  const roleOptions = Object.entries(names).map(([id, name]) => <option key={id} value={id}>{name}</option>);
  const carrier = c.roster.find(p => effective[p.id].carrier);
  const inherited = c.roster.find(p => p.id === c.bombCarriers.default);
  const fallback = scope === "default" ? "Автоматически" : "Общее назначение · " + (inherited?.name ?? "автоматически");

  async function send(kind: string, payload: object) {
    setSaving(true);
    setError("");
    try {
      await act(kind, payload, setError);
    } finally {
      setSaving(false);
    }
  }
  const edit = (field: string, value: string, target?: string) => void send("career-roster-role", {
    field, value: value || null, player: target, scope, side,
  });
  return <section className="surface panel-body carrier-panel" aria-labelledby="roster-assignments">
    <h2 id="roster-assignments">Роли и обязанности</h2>
    <div className="carrier-fields">
      <label>Управление составом
        <select disabled={locked} value={delegate ?? ""} onChange={e => void send("career-staff", {duty: "roster", person: e.target.value || null})}>
          <option value="">Менеджер</option>
          {Object.values(c.office.people).map(p => <option key={p.id} value={p.id}>{p.name} · {c.office.roles[p.role]}</option>)}
        </select>
      </label>
      <label>Сторона<select value={side} onChange={e => setSide(e.target.value as Side)}>
        <option value="T">Атака · T</option><option value="CT">Оборона · CT</option>
      </select></label>
      <label>Область назначения
        <select value={scope} onChange={e => setScope(e.target.value)}>
          <option value="default">Все карты</option>
          {c.dutyMaps.map(id => <option key={id} value={id}>{mapNames[id.replace(/^de_/, "")] ?? id}</option>)}
        </select>
      </label>
    </div>
    <h3>Назначения пятёрки</h3>
    <div className="roster-role-list">{c.roster.map(p => <button key={p.id} type="button"
      aria-pressed={player === p.id} onClick={() => setPlayer(p.id)}>
      <strong>{p.name}</strong><span>{names[effective[p.id].role]}</span>
    </button>)}</div>
    <div className="carrier-fields">
      <label>Основная специализация<select disabled={locked || scope !== "default"} value={person.primary}
        onChange={e => edit("primary", e.target.value, player)}>{roleOptions}</select></label>
      <label>Дополнительная специализация<select disabled={locked || scope !== "default"} value={person.secondary}
        onChange={e => edit("secondary", e.target.value, player)}>
        {roleOptions.filter(option => option.key !== person.primary)}</select></label>
      <label>Игровая роль<select disabled={!manual} value={delegate ? "" : local?.roles?.[player] ?? ""}
        onChange={e => edit("role", e.target.value, player)}>
        <option value="">{delegate ? "Выбор штаба" : scope === "default" ? "По специализации" : "Общее назначение"} · {names[
          delegate ? person.role : scope === "default" ? person.primary : plan.assignments.default[side][player].role]}</option>
        {roleOptions}</select></label>
    </div>
    <p>Стиль игрока · {plan.styles[person.style]}. Специализации задаются для всех карт.</p>
    <h3>Дополнительные обязанности</h3>
    <div className="carrier-fields">{(Object.keys(plan.duties) as Duty[]).map(duty => {
      const selected = c.roster.find(p => effective[p.id][duty]);
      return <label key={duty}>{plan.duties[duty]}
        <select disabled={!manual} value={delegate ? "" : local?.[duty] ?? ""} onChange={e => edit(duty, e.target.value)}>
          <option value="">{delegate ? "Выбор штаба" : scope === "default" ? "Автоматически" : "Общее назначение"}
            {(!local?.[duty] || delegate) && selected ? " · " + selected.name : ""}</option>
          {playerOptions}
        </select>
        {!delegate && local?.[duty] && local[duty] !== selected?.id &&
          <small>Для этой пятёрки · {selected?.name ?? "отдельный исполнитель не требуется"}</small>}
        </label>;
    })}
    {side === "T" && <label>Предпочтительный носитель C4
      <select value={delegate ? "" : c.bombCarriers[scope] ?? ""} disabled={!manual}
        onChange={e => void send("career-bomb-carrier", {scope, player: e.target.value || null})}>
        <option value="">{delegate ? "Выбор штаба · " + (carrier?.name ?? "автоматически") : fallback}</option>
        {playerOptions}
      </select>
    </label>}</div>
    {side === "T" && <p>Если тактика поручает установку другому игроку, C4 получает исполнитель.</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
