import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { fakeAsync, TestBed, tick } from '@angular/core/testing';

import { block, eventsOf, notice, QUESTION, turn, TURN_ID } from '../shared/answer/samples';
import { ShownTurn, TurnRunnerService } from './turn-runner.service';
import { TurnStreamService } from './turn-stream.service';

/** Stands in for the `EventSource` of the browser. */
class FakeEventSource extends EventTarget {
  static readonly CLOSED = 2;
  static all: FakeEventSource[] = [];
  readyState = 1;

  constructor(readonly url: string) {
    super();
    FakeEventSource.all.push(this);
  }

  close(): void {
    this.readyState = 2;
  }

  send(event: string, data: unknown, id: number): void {
    this.dispatchEvent(
      new MessageEvent(event, { data: JSON.stringify(data), lastEventId: String(id) }),
    );
  }

  /** `closed`: the reply was not 200. Otherwise the browser connects again by itself. */
  fail(closed: boolean): void {
    this.readyState = closed ? 2 : 0;
    this.dispatchEvent(new Event('error'));
  }
}

describe('TurnStreamService and TurnRunnerService', () => {
  const real = window.EventSource;
  let http: HttpTestingController;

  beforeEach(() => {
    FakeEventSource.all = [];
    window.EventSource = FakeEventSource as unknown as typeof EventSource;
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => (window.EventSource = real));

  it('parses each event, and completes and closes on done', () => {
    const seen: string[] = [];
    let completed = false;
    TestBed.inject(TurnStreamService)
      .open(TURN_ID)
      .subscribe({ next: ({ event }) => seen.push(event), complete: () => (completed = true) });
    const [source] = FakeEventSource.all;
    expect(source.url).toBe(`/api/turns/${TURN_ID}/events`);
    eventsOf(turn()).forEach(({ event, data }, at) => source.send(event, data, at + 1));
    expect(seen).toEqual([
      'status',
      'source_line',
      'source',
      'block',
      'block',
      'suggestions',
      'done',
    ]);
    expect(completed).toBeTrue();
    expect(source.readyState).toBe(FakeEventSource.CLOSED);
  });

  it('goes on after the last event when a lost connection is opened again', fakeAsync(() => {
    const seen: unknown[] = [];
    const open = TestBed.inject(TurnStreamService)
      .open(TURN_ID)
      .subscribe(({ data }) => seen.push(data));
    FakeEventSource.all[0].send('block', block(), 1);
    FakeEventSource.all[0].fail(true);
    tick(2000);
    // The new connection starts from the first event.
    FakeEventSource.all[1].send('block', block(), 1);
    FakeEventSource.all[1].send('block', notice, 2);
    expect(seen).toEqual([block(), notice]);
    open.unsubscribe();
    expect(FakeEventSource.all[1].readyState).toBe(FakeEventSource.CLOSED);
  }));

  it('lets the last event through when a lost connection is opened again', fakeAsync(() => {
    const seen: string[] = [];
    let completed = false;
    TestBed.inject(TurnStreamService)
      .open(TURN_ID)
      .subscribe({ next: ({ event }) => seen.push(event), complete: () => (completed = true) });
    for (const id of [1, 2, 3]) FakeEventSource.all[0].send('block', block(), id);
    FakeEventSource.all[0].fail(true);
    tick(2000);
    // The server no longer holds the turn: the new connection gives one `done`, with identifier 1.
    FakeEventSource.all[1].send('done', turn(), 1);
    expect(seen).toEqual(['block', 'block', 'block', 'done']);
    expect(completed).toBeTrue();
    expect(FakeEventSource.all[1].readyState).toBe(FakeEventSource.CLOSED);
  }));

  it('leaves a connection that the browser itself opens again', fakeAsync(() => {
    TestBed.inject(TurnStreamService).open(TURN_ID).subscribe();
    FakeEventSource.all[0].fail(false);
    tick(10_000);
    expect(FakeEventSource.all.length).toBe(1);
    FakeEventSource.all[0].send('done', turn(), 1);
  }));

  function start(): { shown: ShownTurn[]; ended: () => boolean } {
    const shown: ShownTurn[] = [];
    let ended = false;
    TestBed.inject(TurnRunnerService)
      .run({ origin: 'ask', question: QUESTION })
      .subscribe({ next: (item) => shown.push(item), complete: () => (ended = true) });
    http
      .expectOne('/api/turns')
      .flush(
        { turn_id: TURN_ID, conversation_id: turn().conversation_id },
        { status: 202, statusText: 'Accepted' },
      );
    return { shown, ended: () => ended };
  }

  it('folds the events into the turn', () => {
    const { shown, ended } = start();
    expect(shown[0].status).toBe('running');
    expect(shown[0].question).toBe(QUESTION);
    const events = eventsOf(turn());
    events.slice(0, -1).forEach(({ event, data }, at) => {
      FakeEventSource.all[0].send(event, data, at + 1);
    });
    const last = shown.at(-1);
    expect(last?.step).toBe('checks');
    expect(last?.source_line).toBe(turn().source_line);
    expect(last?.sources).toEqual(turn().sources);
    expect(last?.blocks).toEqual(turn().blocks);
    expect(last?.suggestions).toEqual(turn().suggestions);
    FakeEventSource.all[0].send('done', turn(), events.length);
    expect(shown.at(-1)).toEqual(turn());
    expect(ended()).toBeTrue();
  });

  it('The stream fails: the event failed ends the turn as failed', () => {
    const { shown, ended } = start();
    FakeEventSource.all[0].send(
      'failed',
      { error: { code: 'service_problem', message: 'The service cannot reply.' } },
      1,
    );
    expect(shown.at(-1)?.status).toBe('failed');
    expect(ended()).toBeTrue();
  });

  it('The stream fails: 3 tries that open nothing end the turn as failed', fakeAsync(() => {
    const { shown, ended } = start();
    for (const at of [0, 1, 2]) {
      expect(shown.at(-1)?.status).toBe('running');
      FakeEventSource.all[at].fail(true);
      tick(2000);
    }
    expect(FakeEventSource.all.length).toBe(3);
    expect(shown.at(-1)?.status).toBe('failed');
    expect(ended()).toBeTrue();
    http.expectOne(`/api/turns/${TURN_ID}`).flush(null, { status: 404, statusText: 'Not Found' });
  }));
});
