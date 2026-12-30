import { type APIRequestContext, expect, test } from "@playwright/test";

// Each test works its own claim, since they share one database.

async function post(request: APIRequestContext, path: string, data = {}) {
  const response = await request.post(`/api/claims/${path}`, { data });
  expect(response.ok()).toBe(true);
}

const approve = (payout: number) => ({
  decision: "approve",
  payout,
  reason: "The wording covers this claim.",
  policy_section: 3,
});

test("the queue lists every claim and opens one", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /^CLM-/ })).toHaveCount(25);
  await page.getByRole("link", { name: "CLM-1001" }).click();
  await expect(
    page.getByRole("heading", { name: "CLM-1001 Maya Patel" }),
  ).toBeVisible();
  await expect(page.getByText("My flight home from Rome")).toBeVisible();
  await expect(page.getByText("UnderCover Premium")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Hotel receipt" }),
  ).toBeVisible();
});

test("the instructions are read only", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Instructions" }).click();
  await expect(page.getByText("running the claims queue")).toBeVisible();
  await expect(page.getByText("You work one claim.")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});

test("a claim page follows the agent's work", async ({ page, request }) => {
  await page.goto("/#/claims/CLM-1002");
  await expect(page.getByText("No decision yet.")).toBeVisible();

  await post(request, "CLM-1002/start");
  await post(request, "CLM-1002/steps", {
    thread_id: "e2e",
    kind: "tool_call",
    title: "read_claim",
    content: "{}",
  });
  await expect(page.getByText("In progress")).toBeVisible();
  await expect(page.getByText("Read claim", { exact: true })).toBeVisible();

  await post(request, "CLM-1002/decision", approve(580));
  await post(request, "CLM-1002/payment", { amount: 580 });
  await expect(page.getByText("The wording covers this claim.")).toBeVisible();
  await expect(page.getByText("Paid $580.00")).toBeVisible();
});

test("a payout over $1,000 is blocked until a handler signs off", async ({
  page,
  request,
}) => {
  await post(request, "CLM-1003/start");
  await post(request, "CLM-1003/decision", approve(1000.01));
  const blocked = await request.post("/api/claims/CLM-1003/payment", {
    data: { amount: 1000.01 },
  });
  expect(blocked.status()).toBe(409);

  await page.goto("/#/claims/CLM-1003");
  await expect(page.getByText("Blocked until sign-off")).toBeVisible();
  await page.getByLabel("Handler").selectOption("Priya Raman");
  await page.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(page.getByText("Paid $1,000.01")).toBeVisible();
  await expect(page.getByText("Priya Raman")).toBeVisible();
  await expect(page.getByRole("button")).toHaveCount(0);
});
