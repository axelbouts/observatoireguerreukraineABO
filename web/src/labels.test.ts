import { expect, it } from "vitest";
import { declaredByLabel } from "./labels";

it("libellés selon le déclarant", () => {
  expect(declaredByLabel("UA")).toBe("selon l'Ukraine");
  expect(declaredByLabel("RU")).toBe("selon la Russie");
  expect(declaredByLabel("independent")).toBe("source indépendante");
  expect(declaredByLabel("other:US")).toBe("selon les États-Unis");
  expect(declaredByLabel("other:XX")).toBe("selon XX");
});
