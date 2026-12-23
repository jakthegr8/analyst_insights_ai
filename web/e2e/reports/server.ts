import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import type { Page, Request, Route } from '@playwright/test';

import type { StreamEvent, Turn } from '../../src/app/core/api.types';
import { SESSION, TURN } from '../../src/app/shared/report-viewer/sample-replies';

/** What a route of the API replies: a value as JSON, or a function that answers itself. */
type Reply = object | ((route: Route, request: Request) => Promise<void>);

/**
 * Answers for the server. A key is a method and a path (`GET /api/reports`). A call with no
 * reply here gets 500, so that no test depends on a route by accident.
 */
export async function answerForTheServer(page: Page, replies: Record<string, Reply>): Promise<void> {
  const all: Record<string, Reply> = {
    'GET /api/session': SESSION,
    'GET /api/starters': { items: [] },
    ...replies,
  };
  await page.route('**/api/**', async (route, request) => {
    const reply = all[`${request.method()} ${new URL(request.url()).pathname}`];
    if (typeof reply === 'function') return reply(route, request);
    if (reply) return route.fulfill({ json: reply });
    return refuse(500, 'service_problem')(route);
  });
}

export function refuse(status: number, code: string) {
  return (route: Route) =>
    route.fulfill({ status, json: { error: { code, message: 'Text of the server.' } } });
}

/** The PDF of a report of the fixture set. */
export function pdf(documentId: string) {
  const path = join(__dirname, `../../../fixtures/store/raw/reports/${documentId}.pdf`);
  return (route: Route) =>
    route.fulfill({ contentType: 'application/pdf', body: readFileSync(path) });
}

/** The two replies of a turn: accepted, then its events up to `done`. Keeps what was sent. */
export function turnReplies(turn: Turn, sent: unknown[] = []): Record<string, Reply> {
  const events: StreamEvent[] = [
    { event: 'status', data: { step: 'searching' } },
    ...turn.sources.map((data) => ({ event: 'source' as const, data })),
    ...turn.blocks.map((data) => ({ event: 'block' as const, data })),
    ...(turn.decline ? [{ event: 'decline' as const, data: turn.decline }] : []),
    { event: 'done', data: turn },
  ];
  const body = events
    .map(({ event, data }, i) => `id: ${i + 1}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    .join('');
  return {
    'POST /api/turns': async (route, request) => {
      sent.push(request.postDataJSON());
      const { turn_id, conversation_id } = TURN;
      await route.fulfill({ status: 202, json: { turn_id, conversation_id } });
    },
    [`GET /api/turns/${TURN.turn_id}/events`]: (route: Route) =>
      route.fulfill({ contentType: 'text/event-stream', body }),
  };
}
