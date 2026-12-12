import { describe, expect, it } from "vitest";
import { parseInline, parseMarkdown } from "./markdown";

describe("parseInline", () => {
  it("erkennt **fett** und lässt den Rest als normalen Text", () => {
    expect(parseInline("Die **Hypothesen 1 bis 5** wurden geprüft [1].")).toEqual([
      { text: "Die ", bold: false },
      { text: "Hypothesen 1 bis 5", bold: true },
      { text: " wurden geprüft [1].", bold: false },
    ]);
  });

  it("lässt ein einzelnes ** ohne Gegenstück unverändert stehen", () => {
    expect(parseInline("2 ** 3 ist Potenz")).toEqual([{ text: "2 ** 3 ist Potenz", bold: false }]);
  });
});

describe("parseMarkdown", () => {
  it("trennt Absätze an Leerzeilen", () => {
    const blocks = parseMarkdown("Erster Absatz.\n\nZweiter Absatz.");
    expect(blocks.map((b) => b.kind)).toEqual(["paragraph", "paragraph"]);
  });

  it("baut Aufzählungen und nummerierte Listen", () => {
    const blocks = parseMarkdown(
      "Ergebnisse:\n- Sechs Hypothesen gestützt [1]\n- Eine verworfen\n\n1. Erstens\n2. Zweitens",
    );
    expect(blocks).toEqual([
      { kind: "paragraph", inline: [{ text: "Ergebnisse:", bold: false }] },
      {
        kind: "list",
        ordered: false,
        items: [
          [{ text: "Sechs Hypothesen gestützt [1]", bold: false }],
          [{ text: "Eine verworfen", bold: false }],
        ],
      },
      {
        kind: "list",
        ordered: true,
        items: [[{ text: "Erstens", bold: false }], [{ text: "Zweitens", bold: false }]],
      },
    ]);
  });

  it("macht aus # Überschriften einen eigenen Block", () => {
    expect(parseMarkdown("## Fazit\nText")[0]).toEqual({
      kind: "heading",
      inline: [{ text: "Fazit", bold: false }],
    });
  });

  it("hängt eingerückte Folgezeilen an den letzten Listenpunkt", () => {
    const [list] = parseMarkdown("- Punkt eins\n  geht hier weiter\n- Punkt zwei");
    expect(list).toEqual({
      kind: "list",
      ordered: false,
      items: [
        [{ text: "Punkt eins geht hier weiter", bold: false }],
        [{ text: "Punkt zwei", bold: false }],
      ],
    });
  });

  it("liefert HTML aus Quellen nur als Text, nie als Markup", () => {
    const blocks = parseMarkdown('<img src=x onerror="alert(1)"> **fett**');
    expect(blocks).toEqual([
      {
        kind: "paragraph",
        inline: [
          { text: '<img src=x onerror="alert(1)"> ', bold: false },
          { text: "fett", bold: true },
        ],
      },
    ]);
  });

  it("verkraftet leeren Text", () => {
    expect(parseMarkdown("")).toEqual([]);
  });
});
