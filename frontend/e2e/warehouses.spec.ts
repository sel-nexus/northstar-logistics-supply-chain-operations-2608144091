import { expect, test } from './support';

test('managers change warehouse availability while other staff are denied', async ({ page, browserErrors }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const listing = page.waitForResponse(response => response.url().endsWith('/api/v1/warehouses') && response.request().method() === 'GET');
  await page.getByRole('link', { name: 'Warehouses' }).click();
  const response = await listing;
  expect(response.ok()).toBeTruthy();
  const items = await response.json() as { name: string; active: boolean }[];
  const target = items.find(item => item.active);
  expect(target, 'An active warehouse is needed for this test').toBeTruthy();
  if (!target) return;
  const row = page.getByRole('row').filter({ has: page.getByRole('rowheader', { name: target.name, exact: true }) });
  await expect(row).toContainText('Active');
  let attempted = false;
  try {
    const update = page.waitForResponse(result => result.url().includes('/warehouses/') && result.url().endsWith('/status') && result.request().method() === 'PATCH');
    attempted = true;
    await row.getByRole('button', { name: `Deactivate ${target.name}` }).click();
    const updated = await update;
    expect(updated.ok()).toBeTruthy();
    expect(await updated.json()).toEqual({ active: false });
    await expect(row).toContainText('Inactive');
    await page.reload();
    await expect(row).toContainText('Inactive');
  } finally {
    if (attempted) {
      const currentResponse = await page.request.get('/api/v1/warehouses');
      expect(currentResponse.ok(), 'Could not read warehouse state for cleanup').toBeTruthy();
      const current = (await currentResponse.json() as { name: string; active: boolean }[]).find(item => item.name === target.name);
      expect(current, 'Warehouse disappeared during cleanup').toBeTruthy();
      if (!current) throw new Error(`Warehouse ${target.name} disappeared during cleanup`);
      if (current.active !== target.active) {
        const restore = await page.request.patch(`/api/v1/warehouses/${encodeURIComponent(target.name)}/status`, { data: { active: target.active } });
        expect(restore.ok(), `Could not restore ${target.name}`).toBeTruthy();
      }
      const verified = await page.request.get('/api/v1/warehouses');
      expect(verified.ok()).toBeTruthy();
      const restored = (await verified.json() as { name: string; active: boolean }[]).find(item => item.name === target.name);
      expect(restored?.active).toBe(target.active);
      await page.reload();
      await expect(row).toContainText('Active');
    }
  }
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByLabel('Demo account').selectOption('coordinator@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('link', { name: 'Warehouses' }).click();
  await expect(page.getByText('Only managers can change warehouse status.')).toBeVisible();
  await expect(row).toContainText('Active');
  await expect(row.getByRole('button', { name: /deactivate|reactivate/i })).toHaveCount(0);
  const rejected = await page.request.patch(`/api/v1/warehouses/${encodeURIComponent(target.name)}/status`, { data: { active: false } });
  expect(rejected.status()).toBe(403);
  expect((await rejected.json()).detail).toBe('Only managers can change warehouse status');
  await page.reload();
  await expect(row).toContainText('Active');
  expect(browserErrors).toEqual([]);
});
