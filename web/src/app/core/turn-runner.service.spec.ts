import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';

import { block, eventsOf, source, turn, TURN_ID } from '../shared/answer/samples';
import { ApiService } from './api.service';
import { StreamEvent } from './api.types';
import { ShownTurn, TurnRunnerService } from './turn-runner.service';
import { TurnStreamService } from './turn-stream.service';

/* The tests of `run` are with those of the stream, in turn-stream.service.spec.ts. */
describe('TurnRunnerService: a turn that a screen read late', () => {
  it('follows the turn from the first event of its stream, and counts it as running', () => {
    const events = new Subject<StreamEvent>();
    const open = jasmine.createSpy('open').and.returnValue(events);
    TestBed.configureTestingModule({
      providers: [
        { provide: ApiService, useValue: {} },
        { provide: TurnStreamService, useValue: { open } },
      ],
    });
    const runner = TestBed.inject(TurnRunnerService);
    const ended = jasmine.createSpy('ended');
    runner.ended.subscribe(ended);
    // The turn as it was read: its first block and its source were out already.
    const read = turn({
      status: 'running',
      blocks: [block()],
      sources: [source()],
      suggestions: [],
      record_saved_at: null,
    });
    const shown: ShownTurn[] = [];
    let completed = false;
    runner
      .follow(read)
      .subscribe({ next: (state) => shown.push(state), complete: () => (completed = true) });

    expect(open).toHaveBeenCalledOnceWith(TURN_ID);
    expect(runner.running).toBe(1);
    // The stream gives every event again, so no block and no source shows twice.
    expect(shown[0]).toEqual({ ...read, blocks: [], sources: [] });
    const all = eventsOf(turn());
    all.slice(0, -1).forEach((event) => events.next(event));
    expect(shown.at(-1)?.blocks).toEqual(turn().blocks);
    expect(shown.at(-1)?.sources).toEqual(turn().sources);
    expect(completed).toBeFalse();

    events.next(all.at(-1)!);
    events.complete();
    expect(shown.at(-1)).toEqual(turn());
    expect(completed).toBeTrue();
    expect(runner.running).toBe(0);
    expect(ended).toHaveBeenCalledTimes(1);
  });
});
