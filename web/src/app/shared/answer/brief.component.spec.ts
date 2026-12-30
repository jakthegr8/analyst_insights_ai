import { ComponentFixture, TestBed } from '@angular/core/testing';

import { Brief } from '../../core/api.types';
import { AskEvent } from './ask-box.component';
import { BriefComponent } from './brief.component';
import { brief } from './samples';
import { UtcPipe } from './utc.pipe';

describe('BriefComponent', () => {
  let fixture: ComponentFixture<BriefComponent>;
  let page: HTMLElement;

  const parts = (id: string) => [
    ...page.querySelectorAll<HTMLElement>(`[data-testid="${id}"]`),
  ];
  const text = (part?: Element | null) => part?.textContent?.replace(/\s+/g, ' ').trim();

  function show(inputs: { brief?: Brief | null; failed?: boolean; busy?: boolean }): void {
    fixture = TestBed.createComponent(BriefComponent);
    page = fixture.nativeElement;
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
    fixture.detectChanges();
  }

  beforeEach(() => {
    TestBed.configureTestingModule({ declarations: [BriefComponent, UtcPipe] });
  });

  it('The brief on the empty ask screen: lists the items in the order of the reply, each with its date', () => {
    show({ brief });
    const panel = parts('brief')[0];
    const heading = page.querySelector('h2');
    expect(text(heading)).toBe('Latest on my names');
    expect(panel.getAttribute('aria-labelledby')).toBe(heading?.id ?? '');
    const items = parts('brief-item');
    expect(items.map((item) => text(item.querySelector('.meta')))).toEqual([
      '26 Sep 2025',
      '19 Sep 2025',
    ]);
    expect(items.map((item) => text(item.querySelector('p')))).toEqual(
      brief.items.map((item) => item.text),
    );
    // The first item comes from a report, the second from a list: it has no link.
    expect(parts('brief-report').map((link) => [text(link), link.getAttribute('href')])).toEqual([
      ['Open the report', '#/reports/RPT000124'],
    ]);
    expect(items[1].querySelector('a')).toBeNull();
    // The name of a chip is its question alone: the sparkles are decoration.
    expect(parts('brief-question').map(text)).toEqual([
      'Why did the price target on Sample Rail Co. change?',
      'What is the model score of Sample Rail Holdings Co.?',
    ]);
    expect(parts('brief-question')[0].querySelector('svg')?.getAttribute('aria-hidden')).toBe(
      'true',
    );
  });

  it('The brief on the empty ask screen: an item with no question has no chip, and a text of the server is no markup', () => {
    const item = { ...brief.items[0], text: '<img src=x onerror=alert(1)>', question: null };
    show({ brief: { ...brief, items: [item] } });
    expect(text(parts('brief-item')[0].querySelector('p'))).toBe('<img src=x onerror=alert(1)>');
    expect(page.querySelector('img')).toBeNull();
    expect(parts('brief-question')).toEqual([]);
    expect(parts('brief-report').length).toBe(1);
  });

  it('A question of the brief: the chip gives the question to the screen', () => {
    show({ brief });
    const asked: AskEvent[] = [];
    fixture.componentInstance.ask.subscribe((event) => asked.push(event));
    parts('brief-question')[1].click();
    expect(asked).toEqual([{ text: 'What is the model score of Sample Rail Holdings Co.?' }]);
  });

  it('A question of the brief: no question goes out while the screen cannot send one', () => {
    show({ brief, busy: true });
    const asked: AskEvent[] = [];
    fixture.componentInstance.ask.subscribe((event) => asked.push(event));
    const chip = parts('brief-question')[0];
    expect(chip.getAttribute('aria-disabled')).toBe('true');
    chip.click();
    expect(asked).toEqual([]);
  });

  it('The list of the user is empty: one line with a link to the coverage screen, and no item', () => {
    show({ brief: { has_names: false, items: [], restricted: [] } });
    expect(text(page.querySelector('h2'))).toBe('Latest on my names');
    const line = parts('brief-empty')[0];
    expect(text(line)).toBe(
      'Your list "My names" is empty. Add companies on Coverage and ratings',
    );
    expect(line.querySelector('a')?.getAttribute('href')).toBe('#/coverage');
    expect(parts('brief-item')).toEqual([]);
    expect(page.querySelector('ul')).toBeNull();
  });

  it('A restricted name in the brief: the ticker with "restricted, not shown", and nothing else of the company', () => {
    show({ brief: { has_names: true, items: [], restricted: ['ZZPL', 'ZZBK'] } });
    expect(parts('brief-restricted').map(text)).toEqual([
      'ZZPL: restricted, not shown',
      'ZZBK: restricted, not shown',
    ]);
    // The heading and the two lines, and nothing else.
    expect(parts('brief')[0].children.length).toBe(3);
    expect(page.querySelector('a, button')).toBeNull();
  });

  it('The brief cannot be loaded: one line, and no item', () => {
    show({ failed: true });
    expect(text(parts('brief-failed')[0])).toBe('The brief could not be loaded.');
    expect(text(page.querySelector('h2'))).toBe('Latest on my names');
    // The heading and the line, and nothing else.
    expect(parts('brief')[0].children.length).toBe(2);
  });

  it('shows no panel before the brief is there, and none for a brief with nothing to show', () => {
    show({});
    expect(parts('brief')).toEqual([]);
    show({ brief: { has_names: true, items: [], restricted: [] } });
    expect(parts('brief')).toEqual([]);
  });
});
