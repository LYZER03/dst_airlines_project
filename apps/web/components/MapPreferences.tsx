import type { Preferences } from "../lib/flights";
export function MapPreferences({
  settings,
  configure,
}: {
  settings: Preferences;
  configure: (value: Preferences) => void;
}) {
  return (
    <section id="prefs" className="popover" aria-label="Paramètres de la carte">
      <h2>Affichage</h2>
      {(
        [
          ["places", "Villes et pays"],
          ["terrain", "Relief"],
          ["numbers", "Numéros de tous les vols"],
        ] as const
      ).map(([id, title]) => (
        <label key={id}>
          {title}
          <input
            type="checkbox"
            checked={settings[id]}
            onChange={(e) => configure({ ...settings, [id]: e.target.checked })}
          />
        </label>
      ))}
      <label>
        Altitude
        <select
          value={settings.altunit}
          onChange={(e) => configure({ ...settings, altunit: e.target.value })}
        >
          <option>ft</option>
          <option>m</option>
        </select>
      </label>
      <label>
        Vitesse
        <select
          value={settings.spdunit}
          onChange={(e) => configure({ ...settings, spdunit: e.target.value })}
        >
          <option>km/h</option>
          <option>kt</option>
        </select>
      </label>
      <small>
        Les trajectoires, horaires et risques de retard sont simulés. Les heures
        sont en UTC.
      </small>
      <a href="/credits.html" target="_blank" rel="noopener">
        Crédits cartographiques
      </a>
    </section>
  );
}
