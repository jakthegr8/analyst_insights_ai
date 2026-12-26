import { provideHttpClient } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';

import { AnswerModule } from './answer.module';
import { block, turn } from './samples';
import { TurnComponent } from './turn.component';

describe('aia-turn: the hint of a view tag', () => {
  let page: HTMLElement;

  const parts = (id: string) => [
    ...page.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`),
  ];

  function show(...blocks: ReturnType<typeof block>[]): void {
    TestBed.configureTestingModule({
      providers: [provideHttpClient()], imports: [AnswerModule] });
    const fixture = TestBed.createComponent(TurnComponent);
    fixture.componentRef.setInput('turn', turn({ blocks }));
    page = fixture.nativeElement;
    document.body.appendChild(page); // The styles of the part count only on the page.
    fixture.detectChanges();
  }

  afterEach(() => page.remove());

  it('A view tag explains itself', () => {
    show(
      // The firm view has no tag: one line of the answer names it.
      block({ seq: 1, view: 'firm', citations: [1] }),
      block({ seq: 2, text: 'What the company said.', view: 'management', citations: [1] }),
      block({ seq: 3, text: 'What a supplier said.', view: 'third_party', citations: [] }),
    );
    const tags = parts('view');
    const hints = parts('view-hint');
    expect(hints.map((hint) => hint.textContent?.trim())).toEqual([
      'Management view: what the management of the company said.',
      'Third-party view: a view from outside the firm and the company.',
    ]);
    // A screen reader hears the hint as the description of the tag.
    for (const [index, hint] of hints.entries()) {
      expect(hint.getAttribute('role')).toBe('tooltip');
      expect(hint.id).toMatch(/^view-hint-.+-\d+$/);
      expect(tags[index].getAttribute('aria-describedby')).toBe(hint.id);
      expect(tags[index].nextElementSibling).toBe(hint);
    }
    // The hint of the first tag shows by itself and dissolves. The others wait for the pointer.
    expect(hints.map((hint) => hint.classList.contains('intro'))).toEqual([true, false]);
    expect(getComputedStyle(hints[0]).animationName).toContain('hint-intro');
    expect(getComputedStyle(hints[1]).animationName).toBe('none');
    expect(getComputedStyle(hints[1]).visibility).toBe('hidden');
    // The hint takes no room: the sentence keeps its place.
    expect(getComputedStyle(hints[1]).position).toBe('absolute');
  });
});
