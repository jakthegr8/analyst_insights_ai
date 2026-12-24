import type { Locator, Page } from '@playwright/test';

import { openAs } from '../ask/server';
import { expect } from '../support/app';

/** Signs in through the development sign-in route and opens a screen in the chat view. */
export async function openChat(page: Page, name: string, route = '/chat'): Promise<void> {
  await openAs(page, name, route);
  if (route.startsWith('/chat')) {
    await expect(page.locator('[data-screen]')).toHaveAttribute('data-screen', 'chat');
  }
}

/** Asks on the chat screen and waits for the end of the turn, which is the last of the thread. */
export async function askInChat(page: Page, question: string): Promise<Locator> {
  await page.getByTestId('question').fill(question);
  await page.getByTestId('question').press('Enter');
  const turn = page.locator('.turn').last();
  await expect(turn.getByTestId('asked')).toHaveText(question);
  await expect(turn.getByTestId('saved')).toBeVisible();
  return turn;
}

/**
 * The link of a conversation in the side bar. `address`: an address with the conversation.
 * Not the link with a given title: two tests of one user can ask the same question.
 */
export function conversationLink(page: Page, address: string): Locator {
  const id = /conversation=([0-9a-f-]{36})/.exec(address)?.[1];
  return page.getByTestId('conversations').locator(`a[href$="conversation=${id}"]`);
}

/**
 * Watches the parts of the frame from now on. The answer gives the largest distance that one of
 * them scrolled to the side: a focus in a part that slides in must not move the thread.
 */
export async function watchSideScroll(page: Page): Promise<() => Promise<number>> {
  await page.evaluate(() => {
    const seen = window as unknown as { aiaMoved: number };
    seen.aiaMoved = 0;
    const sample = () => {
      for (const part of document.querySelectorAll('mat-sidenav-container, mat-sidenav-content')) {
        seen.aiaMoved = Math.max(seen.aiaMoved, Math.abs(part.scrollLeft));
      }
      requestAnimationFrame(sample);
    };
    sample();
  });
  return () => page.evaluate(() => (window as unknown as { aiaMoved: number }).aiaMoved);
}

/** The names of the animations that run on the part. `none`: it rests. */
export function motion(part: Locator): Promise<string> {
  return part.evaluate((element) => getComputedStyle(element).animationName);
}
