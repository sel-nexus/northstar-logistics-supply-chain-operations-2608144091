import { expect, test } from './support';

test('protected navigation, sign in, restored session and sign out use the backend identity', async ({ page }) => {
  const initialSession = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/me');
  await page.goto('/orders');
  expect((await initialSession).status()).toBe(401);
  await expect(page).toHaveURL(/\/login$/);

  await page.getByLabel('Demo account').selectOption('manager@example.com');
  const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const response = await login;
  expect(response.ok()).toBeTruthy();
  const { user } = await response.json();
  expect(user).toMatchObject({ email: 'manager@example.com', role: 'manager' });
  expect(user.name).toBeTruthy();
  await expect(page).toHaveURL(/\/inventory$/);
  await expect(page.locator('.user-name')).toContainText(user.name);

  const restored = page.waitForResponse(result => new URL(result.url()).pathname === '/api/v1/auth/me' && result.ok());
  await page.reload();
  expect(await (await restored).json()).toMatchObject(user);
  await expect(page.locator('.user-name')).toContainText(user.name);
  const logout = page.waitForResponse(result => new URL(result.url()).pathname === '/api/v1/auth/logout' && result.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign out' }).click();
  expect((await logout).status()).toBe(204);
  await expect(page).toHaveURL(/\/login$/);
});

test('signing out from audit does not restore the session on reload', async ({ page }) => {
  await page.goto('/audit');
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('link', { name: 'Audit' }).click();
  await expect(page).toHaveURL(/\/audit$/);
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/\/login$/);
  const afterLogout = page.waitForResponse(result => new URL(result.url()).pathname === '/api/v1/auth/me');
  await page.reload();
  expect((await afterLogout).status()).toBe(401);
  await expect(page).toHaveURL(/\/login$/);
});

test('incorrect credentials show the backend rejection without signing in', async ({ page, allowLogin401 }) => {
  allowLogin401();
  await page.goto('/login');
  await page.getByLabel('Demo account').selectOption('manager@example.com');
  await page.getByLabel('Password').fill('incorrect-password');
  const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const response = await login;
  expect(response.status()).toBe(401);
  const body = await response.json();
  expect(body.detail).toBe('Invalid email or password');
  await expect(page.getByRole('alert')).toHaveText(body.detail);
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('button', { name: 'Sign out' })).toHaveCount(0);
});
