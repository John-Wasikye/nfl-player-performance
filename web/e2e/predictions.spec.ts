import { expect, test } from "@playwright/test";

// Fixtures: 2026 week 2 projections, plus a hand-written accuracy file with three graded weeks,
// one of them behind the baseline.

test.describe("Projections", () => {
  test("shows a projection with the range it sits in, not a bare number", async ({ page }) => {
    await page.goto("/predictions/QB/");

    await expect(page.getByRole("heading", { level: 1 })).toContainText("Quarterbacks projections");
    const first = page.getByRole("listitem").first();
    await expect(first).toContainText("Josh Allen");
    await expect(first).toContainText("24.3");
    await expect(first).toContainText("10.7");
    await expect(first).toContainText("34.0");
  });

  test("says when the week is still preliminary rather than implying it is final", async ({ page }) => {
    await page.goto("/predictions/QB/");

    await expect(page.getByText("Preliminary, may still change")).toBeVisible();
  });

  test("explains that ruled-out players are left out rather than shown at zero", async ({ page }) => {
    await page.goto("/predictions/RB/");

    await expect(page.getByText(/left off instead of shown at zero/)).toBeVisible();
  });

  test("each position has its own page", async ({ page }) => {
    await page.goto("/predictions/TE/");

    await expect(page.getByRole("heading", { level: 1 })).toContainText("Tight ends projections");
  });

  test("labels the columns, so the numbers are not bare", async ({ page }) => {
    await page.goto("/predictions/QB/");

    await expect(page.getByRole("heading", { name: "What the numbers mean" })).toBeVisible();
    await expect(page.getByText("The most likely PPR fantasy score")).toBeVisible();
    await expect(page.getByText("Four games in five should land between")).toBeVisible();
  });

  test("offers the report card and the method as buttons that are big enough to tap", async ({ page }) => {
    await page.goto("/predictions/QB/");
    const accuracy = page.getByRole("link", { name: "How accurate have these been?" });
    const method = page.getByRole("link", { name: "How these are made" });

    await expect(accuracy).toHaveAttribute("href", "/report-card/");
    await expect(method).toHaveAttribute("href", "/methodology/predictions/");
    for (const button of [accuracy, method]) {
      const box = await button.boundingBox();
      expect(box?.height).toBeGreaterThanOrEqual(44);
    }
  });

  test("the key explains PPR and what preliminary means", async ({ page }) => {
    await page.goto("/predictions/QB/");

    await expect(page.getByText("Points per reception: one point for every catch.")).toBeVisible();
    await expect(page.getByText(/Recalculated each day until the week's first kickoff/)).toBeVisible();
  });

  test("links to the accuracy record", async ({ page }) => {
    await page.goto("/predictions/QB/");
    await page.getByRole("link", { name: "How accurate have these been?" }).click();

    await expect(page.getByRole("heading", { level: 1 })).toContainText("Report card");
  });
});

test.describe("Report card", () => {
  test("shows the verdict the pipeline generated, unedited", async ({ page }) => {
    await page.goto("/report-card/");

    await expect(page.getByText(/inside the margin I treat as noise/)).toBeVisible();
  });

  test("never shows an accuracy figure without the player count behind it", async ({ page }) => {
    await page.goto("/report-card/");

    await expect(page.getByText("Average error", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Player-games", { exact: true })).toBeVisible();
    const row = page.getByRole("row").filter({ hasText: "331" });
    await expect(row).toBeVisible();
  });

  test("shows a week where the model lost to the baseline, rather than hiding it", async ({ page }) => {
    await page.goto("/report-card/");

    // Week 3 of the fixture is behind: 5.58 against a 5.44 baseline.
    const week3 = page.getByRole("row").filter({ hasText: "5.58" });
    await expect(week3).toBeVisible();
    await expect(week3).toContainText("-0.14");
  });

  test("charts how many projections landed within 5 points, week by week", async ({ page }) => {
    await page.goto("/report-card/");

    const chart = page.getByRole("img", { name: /Projections within 5 points, by week/ });
    await expect(chart).toBeVisible();
    // Week 3 of the fixture is the losing week: 52% against 54% for the best simple average.
    await expect(chart).toHaveAccessibleName(
      /Model: 52% within 5 points in week 3\. Best simple average: 54% within 5 points in week 3/,
    );
    await expect(page.getByRole("row").filter({ hasText: "5.58" })).toContainText("52%");
  });

  test("adds the frozen model to the chart once weeks have one", async ({ page }) => {
    await page.goto("/report-card/");

    const chart = page.getByRole("img", { name: /Projections within 5 points, by week/ });
    await expect(chart).toHaveAccessibleName(/Frozen model: 53% within 5 points in week 3/);
    await expect(page.getByText("Frozen model", { exact: true })).toBeVisible();
  });

  test("publishes the experiments that failed, not only the ones that worked", async ({ page }) => {
    await page.goto("/report-card/");

    const rejected = page.getByRole("listitem").filter({ hasText: "Rejected" });
    await expect(rejected).toHaveCount(2);
    await expect(rejected.first()).toContainText("form_versus_baseline");
    await expect(rejected.last()).toContainText("training set as well");
  });

  test("lists experiments newest first in a box that scrolls", async ({ page }) => {
    await page.goto("/report-card/");

    const list = page.getByRole("region", { name: "Experiments, newest first" });
    await expect(list).toHaveCSS("overflow-y", "auto");
    await expect(list.getByRole("listitem").first()).toContainText("form_versus_baseline");
    await expect(page.getByText(/12 experiments, newest first\. Scroll for older ones\./)).toBeVisible();
    await expect(list.getByRole("listitem").last()).toContainText("home-field advantage");
  });

  test("marks the studies run before the ledger existed and shows them no scores", async ({ page }) => {
    await page.goto("/report-card/");

    const study = page.getByRole("listitem").filter({ hasText: "player's own over or under performance" });
    await expect(study).toContainText("Research study");
    await expect(study).toContainText("Not kept");
    await expect(study).toContainText("before the ledger existed, and added to it later");
    await expect(study).not.toContainText("Average error");
  });

  test("says which metric judged an experiment that changed the population", async ({ page }) => {
    await page.goto("/report-card/");

    await expect(
      page.getByText(/not average error, because this change altered which players are predicted/),
    ).toBeVisible();
  });

  test("explains that average error cannot be compared across populations", async ({ page }) => {
    await page.goto("/report-card/");

    await expect(page.getByText(/goes up when the player group gets stricter/)).toBeVisible();
  });
});


test.describe("Methodology", () => {
  test("the rankings and the predictions are explained separately", async ({ page }) => {
    await page.goto("/methodology/");
    await expect(
      page.getByRole("heading", { level: 1, name: "How the rankings work" }),
    ).toBeVisible();

    await page.getByRole("link", { name: /How the predictions work/ }).first().click();

    await expect(
      page.getByRole("heading", { level: 1, name: "How the predictions work" }),
    ).toBeVisible();
  });

  test("the prediction diagrams carry a text description, not just a picture", async ({ page }) => {
    await page.goto("/methodology/predictions/");

    const figures = page.getByRole("img");
    await expect(figures.first()).toBeVisible();
    expect(await figures.count()).toBeGreaterThanOrEqual(6);
  });

  test("it is honest about what the model cannot do", async ({ page }) => {
    await page.goto("/methodology/predictions/");

    await expect(page.getByText("It aims at the likely outcome, not the extremes.")).toBeVisible();
    await expect(page.getByText(/all the room there is for improvement/)).toBeVisible();
  });
});

test.describe("Home", () => {
  test("leads with both the rankings and the projections", async ({ page }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1 })).toContainText(
      "NFL player rankings and predictions",
    );
    await expect(page.getByRole("region", { name: /projections/i })).toBeVisible();
  });
});


test.describe("Research paper", () => {
  test("the paper is served as real content, not fetched later", async ({ page }) => {
    // Reads the raw response, so this only passes if the paper is in the served HTML.
    const response = await page.goto("/methodology/predictions/research/");
    const html = (await response?.text()) ?? "";

    expect(html).toContain("Predicting Weekly NFL Player Performance");
    expect(html).toContain("<table>");
  });

  test("long sections are navigable", async ({ page }) => {
    await page.goto("/methodology/predictions/research/");

    const contents = page.getByRole("navigation", { name: "Paper contents" });
    await expect(contents).toBeVisible();
    await contents.getByRole("link", { name: /Empirical studies/ }).click();

    await expect(page).toHaveURL(/#5-empirical-studies/);
  });

  test("it carries the results that went against the original design", async ({ page }) => {
    await page.goto("/methodology/predictions/research/");

    await expect(page.getByText(/made predictions/).first()).toBeVisible();
    await expect(
      page.getByRole("heading", { name: /Does the system get smarter week by week/ }),
    ).toBeVisible();
  });
});
