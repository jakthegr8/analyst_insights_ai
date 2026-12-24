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

  /** The body of the request that a question sends. */
  function asked(): unknown {
    TestBed.inject(TurnRunnerService).run({ origin: 'ask', question: QUESTION }).subscribe();
    return TestBed.inject(HttpTestingController).expectOne('/api/turns').request.body;
  }

  afterEach(() => localStorage.clear());

  it('starts on: the chips show under a heading row with the switch', () => {
    show();
    expect(chips()).toEqual([suggestion.text]);
    expect(state()).toBeUndefined();
    expect(box().type).toBe('checkbox');
    expect(box().getAttribute('role')).toBe('switch');
    expect(box().checked).toBeTrue();
    expect(box().labels?.[0].textContent?.trim()).toBe('Suggestions');
    expect(box().closest('.head')?.querySelector('h3')?.textContent).toBe('Suggested follow-ups');
    expect(asked()).toEqual({ origin: 'ask', question: QUESTION });
  });

  it('The user turns the suggestions off', () => {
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
    show({ items: [] });
    expect(part('suggestions')).toBeNull();
  });

  it('The user turns the suggestions on again', () => {
    localStorage.setItem('aia.suggestions', 'off');
    show({ items: [] });
    flip();
    expect(box().checked).toBeTrue();
    expect(state()).toBe('Suggestions are on. The next answer shows them.');
    expect(localStorage.getItem('aia.suggestions')).toBe('on');
  });
});
