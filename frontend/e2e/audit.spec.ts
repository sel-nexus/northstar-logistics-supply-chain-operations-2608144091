import { expect, test } from './support';

test('audit ledger renders and retains an attributed event returned by the backend', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const identity = (await (await login).json()).user;
  await page.getByRole('link', { name: 'Shipments' }).click();
  const reference = `SHP-AUDIT-${Date.now()}-${Math.floor(Math.random() * 1000000)}`;
  await page.getByRole('button', { name: 'New shipment' }).click();
  await page.getByLabel('Tracking reference').fill(reference);
  await page.getByLabel('Origin', { exact: true }).fill('Tacoma');
  await page.getByLabel('Destination warehouse').selectOption('Reno DC');
  await page.getByLabel('Promised delivery date').fill('2027-05-10');
  await page.getByLabel('Carrier', { exact: true }).fill('Audit Freight');
  await page.getByLabel('Updated ETA').fill('2027-05-10');
  const created = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/shipments' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create shipment' }).click();
  const creation = await created;
  expect(creation.status()).toBe(201);
  expect((await creation.json()).tracking_reference).toBe(reference);

  const ledger = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/audit' && response.request().method() === 'GET');
  await page.getByRole('link', { name: 'Audit' }).click();
  const result = await ledger;
  expect(result.ok()).toBeTruthy();
  const data = await result.json();
  const event = data.items.find((entry: { entity_reference: string; action: string }) => entry.entity_reference === reference && entry.action === 'status');
  expect(event).toMatchObject({ entity_type: 'shipment', actor_name: identity.name, entity_reference: reference, action: 'status', previous_value: '', new_value: 'Scheduled' });
  const row = page.getByRole('row').filter({ hasText: reference });
  await expect(row).toContainText(identity.name);
  await expect(row).toContainText('shipment');
  await expect(row).toContainText('status');
  await expect(row).toContainText('Scheduled');
  await page.reload();
  await expect(row).toContainText(identity.name);
  await expect(row).toContainText('Scheduled');
});
