import { openAs } from '../ask/server';
import { expect, test } from '../support/app';

// The clock of the page is 26 Sep 2025, 09:00 UTC. The greeting goes by the time zone of the user.
for (const [timezoneId, greeting] of [
  ['America/Toronto', 'Good morning'], // 05:00
  ['Asia/Kolkata', 'Good afternoon'], // 14:30
  ['Asia/Tokyo', 'Good evening'], // 18:00
  ['Pacific/Honolulu', 'Good evening'], // 23:00
]) {
  test.describe(timezoneId, () => {
    test.use({ timezoneId });

    test(`The user is greeted by name: ${greeting}`, async ({ page }) => {
      await page.clock.setFixedTime('2025-09-26T09:00:00Z');
      await openAs(page, 'p01', '/ask');
      const { user } = await (await page.request.get('/api/session')).json();
      expect(user.display_name).not.toBe('');
      await expect(page.getByTestId('greeting')).toHaveText(`${greeting}, ${user.display_name}`);
      await openAs(page, 'p01', '/chat');
      await expect(page.getByTestId('greeting')).toHaveText(`${greeting}, ${user.display_name}`);
    });
  });
}
