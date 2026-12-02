import { expect, test as base } from '@playwright/test';

// Chromium reports expected HTTP failures as console errors. Only explicitly
// expected HTTP responses are allowed; script errors and other failures fail.
const allowedAdjustmentPages = new WeakSet<string[]>();
const allowedLoginPages = new WeakSet<string[]>();
export const test = base.extend<{ browserErrors: string[]; allowAdjustment422: () => void; allowLogin401: () => void }>({
  allowLogin401: async ({ browserErrors: errors }, use) => {
    await use(() => { allowedLoginPages.add(errors); });
  },
  allowAdjustment422: async ({ browserErrors: _errors }, use) => {
    // The function is installed by the automatic listener fixture below.
    await use(() => { allowedAdjustmentPages.add(_errors); });
  },
  browserErrors: [async ({ page }, use) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(`pageerror: ${error.message}`));
    page.on('console', message => {
      if (message.type() !== 'error') return;
      const url = message.location().url;
      const text = message.text();
      const expectedHttpError = /^Failed to load resource: the server responded with a status of (401|422)\b/.test(text);
      const expected = expectedHttpError && ((/\/api\/v1\/auth\/me(?:\?|$)/.test(url) && /status of 401\b/.test(text)) ||
        (allowedLoginPages.has(errors) && /\/api\/v1\/auth\/login(?:\?|$)/.test(url) && /status of 401\b/.test(text)) ||
        (allowedAdjustmentPages.has(errors) && /\/api\/v1\/inventory\/\d+\/adjustments(?:\?|$)/.test(url) && /status of 422\b/.test(text)));
      if (!expected) errors.push(`console: ${text} (${url})`);
    });
    page.on('requestfailed', request => errors.push(`requestfailed: ${request.url()} ${request.failure()?.errorText}`));
    await use(errors);
    expect(errors, 'Unexpected browser errors').toEqual([]);
  }, { auto: true }],
});
export { expect };
