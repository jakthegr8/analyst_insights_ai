import { CONVERSATION_ID, turn } from '../../src/app/shared/answer/samples';
import { expect, test } from '../support/app';
import { openChat } from './chat';

// The keys of the microphone and of "Read aloud" (docs/specs/09-web-ui.md, "The keys of the
// voice"). It sends no question: the server takes 10 a minute for each user, and other tests need
// them. The conversation with two answers is a stand-in.

const QUESTION = 'What drives grain carloads at ZZRL?';

test('Space held speaks a question, R reads a text, and R with a number reads one of two', async ({
  page,
}) => {
  // A browser that hears the question while it listens, and a device with one voice.
  await page.addInitScript((question) => {
    class Recognition {
      static available = () => Promise.resolve('available');
      static install = () => Promise.resolve(true);
      onresult: ((event: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start(): void {
        const phrase = Object.assign([{ transcript: question }], { isFinal: true });
        this.onresult?.({ resultIndex: 0, results: [phrase] });
      }
      stop(): void {
        this.onend?.();
      }
      abort(): void {
        // Nothing runs.
      }
    }
    const voice = { name: 'Local', lang: 'en-US', localService: true };
    Object.defineProperty(window, 'speechSynthesis', {
      value: { getVoices: () => [voice], speak: () => undefined, cancel: () => undefined },
    });
    Object.assign(window, {
      SpeechRecognition: Recognition,
      webkitSpeechRecognition: undefined,
      SpeechSynthesisUtterance: class {},
    });
  }, QUESTION);
  await openChat(page, 'p04', '/reports/RPT000124');
  const box = page.getByTestId('question');
  const mic = page.getByTestId('mic');
  const read = page.getByTestId('read-aloud');

  await test.step('One text: R reads it, and stops it', async () => {
    await expect(read).toHaveCount(1);
    await page.keyboard.press('r');
    await expect(read).toHaveText('Stop reading');
    await page.keyboard.press('r');
    await expect(read).toHaveText('Read aloud');
  });

  await test.step('Space listens while it is held, longer than a click', async () => {
    await page.keyboard.down('Space');
    await expect(mic).toHaveAccessibleName('Stop listening');
    await page.waitForTimeout(400);
    await page.keyboard.down('Space'); // a held key repeats
    await expect(box).toHaveValue('');
    await page.keyboard.up('Space');
    await expect(mic).toHaveAccessibleName('Speak your question');
    await expect(box).toHaveValue(QUESTION);
    await expect(box).toBeFocused();
  });

  await test.step('A click does not leave the microphone on', async () => {
    await mic.click();
    await expect(mic).toHaveAccessibleName('Speak your question');
    await expect(page.getByTestId('mic-status')).toHaveText('Keep it pressed while you speak.');
  });

  await test.step('Two texts: R asks for a number', async () => {
    const turns = [turn(), turn({ turn_id: '5d2f7c1e-8a34-4b69-9c10-3e7f5a6b8d21' })];
    await page.route(`**/api/conversations/${CONVERSATION_ID}`, (route) =>
      route.fulfill({ json: { conversation_id: CONVERSATION_ID, turns } }),
    );
    await page.goto(`/#/chat?conversation=${CONVERSATION_ID}`);
    await expect(read).toHaveCount(2);
    await page.keyboard.press('r');
    await expect(page.getByTestId('read-which')).toHaveText('Read which one? Press 1 to 2.');
    await expect(read.nth(1)).toHaveAccessibleName('2 · Read aloud');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('read-which')).toBeHidden();
    await page.keyboard.press('r');
    await page.keyboard.press('2');
    await expect(read).toHaveText(['Read aloud', 'Stop reading']);
    await expect(page.getByTestId('read-which')).toBeHidden();
  });

  await test.step('A click in the answer, then R: no ring around the thread, until Tab moves there', async () => {
    const thread = page.getByTestId('thread');
    const ring = () => thread.evaluate((element) => getComputedStyle(element).outlineStyle);
    await thread.getByTestId('asked').last().click();
    await expect(thread).toBeFocused();
    await page.keyboard.press('r');
    await page.keyboard.press('1');
    await expect(read.first()).toHaveText('Stop reading');
    expect(await thread.evaluate((element) => element.matches(':focus-visible'))).toBe(true);
    expect(await ring()).toBe('none');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Shift+Tab');
    await expect(thread).toBeFocused();
    expect(await ring()).toBe('solid');
  });

  await test.step('In the question box: Space listens when it is empty, and types after that', async () => {
    await box.focus();
    await page.keyboard.down('Space');
    await expect(mic).toHaveAccessibleName('Stop listening');
    await page.keyboard.up('Space');
    await box.fill('Rating');
    await box.press('Space');
    await box.press('r');
    await expect(box).toHaveValue('Rating r');
    await box.press('Escape');
    await expect(page.locator('main')).toBeFocused();
  });
});
