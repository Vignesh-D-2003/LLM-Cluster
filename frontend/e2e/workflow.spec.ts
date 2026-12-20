import { test, expect } from '@playwright/test';

test('real document → training → export → offline inference workflow', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Welcome to your studio' })).toBeVisible();
  await page.getByLabel('Workspace password').fill('e2e-only-password-12345');
  await page.getByRole('button', { name: 'Enter workspace' }).click();
  await page.getByRole('button', { name: 'Create your first project' }).click();
  await page.getByLabel('Project name').fill('Knowledge lab');
  await page.getByRole('button', { name: 'Create project', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Start with your knowledge.' })).toBeVisible();
  await page.getByLabel('Upload documents').setInputFiles({ name: 'knowledge.txt', mimeType: 'text/plain', buffer: Buffer.from('hello world local model knowledge studio training '.repeat(10)) });
  await expect(page.getByRole('button', { name: 'Review text' })).toBeEnabled();
  await page.getByRole('button', { name: 'Review text' }).click();
  await page.getByLabel('Extracted text').fill('hello world local model knowledge studio training '.repeat(4));
  await page.getByRole('button', { name: 'Save text' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('navigation').getByRole('button', { name: 'Training' }).click();
  await page.getByLabel('Use cached model files only').check();
  await page.getByRole('button', { name: 'Start training' }).click();
  await expect(page.getByRole('status')).toContainText('Training queued');
  // A refresh must not lose the persistent job or project.
  await page.reload();
  await page.getByRole('navigation').getByRole('button', { name: 'Models' }).click();
  await expect(page.getByRole('link', { name: 'Download ZIP' })).toBeVisible({ timeout: 120_000 });
  const downloaded = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download ZIP' }).click();
  const download = await downloaded;
  expect(download.suggestedFilename()).toMatch(/^studio-model-.*\.zip$/);
  expect(await download.failure()).toBeNull();
  await page.getByRole('button', { name: 'Try model' }).click();
  await page.getByLabel('Your prompt').fill('hello world');
  await page.getByLabel('Maximum new tokens').fill('8');
  await page.getByRole('button', { name: 'Generate', exact: true }).click();
  await expect(page.locator('.response-area .badge')).toHaveText('succeeded', { timeout: 90_000 });
  await expect(page.locator('.response-area pre')).toBeVisible();
  await page.getByRole('navigation').getByRole('button', { name: 'Overview' }).click();
  await page.screenshot({ path: 'test-results/overview-desktop.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('navigation').getByRole('button', { name: 'Dataset' }).click();
  await page.screenshot({ path: 'test-results/dataset-mobile.png', fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.getByRole('navigation').getByRole('button', { name: 'Settings' }).click();
  await page.getByRole('button', { name: 'Sign out', exact: true }).last().click();
  await expect(page.getByRole('heading', { name: 'Welcome to your studio' })).toBeVisible();
  expect(errors).toEqual([]);
});

test('authentication errors and protected endpoints', async ({ page, request }) => {
  expect((await request.get('/api/projects')).status()).toBe(401);
  await page.goto('/');
  await page.getByLabel('Workspace password').fill('incorrect');
  await page.getByRole('button', { name: 'Enter workspace' }).click();
  await expect(page.getByRole('alert')).toContainText('Incorrect password');
});
