import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';

export default async function teardown() {
  // Let the test supervisor close its children before Playwright closes pipes.
  await mkdir(resolve('test-results'), { recursive: true });
  await writeFile(resolve('test-results/e2e-stop'), 'stop');
  for (let attempt = 0; attempt < 40; attempt++) {
    try { await fetch('http://127.0.0.1:8099/api/health'); }
    catch { await new Promise(r => setTimeout(r, 1000)); return; }
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error('The isolated test services did not shut down.');
}
