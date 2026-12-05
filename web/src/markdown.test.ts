import { describe, expect, it } from "vitest";
import { renderMarkdown } from "./markdown";

describe("renderMarkdown", () => {
  it("titres, paragraphes, listes et emphase", () => {
    const html = renderMarkdown("# Titre\n\nun **gras** et *ital*\nsuite\n\n- a\n- b\n\nfin");
    expect(html).toBe("<h3>Titre</h3>\n<p>un <strong>gras</strong> et <em>ital</em> suite</p>\n<ul><li>a</li><li>b</li></ul>\n<p>fin</p>");
  });
  it("échappe le HTML et n'accepte que les liens https", () => {
    const html = renderMarkdown('<script>x</script> [ok](https://a.org/b) [ko](javascript:alert(1)) [h](http://a.org)');
    expect(html).not.toContain("<script>");
    expect(html).toContain('<a href="https://a.org/b" target="_blank" rel="noopener noreferrer">ok</a>');
    expect(html).not.toContain('href="javascript');
    expect(html).not.toContain('href="http://');
  });
  it("une liste qui suit un paragraphe le clôt", () => {
    expect(renderMarkdown("intro\n- a")).toBe("<p>intro</p>\n<ul><li>a</li></ul>");
  });
});
