import { useState } from "react";
import { mapNames } from "./databaseModel";
import type { Act, Career } from "./careerData";

export function BombCarrier({ c, act, enabled }: { c: Career; act: Act; enabled: boolean }) {
  const [scope, setScope] = useState("default");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const inherited = c.roster.find(player => player.id === c.bombCarriers.default);
  const fallback = scope === "default" ? "Автоматически" : "Общее назначение · " + (inherited?.name ?? "автоматически");

  async function assign(player: string) {
    setSaving(true);
    setError("");
    try {
      await act("career-bomb-carrier", { scope, player: player || null }, setError);
    } finally {
      setSaving(false);
    }
  }

  return <section aria-labelledby="carrier-title" className="surface panel-body carrier-panel">
    <h2 id="carrier-title">Носитель C4</h2>
    <p>Игрок получает бомбу в начале раунда за T. Если выбранная тактика поручает установку другому игроку, C4 получает исполнитель.</p>
    <div className="carrier-fields">
      <label>Область назначения
        <select value={scope} disabled={saving} onChange={e => { setScope(e.target.value); setError(""); }}>
          <option value="default">Все карты</option>
          {c.dutyMaps.map(id => <option key={id} value={id}>{mapNames[id.replace(/^de_/, "")] ?? id}</option>)}
        </select>
      </label>
      <label>Предпочтительный носитель C4
        <select value={c.bombCarriers[scope] ?? ""} disabled={!enabled || saving} onChange={e => void assign(e.target.value)}>
          <option value="">{fallback}</option>
          {c.roster.map(player => <option key={player.id} value={player.id}>{player.name}</option>)}
        </select>
      </label>
    </div>
    {error && <p role="alert">{error}</p>}
  </section>;
}
