import { expect, test } from "vitest";
import type { Trends } from "../data";
import { renderTrendBoard } from "./trendboard";

const team = { name: "1. FC Köln", short: "Köln", color: "#ed1c24", crest: "" };
const row = (md: number, gk: number | null, f = "4-2-3-1") => ({ md, opp: "SVW", gk_long_share: gk, team_long_share: 0.12, own_half_share: 0.45, press: 5, formation: f });
const t: Trends = {
  rows: [row(1, 0.65), row(2, 0.6), row(3, 0.62), row(4, 0.3, "4-4-2"), row(5, 0.35, "4-4-2"), row(6, 0.34, "4-4-2")],
  recent_md: [4, 5, 6],
  items: [{ key: "gk_long_share", label: "Lange Bälle des Torwarts", before: 0.623, after: 0.33, fmt: "pct", text: "Spielt zuletzt mutiger flach von hinten heraus." },
          { key: "press", label: "Gegnerische Pässe pro Defensivaktion", before: 5.1, after: 4.0, fmt: "dec1", text: "Presst zuletzt deutlich intensiver." },
          { key: "formation", label: "Grundordnung", before: "4-2-3-1", after: "4-4-2", fmt: "text", text: "Hat die Grundordnung umgestellt." }],
  zones: { before: { left: 35, center: 30, right: 35 }, after: { left: 48, center: 27, right: 25 } },
  formation: { before: "4-2-3-1", recent: ["4-4-2", "4-4-2", "4-4-2"], changed: true },
};

test("trend_board_shows_build_up_press_zones_and_formation", () => {
  const html = renderTrendBoard(t, team);
  expect(html).toContain("lang 33 %");
  expect(html).toContain("vorher 62 %");
  expect(html).toContain("kurz 67 %");
  expect(html).toContain("höher/intensiver");
  expect(html).toContain("48 %");
  expect(html).toContain("zuletzt 4-4-2");
  expect(html).toContain("mutiger flach");
});

test("trend_board_handles_missing_data", () => {
  expect(renderTrendBoard(undefined, team)).toBe("");
  expect(renderTrendBoard({ ...t, note: "Noch zu wenige Spiele für einen Vergleich." }, team)).toContain("zu wenige");
  const noGk = { ...t, rows: t.rows.map((r) => ({ ...r, gk_long_share: null })) };
  expect(renderTrendBoard(noGk, team)).toContain("des Teams");
});
