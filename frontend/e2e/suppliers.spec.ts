import { expect, test } from './support';

test('manager creates, edits and deactivates a persisted supplier', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Inventory' })).toBeVisible();
  await page.getByRole('link', { name: 'Suppliers' }).click();
  await expect(page.getByText('Sierra Metals Supply')).toBeVisible();
  const code = `E2E-${Date.now()}`;
  await page.getByRole('button', { name: 'Add supplier' }).click();
  await page.getByLabel('Supplier code').fill(code);
  await page.getByLabel('Company name').fill('Browser Supply');
  await page.getByLabel('Primary contact').fill('Morgan Lee');
  await page.getByLabel('Contact email').fill('morgan@example.com');
  await page.getByLabel('Region').fill('West');
  await page.getByLabel('Average lead time (days)').fill('8');
  await page.getByRole('button', { name: 'Add SKU price' }).click();
  await page.getByLabel('SKU 1').fill('RM-1042');
  await page.getByLabel('Unit price 1').fill('10.25');
  const created = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/suppliers' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Save supplier' }).click();
  const response = await created;
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).code).toBe(code);
  await expect(page.getByText('Saved Browser Supply.')).toBeVisible();
  await page.reload();
  const row = page.getByRole('row').filter({ hasText: code });
  await expect(row).toContainText('RM-1042: $10.25');
  await row.getByRole('button', { name: 'Edit' }).click();
  await page.getByLabel('Average lead time (days)').fill('11');
  await page.getByRole('button', { name: 'Save supplier' }).click();
  await expect(row).toContainText('11 days');
  page.once('dialog', dialog => dialog.accept());
  await row.getByRole('button', { name: 'Deactivate' }).click();
  await expect(row).toContainText('Inactive');
  await page.reload();
  await expect(page.getByRole('row').filter({ hasText: code })).toContainText('Inactive');
});

test('procurement updates an existing supplier SKU price and sees it after reload', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('procurement@example.com');
  const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in' }).click();
  expect((await (await login).json()).user.role).toBe('procurement');
  const listing = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/suppliers' && response.request().method() === 'GET');
  await page.getByRole('link', { name: 'Suppliers' }).click();
  const listResponse = await listing;
  expect(listResponse.ok()).toBeTruthy();
  const supplier = (await listResponse.json()).items.find((item: { code: string }) => item.code === 'SUP-1001');
  expect(supplier).toBeTruthy();
  const index = supplier.prices.findIndex((price: { sku: string }) => price.sku === 'RM-1042');
  expect(index).toBeGreaterThanOrEqual(0);
  const originalPrice = supplier.prices[index].unit_price;
  const changedPrice = Number(originalPrice) === 42.25 ? '42.26' : '42.25';
  const row = page.getByRole('row').filter({ hasText: 'SUP-1001' });
  await expect(row).toContainText(`RM-1042: $${Number(originalPrice).toFixed(2)}`);
  let attempted = false;
  try {
    await row.getByRole('button', { name: 'Edit' }).click();
    await expect(page.getByLabel(`SKU ${index + 1}`)).toHaveValue('RM-1042');
    await page.getByLabel(`Unit price ${index + 1}`).fill(changedPrice);
    const update = page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1/suppliers/${supplier.id}` && response.request().method() === 'PUT');
    attempted = true;
    await page.getByRole('button', { name: 'Save supplier' }).click();
    const updated = await update;
    expect(updated.ok()).toBeTruthy();
    expect((await updated.json()).prices).toEqual(expect.arrayContaining([expect.objectContaining({ sku: 'RM-1042', unit_price: changedPrice })]));
    await expect(row).toContainText(`RM-1042: $${changedPrice}`);
    await page.reload();
    await expect(row).toContainText(`RM-1042: $${changedPrice}`);
  } finally {
    if (attempted) {
      const currentResponse = await page.request.get(`/api/v1/suppliers/${supplier.id}`);
      expect(currentResponse.ok(), 'Could not read supplier for price cleanup').toBeTruthy();
      const current = await currentResponse.json();
      const price = current.prices.find((entry: { sku: string }) => entry.sku === 'RM-1042');
      expect(price, 'Supplier price disappeared during cleanup').toBeTruthy();
      if (!price) throw new Error('Supplier price disappeared during cleanup');
      if (Number(price.unit_price) !== Number(originalPrice)) {
        const { code, company, contact_name, email, region, lead_days, prices } = current;
        const restored = await page.request.put(`/api/v1/suppliers/${supplier.id}`, { data: { code, company, contact_name, email, region, lead_days, prices: prices.map((entry: { sku: string; unit_price: string }) => entry.sku === 'RM-1042' ? { ...entry, unit_price: originalPrice } : entry) } });
        expect(restored.ok(), 'Could not restore supplier price').toBeTruthy();
      }
      const verified = await page.request.get(`/api/v1/suppliers/${supplier.id}`);
      expect(verified.ok()).toBeTruthy();
      expect(Number((await verified.json()).prices.find((entry: { sku: string }) => entry.sku === 'RM-1042')?.unit_price)).toBe(Number(originalPrice));
    }
  }
});
