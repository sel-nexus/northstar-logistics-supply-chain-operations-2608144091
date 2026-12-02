import { expect, test } from '@playwright/test';

test('coordinator searches, adjusts and sees persisted stock after reload', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  // The initial unauthenticated /auth/me request legitimately returns 401.
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('coordinator@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Inventory' })).toBeVisible();
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  await page.getByLabel('Search SKU or item').fill('RM-1042');
  const row = page.getByRole('row').filter({ hasText: 'RM-1042' });
  await expect(row).toContainText('Aluminum coil');
  const before = Number(await row.locator('td').nth(3).innerText());
  await row.getByRole('button', { name: 'Adjust' }).click();
  await page.getByLabel('Quantity change (+ / −)').fill('1');
  await page.getByLabel('Adjustment reason').fill('Browser cycle count');
  await page.getByRole('button', { name: 'Save adjustment' }).click();
  await expect(page.getByText('Adjustment saved for RM-1042.')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('row').filter({ hasText: 'RM-1042' }).locator('td').nth(3)).toHaveText(String(before + 1));
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in to Northstar' })).toBeVisible();
  expect(errors).toEqual([]);
});
