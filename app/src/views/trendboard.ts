import type { TeamInfo, TrendItem, Trends } from "../data";
import { esc } from "../ui";

const pct = (x: number | string | null | undefined): string => (typeof x === "number" ? `${Math.round(x * 100)} %` : "–");
const val = (i: TrendItem, v: number | string): string => (i.fmt === "pct" ? pct(v) : i.fmt === "dec1" && typeof v === "number" ? v.toFixed(1).replace(".", ",") : String(v));
const mean = (xs: (number | null)[]): number | null => {
  const v = xs.filter((x): x is number => x != null);
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
};

/** Taktiktafel „Was sich zuletzt verändert hat“: Aufbau, Pressinghöhe, Angriffsseiten, Grundordnung – letzte 3 Spiele gegen die übrige Saison. */
export function renderTrendBoard(t: Trends | undefined, team: TeamInfo): string {
  if (!t) return "";
  if (t.note) return `<section class="card"><h2>Trends</h2><p class="muted">${esc(t.note)}</p></section>`;
  const c = esc(team.color);
  const recent = new Set(t.recent_md);
  const rec = t.rows.filter((r) => recent.has(r.md));
  const old = t.rows.filter((r) => !recent.has(r.md));
  // Aufbau: Torwart, sonst Team
  const gkNow = mean(rec.map((r) => r.gk_long_share));
  const gkOld = mean(old.map((r) => r.gk_long_share));
  const useGk = gkNow != null && gkOld != null;
  const longNow = useGk ? gkNow! : mean(rec.map((r) => r.team_long_share));
  const longOld = useGk ? gkOld! : mean(old.map((r) => r.team_long_share));
  const w = (x: number | null) => (x == null ? 1.5 : 1.2 + x * 2.6); // dünne Linien, Dicke zeigt den Anteil nur leicht
  let svg = `<g fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="1.2"><rect x="4" y="4" width="192" height="292"/><line x1="4" y1="150" x2="196" y2="150"/><circle cx="100" cy="150" r="22"/><rect x="50" y="252" width="100" height="44"/><rect x="50" y="4" width="100" height="44"/></g>`;
  svg += `<defs><marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M1,1.5 L9,5 L1,8.5" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker><marker id="ahy" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" markerUnits="userSpaceOnUse" orient="auto"><path d="M1,1.5 L9,5 L1,8.5" fill="none" stroke="#ffd27a" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></marker></defs>`;
  if (longNow != null) {
    const shortNow = 1 - longNow;
    const shortOld = longOld != null ? 1 - longOld : null;
    svg += `<circle cx="100" cy="280" r="9" fill="${c}" stroke="#fff" stroke-width="1.6"/><text x="100" y="283" text-anchor="middle" font-size="7" font-weight="700" fill="#fff">${useGk ? "TW" : "AUF"}</text>`;
    svg += `<path d="M92,275 Q64,266 44,244" stroke="#fff" stroke-opacity=".9" stroke-width="${w(shortNow).toFixed(1)}" stroke-linecap="round" fill="none" marker-end="url(#ah)"/><path d="M108,275 Q136,266 156,244" stroke="#fff" stroke-opacity=".9" stroke-width="${w(shortNow).toFixed(1)}" stroke-linecap="round" fill="none" marker-end="url(#ah)"/>`;
    svg += `<path d="M100,269 L100,140" stroke="#ffd27a" stroke-width="${w(longNow).toFixed(1)}" stroke-linecap="round" fill="none" marker-end="url(#ahy)" stroke-dasharray="5 5"/>`;
    svg += `<text x="12" y="216" font-size="9" font-weight="700" fill="#fff">kurz ${pct(shortNow)}</text><text x="12" y="226" font-size="7" fill="#fff" opacity=".75">vorher ${pct(shortOld)}</text>`;
    svg += `<text x="106" y="182" font-size="9" font-weight="700" fill="#ffd27a">lang ${pct(longNow)}</text><text x="106" y="192" font-size="7" fill="#ffd27a" opacity=".8">vorher ${pct(longOld)}</text>`;
  }
  // Pressinghöhe: weniger gegnerische Pässe pro Defensivaktion = höheres, intensiveres Pressing
  const press = t.items.find((i) => i.key === "press");
  if (press && typeof press.before === "number" && typeof press.after === "number") {
    const ratio = press.before / press.after; // > 1 = intensiver
    const y = Math.max(96, Math.min(140, 120 - (ratio - 1) * 100));
    svg += `<line x1="14" y1="120" x2="186" y2="120" stroke="#fff" stroke-opacity=".45" stroke-width="1" stroke-dasharray="3 4"/><line x1="14" y1="${y.toFixed(1)}" x2="186" y2="${y.toFixed(1)}" stroke="${c}" stroke-width="2" stroke-linecap="round" stroke-dasharray="6 5"/>`;
    svg += `<text x="16" y="${(y + 11).toFixed(1)}" font-size="8" font-weight="700" fill="#fff">Pressing zuletzt${ratio > 1.15 ? " – höher/intensiver" : ratio < 0.87 ? " – passiver" : ""}</text>`;
  }
  // Angriffsseiten
  if (t.zones) {
    const xs = { left: 40, center: 100, right: 160 } as const;
    for (const k of ["left", "center", "right"] as const) {
      const now = t.zones.after[k];
      const before = t.zones.before[k];
      svg += `<path d="M${xs[k]},54 L${xs[k]},24" stroke="#fff" stroke-opacity=".9" stroke-width="${(1.2 + now / 22).toFixed(1)}" stroke-linecap="round" marker-end="url(#ah)"/>`;
      svg += `<text x="${xs[k]}" y="70" text-anchor="middle" font-size="9" font-weight="700" fill="#fff">${Math.round(now)} %</text><text x="${xs[k]}" y="80" text-anchor="middle" font-size="7" fill="#fff" opacity=".75">vorher ${Math.round(before)} %</text>`;
    }
  }
  const f = t.formation;
  const chips = f ? `<div class="row" style="flex-wrap:wrap;gap:6px"><span class="chip${f.changed ? " mid" : ""}">zuletzt ${esc(f.recent.join(" · "))}</span><span class="chip">vorher meist ${esc(f.before)}</span></div>` : "";
  const notes = t.items.filter((i) => i.text);
  const table = t.items.map((i) => `<div class="srow"><span>${esc(i.label)}</span><span class="num muted">${esc(val(i, i.before))}</span><span class="num"><b>${esc(val(i, i.after))}</b></span></div>`).join("");
  return `<section class="card"><h2>Trends · letzte 3 Spiele</h2><p class="muted">Spieltage ${t.recent_md.join(", ")} gegen die übrige Saison. Unten: Aufbau ${useGk ? "des Torwarts" : "des Teams"} kurz oder lang · Mitte: Pressinglinie (gestrichelt hell = vorher) · oben: Angriffsseiten.</p>
    ${chips}<div class="pitchwrap"><svg viewBox="0 0 200 300" width="100%" role="img" aria-label="Trend-Taktiktafel">${svg}</svg></div>
    ${notes.length ? `<ul class="findings">${notes.map((i) => `<li><b>${esc(i.text!)}</b></li>`).join("")}</ul>` : `<p class="muted">Keine deutliche Veränderung in den letzten 3 Spielen.</p>`}
    <div class="srow"><span class="tlab">Wert</span><span class="tlab">vorher</span><span class="tlab">zuletzt</span></div>${table}
    <p class="muted">Quelle: FotMob, eigene Auswertung. Pressing gemessen als gegnerische Pässe in ihrer Hälfte pro eigener Defensivaktion: Der Vergleich zeigt die Richtung, nicht einen absoluten PPDA-Wert.</p></section>`;
}
