import type { Page } from '@playwright/test';

/** Opens a screen as a sample user, through the development sign-in. */
export async function open(page: Page, route: string, user = 'p01'): Promise<void> {
  await page.goto(`/dev/login?as=${user}&next=${encodeURIComponent(`/#${route}`)}`);
}

/** Keeps the body of every turn that the page asks for. */
export function sentTurns(page: Page): Record<string, unknown>[] {
  const sent: Record<string, unknown>[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/turns')) {
      sent.push(request.postDataJSON() as Record<string, unknown>);
    }
  });
  return sent;
}
