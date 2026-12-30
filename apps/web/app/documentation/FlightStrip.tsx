// Illustrative approach diagram, deliberately not a navigation chart.
export default function FlightStrip() {
  return (
    <div className="dgStrip">
      <div className="dgStation">
        <b>CDG</b>
        <span>Arrivée fictive · UTC</span>
      </div>
      <svg
        viewBox="0 0 360 64"
        aria-hidden="true"
        fill="none"
        stroke="currentColor"
      >
        <path d="M0 50H70Q110 50 140 32T210 14H305" strokeDasharray="4 4" />
        <path d="M10 44v12m60-12v12m140-48v12" />
        <g
          transform="translate(143 30) rotate(-30)"
          fill="currentColor"
          stroke="none"
        >
          <path d="M15 0Q15 -2 9 -2H4L-4 -14H-7L-3 -2H-11L-15 -6H-17L-15 0L-17 6H-15L-11 2H-3L-7 14H-4L4 2H9Q15 2 15 0Z" />
        </g>
        <g strokeWidth="3">
          <path d="M244 7H305M236 14H324M260 49H353M285 56H346" />
        </g>
        <path
          opacity=".6"
          d="M246 20H320L306 28H275L266 39H302L310 44H262L246 20 M245 14L252 20M299 14L293 20M317 44V49M275 44L268 49"
        />
      </svg>
      {[
        ["Décision", "13:00"],
        ["Prévue", "14:00"],
        ["Réelle", "14:18"],
      ].map(([label, t]) => (
        <div key={label}>
          <span>{label}</span>
          <time>{t}</time>
        </div>
      ))}
    </div>
  );
}
