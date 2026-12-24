import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';

import { SuggestionsService } from '../../core/suggestions.service';
import { TurnRunnerService } from '../../core/turn-runner.service';
import { TurnStreamService } from '../../core/turn-stream.service';
import { AnswerModule } from './answer.module';
import { QUESTION, suggestion } from './samples';
import { SuggestionsComponent } from './suggestions.component';

describe('aia-suggestions: the switch', () => {
  let fixture: ComponentFixture<SuggestionsComponent>;
  let page: HTMLElement;

  const part = (id: string) => page.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  const box = () => part('suggestions-switch') as HTMLInputElement;
  const state = () => part('suggestions-state')?.textContent?.replace(/\s+/g, ' ').trim();
  const note = () => part('suggestions-note')?.textContent?.replace(/\s+/g, ' ').trim();
  const NOTE = 'Suggestions are on. An answer can take a little longer to finish.';
  /** The browser keeps the choice "on": the user turned the suggestions on at an earlier visit. */
  const keepOn = () => localStorage.setItem('aia.suggestions', 'on');
  const chips = () =>
    [...page.querySelectorAll('.chips button')].map((chip) => chip.textContent?.trim());

  /** Starts the application. The service reads what the browser keeps at this moment. */
  function start(): void {
    TestBed.configureTestingModule({
      imports: [AnswerModule],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: TurnStreamService, useValue: { open: () => new Subject() } },
      ],
    });
  }

  function show(inputs: Record<string, unknown> = {}): void {
    start();
    fixture = TestBed.createComponent(SuggestionsComponent);
    for (const [name, value] of Object.entries({ items: [suggestion], ...inputs })) {
      fixture.componentRef.setInput(name, value);
    }
    page = fixture.nativeElement;
    fixture.detectChanges();
  }

  function flip(): void {
    box().click();
    fixture.detectChanges();
  }

  /** The fade of the note ends. */
  function fade(): void {
    part('suggestions-note')?.dispatchEvent(new Event('animationend'));
    fixture.detectChanges();
  }

  /** The body of the request that a question sends. */
  function asked(): unknown {
    TestBed.inject(TurnRunnerService).run({ origin: 'ask', question: QUESTION }).subscribe();
    return TestBed.inject(HttpTestingController).expectOne('/api/turns').request.body;
  }

  afterEach(() => localStorage.clear());

  it('A suggestion shows sparkles before its text', () => {
    keepOn();
    show();
    const chip = page.querySelector('.chips button')!;
    const spark = chip.querySelector('svg.spark')!;
    expect(chip.firstElementChild).toBe(spark);
    // The picture is decoration: the name of the chip is its text alone.
    expect(spark.getAttribute('aria-hidden')).toBe('true');
    expect(chips()).toEqual([suggestion.text]);
  });

  it('A first visit has the suggestions off', () => {
    show();
    expect(TestBed.inject(SuggestionsService).on).toBeFalse();
    expect(box().checked).toBeFalse();
    expect(chips()).toEqual([]);
    expect(state()).toBe('Suggestions are off.');
    expect(note()).toBeUndefined();
    // The browser keeps nothing until the user makes a choice.
    expect(localStorage.getItem('aia.suggestions')).toBeNull();
    expect(asked()).toEqual({ origin: 'ask', question: QUESTION, suggestions: false });
  });

  it('The user turns the suggestions on and sees a note on speed', () => {
    show();
    flip();
    expect(box().checked).toBeTrue();
    expect(localStorage.getItem('aia.suggestions')).toBe('on');
    expect(note()).toBe(NOTE);
    expect(part('suggestions-note')?.getAttribute('role')).toBe('status');
    expect(chips()).toEqual([suggestion.text]);
    expect(asked()).toEqual({ origin: 'ask', question: QUESTION });
    fade(); // The note dissolves, and the page holds it no more.
    expect(note()).toBeUndefined();
    expect(chips()).toEqual([suggestion.text]);
    flip(); // Off takes the note away at once, and on shows it again.
    flip();
    expect(note()).toBe(NOTE);
    flip();
    expect(note()).toBeUndefined();
    expect(state()).toBe('Suggestions are off.');
  });

  it('The choice "on" is kept: the chips show under a heading row with the switch', () => {
    keepOn();
    show();
    expect(chips()).toEqual([suggestion.text]);
    expect(state()).toBeUndefined();
    expect(note()).withContext('the note is for the moment of the change').toBeUndefined();
    expect(box().type).toBe('checkbox');
    expect(box().getAttribute('role')).toBe('switch');
    expect(box().checked).toBeTrue();
    expect(box().labels?.[0].textContent?.trim()).toBe('Suggestions');
    expect(box().closest('.head')?.querySelector('h3')?.textContent).toBe('Suggested follow-ups');
    expect(asked()).toEqual({ origin: 'ask', question: QUESTION });
  });

  it('The user turns the suggestions off', () => {
    keepOn();
    show();
    flip();
    expect(chips()).toEqual([]);
    expect(state()).toBe('Suggestions are off.');
    expect(box().checked).toBeFalse();
    expect(localStorage.getItem('aia.suggestions')).toBe('off');
    flip(); // The turn holds its suggestions: they show again.
    expect(chips()).toEqual([suggestion.text]);
    expect(state()).toBeUndefined();
    expect(localStorage.getItem('aia.suggestions')).toBe('on');
  });

  it('A question with the suggestions off', () => {
    keepOn();
    show();
    flip();
    expect(asked()).toEqual({ origin: 'ask', question: QUESTION, suggestions: false });
  });

  it('The page is opened again with the suggestions off', () => {
    localStorage.setItem('aia.suggestions', 'off');
    show();
    expect(TestBed.inject(SuggestionsService).on).toBeFalse();
    expect(box().checked).toBeFalse();
    expect(chips()).toEqual([]);
    expect(state()).toBe('Suggestions are off.');
    expect(asked()).toEqual({ origin: 'ask', question: QUESTION, suggestions: false });
  });

  it('A turn that runs with the suggestions off: the row waits for the end of the turn', () => {
    localStorage.setItem('aia.suggestions', 'off');
    show({ items: [], ended: false });
    expect(part('suggestions')).toBeNull();
    fixture.componentRef.setInput('ended', true);
    fixture.detectChanges();
    expect(state()).toBe('Suggestions are off.');
  });

  it('A turn with no suggestion while the switch is on: shows nothing', () => {
    keepOn();
    show({ items: [] });
    expect(part('suggestions')).toBeNull();
  });

  it('The user turns the suggestions on again', () => {
    localStorage.setItem('aia.suggestions', 'off');
    show({ items: [] });
    flip();
    expect(box().checked).toBeTrue();
    expect(localStorage.getItem('aia.suggestions')).toBe('on');
    // The turn holds no suggestion. The row stays: first the note, then the line in its place.
    // The two begin with the same sentence, so they never show together.
    expect(note()).toBe(NOTE);
    expect(state()).toBeUndefined();
    fade();
    expect(note()).toBeUndefined();
    expect(state()).toBe('Suggestions are on. The next answer shows them.');
    expect(box().checked).toBeTrue();
  });
});
