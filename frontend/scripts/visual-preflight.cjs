const { chromium } = require('@playwright/test');
const fs = require('node:fs/promises');
const path = require('node:path');

// Run against the already-started frontend and backend, using an isolated seed.
async function main() {
  const base = process.env.E2E_BASE_URL || 'http://127.0.0.1:5173';
  const output = process.env.E2E_VISUAL_DIR || 'test-results/visual-preflight';
  await fs.mkdir(output, { recursive: true });
  const browser = await chromium.launch({ channel: 'chromium' });
  try {
    for (const [name, viewport] of Object.entries({ desktop: { width: 1440, height: 900 }, mobile: { width: 390, height: 844 } })) {
      const context = await browser.newContext({ viewport });
      try {
        const page = await context.newPage();
        const errors = [];
        page.on('pageerror', error => errors.push(`pageerror: ${error.message}`));
        page.on('console', message => {
          if (message.type() === 'error' && !(message.location().url.includes('/api/v1/auth/me') && /^Failed to load resource: the server responded with a status of 401\b/.test(message.text()))) errors.push(`console: ${message.text()} (${message.location().url})`);
        });
        page.on('requestfailed', request => errors.push(`requestfailed: ${request.url()} ${request.failure()?.errorText}`));
        const cdp = await context.newCDPSession(page);
        async function capture(state) {
          await page.evaluate(() => document.fonts.ready);
          await page.screenshot({ path: path.join(output, `${name}-${state}.png`), fullPage: true });
          const accessibility = await cdp.send('Accessibility.getFullAXTree');
          const details = await page.evaluate(() => {
            const nodes = [document.body, ...document.querySelectorAll('h1, h2, button, input, select')];
            return {
              viewport: { width: innerWidth, height: innerHeight },
              documentWidth: document.documentElement.scrollWidth,
              horizontalOverflow: document.documentElement.scrollWidth > innerWidth,
              fonts: [...document.fonts].map(font => ({ family: font.family, status: font.status })),
              styles: nodes.map(node => {
                const style = getComputedStyle(node);
                return { element: node.tagName, text: (node.textContent || '').trim().slice(0, 100), fontFamily: style.fontFamily, fontSize: style.fontSize, fontWeight: style.fontWeight, color: style.color, backgroundColor: style.backgroundColor, lineHeight: style.lineHeight };
              }),
            };
          });
          const html = await page.content();
          await fs.writeFile(path.join(output, `${name}-${state}.txt`), `DETAILS\n${JSON.stringify(details, null, 2)}\n\nACCESSIBILITY TREE (CDP)\n${JSON.stringify(accessibility, null, 2)}\n\nHTML\n${html}\n`);
        }
        await page.goto(`${base}/login`);
        await page.getByRole('heading', { name: 'Sign in to Northstar' }).waitFor();
        await capture('login');
        await page.getByLabel('Demo account').selectOption('coordinator@example.com');
        const login = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login' && response.request().method() === 'POST');
        await page.getByRole('button', { name: 'Sign in' }).click();
        if (!(await login).ok()) throw new Error('Login failed');
        await page.getByRole('row').filter({ hasText: 'RM-1042' }).waitFor();
        await capture('working');
        const empty = page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/inventory' && new URL(response.url()).searchParams.get('search') === 'NO-SUCH-SKU-E2E');
        await page.getByLabel('Search SKU or item').fill('NO-SUCH-SKU-E2E');
        const response = await empty;
        if (!response.ok() || (await response.json()).items.length !== 0) throw new Error('Expected a real empty inventory response');
        await page.getByText('No stock positions match these filters.').waitFor();
        await capture('empty');
        if (errors.length) throw new Error(errors.join('\n'));
      } finally { await context.close(); }
    }
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
