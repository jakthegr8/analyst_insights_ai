import type { Page, Route } from '@playwright/test';

import type { SessionState, Turn } from '../../src/app/core/api.types';
import {
  conversation,
  eventsOf,
  session as signedIn,
  starter,
  turn as answered,
  TURN_ID,
} from '../../src/app/shared/answer/samples';

export interface Server {
  /** The session, or `null`: nobody is signed in. A test may change it. */
  session: SessionState | null;
  /** How the next turns end. */
  turn: Turn;
  /** The body of each `createTurn` call. */
  asked: Record<string, unknown>[];
  /** The method and the path of each other changing call, with its body. */
  sent: { call: string; body: unknown }[];
}

const json = (route: Route, status: number, body: unknown, headers = {}) =>
  route.fulfill({ status, json: body, headers });

const error = (code: string) => ({ error: { code, message: 'A fixed text.' } });

/**
 * Answers for the server with replies of contracts/openapi.yaml, typed by its description.
 * A test that calls it moves to the real server when the routes exist.
 */
export async function answerForTheServer(page: Page, given: Partial<Server> = {}): Promise<Server> {
  const server: Server = { session: signedIn, turn: answered(), asked: [], sent: [], ...given };

  await page.route('**/api/**', async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const call = `${request.method()} ${path}`;
    const body: unknown = request.postDataJSON();
    if (request.method() !== 'GET' && path !== '/api/turns') server.sent.push({ call, body });

    if (call === 'POST /api/session') {
      server.session = signedIn;
      return json(route, 200, signedIn);
    }
    if (call === 'DELETE /api/session') {
      server.session = null;
      return route.fulfill({ status: 204 });
    }
    if (!server.session) return json(route, 401, error('not_signed_in'));

    switch (call) {
      case 'GET /api/session':
        return json(route, 200, server.session);
      case 'POST /api/session/password':
        return route.fulfill({ status: 204 });
      case 'GET /api/starters':
        return json(route, 200, { items: [starter] });
      case 'GET /api/conversations':
        return json(route, 200, { items: server.asked.length ? [conversation] : [] });
      case 'GET /api/companies':
        return json(route, 200, {
          items: [{ company_key: 'ZZRL:XZZA', name: 'Sample Rail Co.', ticker: 'ZZRL' }],
        });
      case 'POST /api/turns': {
        server.asked.push(body as Record<string, unknown>);
        const { turn_id, conversation_id } = server.turn;
        return json(route, 202, { turn_id, conversation_id });
      }
      case `GET /api/turns/${TURN_ID}/events`:
        return route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body: eventsOf(server.turn)
            .map(({ event, data }, at) => {
              return `id: ${at + 1}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
            })
            .join(''),
        });
      case `POST /api/turns/${TURN_ID}/feedback`:
      case `POST /api/turns/${TURN_ID}/copy`:
        return route.fulfill({ status: 204 });
      default:
        // The report screen belongs to session S8 and shows its own failed state.
        return json(route, 404, error('not_found'));
    }
  });
  return server;
}
