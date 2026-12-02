import { expect, test } from './support';

for (const filter of [
  { label: 'Transit state', key: 'status', value: 'Delayed', included: 'SHP-25018', excluded: 'SHP-25032' },
  { label: 'Carrier filter', key: 'carrier', value: 'Meridian Transport', included: 'SHP-25032', excluded: 'SHP-25018' },
  { label: 'Warehouse filter', key: 'warehouse', value: 'Reno DC', included: 'SHP-25018', excluded: 'SHP-25032' },
]) {
  test(`${filter.label} independently filters shipments and survives reload`, async ({ page }) => {
    await page.goto('/login');
    await page.getByLabel('Demo account').selectOption('manager@example.com');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await page.getByRole('link', { name: 'Shipments' }).click();
    const included = page.getByRole('row').filter({ hasText: filter.included });
    const excluded = page.getByRole('row').filter({ hasText: filter.excluded });
    await expect(included).toBeVisible();
    await expect(excluded).toBeVisible();

    const filteredResponse = () => page.waitForResponse(response => {
      const url = new URL(response.url());
      return url.pathname === '/api/v1/shipments' && response.request().method() === 'GET' &&
        url.searchParams.get(filter.key) === filter.value;
    });
    const result = filteredResponse();
    if (filter.key === 'status') await page.getByLabel(filter.label).selectOption(filter.value);
    else await page.getByLabel(filter.label).fill(filter.value);
    const response = await result;
    expect(response.ok()).toBeTruthy();
    expect(new URL(response.url()).searchParams.toString()).toBe(new URLSearchParams({ [filter.key]: filter.value }).toString());
    const items = (await response.json()).items as { tracking_reference: string }[];
    expect(items.map(item => item.tracking_reference)).toContain(filter.included);
    expect(items.map(item => item.tracking_reference)).not.toContain(filter.excluded);
    await expect(included).toBeVisible();
    await expect(excluded).toHaveCount(0);
    expect(new URL(page.url()).searchParams.toString()).toBe(new URLSearchParams({ [filter.key]: filter.value }).toString());

    const reloaded = filteredResponse();
    await page.reload();
    expect((await reloaded).ok()).toBeTruthy();
    await expect(page.getByLabel(filter.label)).toHaveValue(filter.value);
    expect(new URL(page.url()).searchParams.get(filter.key)).toBe(filter.value);
    await expect(included).toBeVisible();
    await expect(excluded).toHaveCount(0);
  });
}

test('create, filter, escalate and resolve a shipment with a persistent ledger', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('link', { name: 'Shipments' }).click();
  const ref = `SHP-E2E-${Date.now()}`;
  await page.getByRole('button', { name: 'New shipment' }).click();
  await page.getByLabel('Tracking reference').fill(ref);
  await page.getByLabel('Origin', { exact: true }).fill('Tacoma');
  await page.getByLabel('Destination warehouse').selectOption('Reno DC');
  await page.getByLabel('Promised delivery date').fill('2027-05-10');
  await page.getByLabel('Carrier', { exact: true }).fill('Test Freight');
  await page.getByLabel('Updated ETA').fill('2027-05-10');
  const created = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/shipments' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create shipment' }).click();
  const response = await created;
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).tracking_reference).toBe(ref);
  const row = page.getByRole('row').filter({ hasText: ref });
  await expect(row).toContainText('Scheduled');
  await row.getByRole('button', { name: 'Manage' }).click();
  await page.getByLabel('Transit status').selectOption('Delayed');
  await page.getByLabel('Updated ETA').fill('2027-05-12');
  await page.getByLabel(/Reason/).fill('Road closure');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(row).toContainText('Delayed');
  await row.getByRole('button', { name: 'Manage' }).click();
  await page.getByLabel('Action').selectOption('escalate');
  await page.getByLabel(/Reason/).fill('Reroute needed');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(row).toContainText('Escalated');
  await page.getByLabel('Transit state').selectOption('Delayed');
  await page.getByLabel('Carrier filter').fill('Test Freight');
  await page.getByLabel('Warehouse filter').fill('Reno DC');
  await page.reload();
  await expect(page.getByLabel('Transit state')).toHaveValue('Delayed');
  await expect(page.getByLabel('Carrier filter')).toHaveValue('Test Freight');
  await expect(page.getByLabel('Warehouse filter')).toHaveValue('Reno DC');
  await expect(row).toContainText('Escalated');
  await row.getByRole('button', { name: 'Manage' }).click();
  await page.getByLabel('Action').selectOption('resolve');
  await page.getByLabel(/Reason/).fill('Rerouted');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(row).not.toContainText('Escalated');
  await page.getByRole('link', { name: 'Audit' }).click();
  await expect(page.getByRole('row').filter({ hasText: ref }).filter({ hasText: '2027-05-12' })).toContainText('Amara Patel');
});

test('a newly created order can be linked to a shipment and persists after reload', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('link', { name: 'Orders' }).click();
  const suffix = `${Date.now()}-${Math.floor(Math.random() * 1000000)}`;
  const po = `PO-LINK-${suffix}`;
  const ref = `SHP-LINK-${suffix}`;
  await page.getByRole('button', { name: 'New order' }).click();
  await page.getByLabel('PO number').fill(po);
  await page.getByLabel('Supplier', { exact: true }).selectOption({ label: 'Sierra Metals Supply' });
  await page.getByLabel('Destination warehouse').selectOption({ label: 'Reno DC' });
  await page.getByLabel('Expected delivery date').fill('2027-10-01');
  await page.getByLabel('SKU 1').fill('RM-1042');
  await page.getByLabel('Ordered quantity 1').fill('1');
  await page.getByLabel('Unit price 1').fill('41.75');
  const orderCreation = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/orders' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create draft' }).click();
  const orderResponse = await orderCreation;
  expect(orderResponse.status()).toBe(201);
  const order = await orderResponse.json();
  expect(order).toMatchObject({ po_number: po, warehouse: 'Reno DC', status: 'Draft' });
  await expect(page.getByRole('row').filter({ hasText: po })).toContainText('Draft');

  await page.getByRole('link', { name: 'Shipments' }).click();
  await page.getByRole('button', { name: 'New shipment' }).click();
  await page.getByLabel('Tracking reference').fill(ref);
  await page.getByLabel('Origin', { exact: true }).fill('Tacoma');
  await page.getByLabel('Destination warehouse').selectOption('Reno DC');
  await page.getByLabel('Order ID (optional)').fill(String(order.id));
  await page.getByLabel('Promised delivery date').fill('2027-10-01');
  await page.getByLabel('Carrier', { exact: true }).fill('Linked Freight');
  await page.getByLabel('Updated ETA').fill('2027-10-01');
  const shipmentCreation = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/shipments' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create shipment' }).click();
  const shipmentResponse = await shipmentCreation;
  expect(shipmentResponse.status()).toBe(201);
  const shipment = await shipmentResponse.json();
  expect(shipment).toMatchObject({ tracking_reference: ref, order_id: order.id, warehouse: order.warehouse });
  const row = page.getByRole('row').filter({ hasText: ref });
  await expect(row).toContainText(`Order #${order.id}`);
  await page.reload();
  await expect(row).toContainText(`Order #${order.id}`);
  const detail = await page.request.get(`/api/v1/shipments/${shipment.id}`);
  expect(detail.ok()).toBeTruthy();
  expect(await detail.json()).toMatchObject({ tracking_reference: ref, order_id: order.id });
});

test('manager overrides carrier and delivers a shipment with persistent attributed history', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const identity = (await (await login).json()).user;
  await page.getByRole('link', { name: 'Shipments' }).click();
  const ref = `SHP-DELIVERY-${Date.now()}-${Math.floor(Math.random() * 1000000)}`;
  await page.getByRole('button', { name: 'New shipment' }).click();
  await page.getByLabel('Tracking reference').fill(ref);
  await page.getByLabel('Origin', { exact: true }).fill('Tacoma');
  await page.getByLabel('Destination warehouse').selectOption('Reno DC');
  await page.getByLabel('Promised delivery date').fill('2027-05-10');
  await page.getByLabel('Carrier', { exact: true }).fill('Original Freight');
  await page.getByLabel('Updated ETA').fill('2027-05-10');
  const creation = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/shipments' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create shipment' }).click();
  const created = await creation;
  expect(created.status()).toBe(201);
  const shipment = await created.json();
  expect(shipment.tracking_reference).toBe(ref);
  const row = page.getByRole('row').filter({ hasText: ref });
  await expect(row).toContainText('Scheduled');
  await row.getByRole('button', { name: 'Manage' }).click();
  await page.getByLabel('Carrier', { exact: true }).fill('Replacement Freight');
  await page.getByLabel(/Reason/).fill('Capacity reassignment');
  const override = page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1/shipments/${shipment.id}` && response.request().method() === 'PATCH');
  await page.getByRole('button', { name: 'Save changes' }).click();
  const overridden = await override;
  expect(overridden.ok()).toBeTruthy();
  expect((await overridden.json()).carrier).toBe('Replacement Freight');
  await expect(row).toContainText('Replacement Freight');
  await page.reload();
  await expect(row).toContainText('Replacement Freight');
  await row.getByRole('button', { name: 'Manage' }).click();
  await page.getByLabel('Transit status').selectOption('Delivered');
  await page.getByLabel(/Reason/).fill('Arrival confirmed');
  const delivery = page.waitForResponse(response => new URL(response.url()).pathname === `/api/v1/shipments/${shipment.id}` && response.request().method() === 'PATCH');
  await page.getByRole('button', { name: 'Save changes' }).click();
  const delivered = await delivery;
  expect(delivered.ok()).toBeTruthy();
  expect((await delivered.json()).status).toBe('Delivered');
  await expect(row).toContainText('Delivered');
  await expect(row.getByRole('button', { name: 'Manage' })).toHaveCount(0);
  await page.reload();
  await expect(row).toContainText('Delivered');
  await expect(row).toContainText('Replacement Freight');
  const detail = await page.request.get(`/api/v1/shipments/${shipment.id}`);
  expect(detail.ok()).toBeTruthy();
  expect(await detail.json()).toMatchObject({ tracking_reference: ref, carrier: 'Replacement Freight', status: 'Delivered' });

  const ledger = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/audit' && response.request().method() === 'GET');
  await page.getByRole('link', { name: 'Audit' }).click();
  const result = await ledger;
  expect(result.ok()).toBeTruthy();
  const entries = (await result.json()).items;
  expect(entries).toEqual(expect.arrayContaining([
    expect.objectContaining({ entity_reference: ref, actor_name: identity.name, action: 'carrier', previous_value: 'Original Freight', new_value: 'Replacement Freight', reason: 'Capacity reassignment' }),
    expect.objectContaining({ entity_reference: ref, actor_name: identity.name, action: 'status', previous_value: 'Scheduled', new_value: 'Delivered', reason: 'Arrival confirmed' }),
  ]));
  const carrierRow = page.getByRole('row').filter({ hasText: ref }).filter({ hasText: 'Capacity reassignment' });
  await expect(carrierRow).toContainText(identity.name);
  await expect(carrierRow).toContainText('Replacement Freight');
  const deliveryRow = page.getByRole('row').filter({ hasText: ref }).filter({ hasText: 'Arrival confirmed' });
  await expect(deliveryRow).toContainText(identity.name);
  await expect(deliveryRow).toContainText('Delivered');
});
