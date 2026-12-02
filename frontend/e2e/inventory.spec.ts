import { expect, test } from './support';

for (const route of ['/inventory', '/suppliers', '/orders', '/shipments', '/audit']) {
  test(`unsigned access to ${route} redirects to login`, async ({ page }) => {
    const session = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/me');
    await page.goto(route);
    expect((await session).status()).toBe(401);
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('heading', { name: 'Sign in to Northstar' })).toBeVisible();
  });
}

test('manual sign-in authenticates against the backend at mobile size', async ({ page }) => {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('Set E2E_PASSWORD to the seeded account password');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/login');
  await page.getByLabel('Email address').fill(process.env.E2E_EMAIL || 'coordinator@example.com');
  await page.getByLabel('Password').fill(password);
  const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const response = await login;
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).user.email).toBe(process.env.E2E_EMAIL || 'coordinator@example.com');
  await expect(page.getByRole('heading', { name: 'Inventory' })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' })).toContainText('Aluminum coil');
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const tableScroll = await page.locator('.table-wrap').evaluate(element => {
    const maxScroll = element.scrollWidth - element.clientWidth;
    element.scrollLeft = maxScroll;
    return { maxScroll, scrollLeft: element.scrollLeft };
  });
  expect(tableScroll.maxScroll).toBeGreaterThan(0);
  expect(tableScroll.scrollLeft).toBe(tableScroll.maxScroll);
});

test('search shows loading then the real empty result; invalid adjustment shows the server error', async ({ page, allowAdjustment422 }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('coordinator@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' })).toBeVisible();

  let release!: () => void;
  let reached!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const intercepted = new Promise<void>(resolve => { reached = resolve; });
  await page.route('**/api/v1/inventory?*', async route => {
    if (new URL(route.request().url()).searchParams.get('search') === 'NO-SUCH-SKU-E2E') {
      reached();
      await gate;
    }
    await route.continue();
  });
  const emptyResponse = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/inventory' && new URL(response.url()).searchParams.get('search') === 'NO-SUCH-SKU-E2E');
  try {
    await page.getByLabel('Search SKU or item').fill('NO-SUCH-SKU-E2E');
    await intercepted;
    await expect(page.getByText('Loading inventory…')).toBeVisible();
  } finally { release(); }
  const empty = await emptyResponse;
  expect(empty.ok()).toBeTruthy();
  expect((await empty.json()).items).toEqual([]);
  await expect(page.getByText('No stock positions match these filters.')).toBeVisible();
  await page.unrouteAll();

  await page.getByLabel('Search SKU or item').fill('RM-1042');
  const row = page.getByRole('row').filter({ hasText: 'RM-1042' });
  await expect(row).toBeVisible();
  const before = Number(await row.locator('td').nth(3).innerText());
  await row.getByRole('button', { name: 'Adjust' }).click();
  await page.getByLabel('Quantity change (+ / −)').fill(String(-before - 1));
  await page.getByLabel('Adjustment reason').fill('Invalid negative stock');
  allowAdjustment422();
  const rejected = page.waitForResponse(response => /\/api\/v1\/inventory\/\d+\/adjustments$/.test(new URL(response.url()).pathname) && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Save adjustment' }).click();
  const response = await rejected;
  expect(response.status()).toBe(422);
  expect((await response.json()).detail).toBe('Resulting on-hand quantity is out of range');
  await expect(page.getByRole('alert')).toHaveText('Resulting on-hand quantity is out of range');
  await expect(row.locator('td').nth(3)).toHaveText(String(before));
});

test('coordinator searches, adjusts and sees persisted stock after reload', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('coordinator@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Inventory' })).toBeVisible();
  await page.getByLabel('Search SKU or item').fill('RM-1042');
  const row = page.getByRole('row').filter({ hasText: 'RM-1042' });
  await expect(row).toContainText('Aluminum coil');
  const before = Number(await row.locator('td').nth(3).innerText());
  await row.getByRole('button', { name: 'Adjust' }).click();
  await page.getByLabel('Quantity change (+ / −)').fill('1');
  await page.getByLabel('Adjustment reason').fill('Browser cycle count');
  const adjustment = page.waitForResponse(response => /\/api\/v1\/inventory\/\d+\/adjustments$/.test(new URL(response.url()).pathname) && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Save adjustment' }).click();
  const response = await adjustment;
  expect(response.status()).toBe(200);
  expect((await response.json()).on_hand).toBe(before + 1);
  await expect(page.getByText('Adjustment saved for RM-1042.')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' }).locator('td').nth(3)).toHaveText(String(before + 1));
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in to Northstar' })).toBeVisible();
});

test('warehouse, category and status filters narrow real stock and survive reload', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('coordinator@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'FG-3081' })).toBeVisible();

  const warehouseResult = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/v1/inventory' && url.searchParams.get('warehouse') === 'Reno DC';
  });
  await page.getByLabel('Warehouse', { exact: true }).selectOption('Reno DC');
  const warehouseResponse = await warehouseResult;
  expect(warehouseResponse.ok()).toBeTruthy();
  const warehouseItems = (await warehouseResponse.json()).items;
  expect(warehouseItems.length).toBeGreaterThan(0);
  expect(warehouseItems.every((item: { warehouse: string }) => item.warehouse === 'Reno DC')).toBe(true);
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'FG-3081' })).toHaveCount(0);

  const categoryResult = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/v1/inventory' && url.searchParams.get('warehouse') === 'Reno DC' && url.searchParams.get('category') === 'Raw Materials';
  });
  await page.getByLabel('Category').selectOption('Raw Materials');
  const categoryResponse = await categoryResult;
  expect(categoryResponse.ok()).toBeTruthy();
  const categoryItems = (await categoryResponse.json()).items;
  const item = categoryItems.find((stock: { sku: string }) => stock.sku === 'RM-1042');
  expect(item).toBeTruthy();
  expect(categoryItems.every((stock: { warehouse: string; category: string }) => stock.warehouse === 'Reno DC' && stock.category === 'Raw Materials')).toBe(true);
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' })).toBeVisible();
  await expect(page.getByRole('row').filter({ hasText: 'PK-2210' })).toHaveCount(0);

  const otherStatus = item.status === 'Out of Stock' ? 'Healthy' : 'Out of Stock';
  const excluded = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/v1/inventory' && url.searchParams.get('warehouse') === 'Reno DC' && url.searchParams.get('category') === 'Raw Materials' && url.searchParams.get('status') === otherStatus;
  });
  await page.getByLabel('Status', { exact: true }).selectOption(otherStatus);
  const excludedResponse = await excluded;
  expect(excludedResponse.ok()).toBeTruthy();
  expect((await excludedResponse.json()).items.some((stock: { sku: string }) => stock.sku === item.sku)).toBe(false);
  await expect(page.getByRole('row').filter({ hasText: item.sku })).toHaveCount(0);
  const included = page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.pathname === '/api/v1/inventory' && url.searchParams.get('warehouse') === 'Reno DC' && url.searchParams.get('category') === 'Raw Materials' && url.searchParams.get('status') === item.status;
  });
  await page.getByLabel('Status', { exact: true }).selectOption(item.status);
  const includedResponse = await included;
  expect(includedResponse.ok()).toBeTruthy();
  expect((await includedResponse.json()).items).toEqual(expect.arrayContaining([expect.objectContaining({ sku: item.sku, warehouse: 'Reno DC', category: 'Raw Materials', status: item.status })]));
  await expect(page.getByRole('row').filter({ hasText: item.sku })).toContainText(item.status);
  await page.reload();
  await expect(page.getByLabel('Warehouse', { exact: true })).toHaveValue('Reno DC');
  await expect(page.getByLabel('Category')).toHaveValue('Raw Materials');
  await expect(page.getByLabel('Status', { exact: true })).toHaveValue(item.status);
  await expect(page.getByRole('row').filter({ hasText: item.sku })).toContainText(item.status);
});
