import { Type } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { By } from '@angular/platform-browser';
import { NoopAnimationsModule } from '@angular/platform-browser/animations';
import { Router, RouterLink, RouterModule } from '@angular/router';
import { of, Subject, throwError } from 'rxjs';

import { MyList } from '../core/api.types';
import { InViewModule } from '../core/in-view.directive';
import { PagerModule } from '../core/pager.component';
import { ShownTurn } from '../core/turn-runner.service';
import {
  COVERAGE,
  MY_LIST,
  PIPELINES,
  RAIL,
  SOURCE,
  TURN,
} from '../shared/report-viewer/sample-replies';
import {
  ANSWER_STUBS,
  page,
  serviceDoubles,
  StubAskBoxComponent,
  StubSourcesComponent,
  StubTurnComponent,
} from '../shared/report-viewer/testing';
import { CoverageComponent } from './coverage.component';

describe('CoverageComponent', () => {
  let doubles: ReturnType<typeof serviceDoubles>;
  let fixture: ComponentFixture<CoverageComponent>;

  const part = <T>(type: Type<T>) =>
    fixture.debugElement.query(By.directive(type))?.componentInstance as T;

  function open(): void {
    fixture = TestBed.createComponent(CoverageComponent);
    settle();
  }

  /** Runs what `ngModel` and the type-ahead put off. */
  function settle(): void {
    fixture.detectChanges();
    tick(300);
    fixture.detectChanges();
  }

  beforeEach(() => {
    doubles = serviceDoubles();
    doubles.api.getCoverage.and.returnValue(of(COVERAGE));
    doubles.api.getMyList.and.returnValue(of(MY_LIST));
    doubles.api.listStarters.and.returnValue(of({ items: [] }));
    doubles.runner.run.and.returnValue(of({ ...TURN, origin: 'coverage', scope: null }));
    TestBed.configureTestingModule({
      declarations: [CoverageComponent, ...ANSWER_STUBS],
      imports: [
        FormsModule,
        MatAutocompleteModule,
        NoopAnimationsModule,
        InViewModule,
        PagerModule,
        RouterModule.forRoot([]),
      ],
      providers: doubles.providers,
    });
  });

  it('A restricted row: shows the company, the ticker, the sector and no value', fakeAsync(() => {
    open();
    const [restricted, open_] = page(fixture).all('coverage-row').map(page(fixture).cells);
    expect(restricted).toEqual([
      'Sample Bank Co.',
      'ZZBK',
      'Banks',
      'Restricted',
      'Not shown',
      'Not shown',
      'Not shown',
      'Not shown',
      'Not shown',
    ]);
    expect(open_).toEqual([
      'Sample Rail Co.',
      'ZZRL',
      'Transportation',
      'Rating A',
      'USD 36.00',
      'USD 34.00',
      '0.62',
      '26 Sep 2025',
      'Analyst A',
    ]);
    expect(page(fixture).texts('rating-count')).toEqual(['Rating A 1', 'Rating B 0']);
    expect(page(fixture).text('restricted-count')).toBe('Restricted, not counted: 1');
  }));

  it('A long coverage list: 25 rows a page, and the count of the whole list', fakeAsync(() => {
    const rows = Array.from({ length: 30 }, (_, index) => ({
      ...COVERAGE.rows[1],
      company_name: `Sample Company ${index + 1}`,
    }));
    doubles.api.getCoverage.and.returnValue(of({ ...COVERAGE, rows }));
    open();
    const names = () =>
      page(fixture)
        .all('coverage-row')
        .map((row) => page(fixture).cells(row)[0]);
    expect(names().length).toBe(25);
    expect(names()[0]).toBe('Sample Company 1');
    expect(page(fixture).text('page')).toBe('Page 1 of 2');
    expect(page(fixture).everything()).toContain('30 rows');
    page(fixture).click('next-page');
    expect(names()).toEqual([26, 27, 28, 29, 30].map((n) => `Sample Company ${n}`));
    expect(page(fixture).text('page')).toBe('Page 2 of 2');
    page(fixture).click('previous-page');
    expect(names().length).toBe(25);
  }));

  it('sends the filters that are chosen', fakeAsync(() => {
    open();
    const select = page(fixture).all('filter-rating')[0] as HTMLSelectElement;
    select.selectedIndex = 1;
    select.dispatchEvent(new Event('change'));
    settle();
    page(fixture).click('filter-mine');
    settle();
    expect(doubles.api.getCoverage.calls.allArgs()).toEqual([
      [{}],
      [{ rating: 'A' }],
      [{ rating: 'A', mine: true }],
    ]);
    expect(TestBed.inject(Router).url).toBe('/?rating=A&mine=true');
  }));

  it('Back from a report: the filters of the address are in force again', fakeAsync(() => {
    void TestBed.inject(Router).navigateByUrl('/?rating=A&mine=true&company=zzr');
    tick();
    open();
    expect(doubles.api.getCoverage).toHaveBeenCalledOnceWith({ rating: 'A', mine: true });
    const select = page(fixture).all('filter-rating')[0] as HTMLSelectElement;
    expect(select.selectedOptions[0].text).toBe('Rating A');
    expect((page(fixture).all('filter-mine')[0] as HTMLInputElement).checked).toBeTrue();
    expect((page(fixture).all('filter-company')[0] as HTMLInputElement).value).toBe('zzr');
    expect(page(fixture).all('coverage-row').length).toBe(1);

    // The report gets the address of this list for its way back.
    const link = fixture.debugElement
      .queryAll(By.directive(RouterLink))
      .map((one) => one.injector.get(RouterLink));
    expect(link.map((one) => one.state)).toEqual([
      { back: '/?rating=A&mine=true&company=zzr' },
    ]);

    // The link of the side bar has no filter.
    void TestBed.inject(Router).navigateByUrl('/');
    settle();
    expect(doubles.api.getCoverage.calls.mostRecent().args).toEqual([{}]);
    expect(page(fixture).all('coverage-row').length).toBe(2);
  }));

  it('A company look-up: the rows, the count and the rating mix follow, with no call', fakeAsync(() => {
    doubles.api.searchCompanies.and.returnValue(of({ items: [RAIL] }));
    open();
    const input = page(fixture).all('filter-company')[0] as HTMLInputElement;
    const type = (text: string) => {
      input.dispatchEvent(new Event('focusin'));
      input.value = text;
      input.dispatchEvent(new Event('input'));
      settle();
    };
    type('bank'); // a part of the name
    expect(page(fixture).texts('coverage-row').length).toBe(1);
    expect(page(fixture).everything()).toContain('1 of 2 rows');
    expect(page(fixture).has('rating-count')).toBeFalse(); // a restricted row only
    expect(page(fixture).text('restricted-count')).toBe('Restricted, not counted: 1');
    type('nothing like it');
    expect(page(fixture).everything()).toContain('No company matches.');
    expect(page(fixture).has('rating-mix')).toBeFalse();
    type('ZZR'); // the start of the ticker
    document.querySelector<HTMLElement>('mat-option')!.click();
    settle();
    expect(input.value).toBe('Sample Rail Co.');
    expect(page(fixture).all('coverage-row').length).toBe(1);
    expect(page(fixture).texts('rating-count')).toEqual(['Rating A 1', 'Rating B 0']);
    expect(TestBed.inject(Router).url).toBe('/?company=Sample%20Rail%20Co.');
    expect(doubles.api.getCoverage).toHaveBeenCalledTimes(1);
  }));

  it('"My names only" with an empty list: says so, and shows no rating mix', fakeAsync(() => {
    doubles.api.getCoverage.and.returnValue(of({ ...COVERAGE, rows: [], restricted_count: 0 }));
    doubles.api.getMyList.and.returnValue(of({ editable: true, companies: [] }));
    open();
    page(fixture).click('filter-mine');
    settle();
    expect(page(fixture).everything()).toContain('Your list is empty. Add a company below.');
    expect(page(fixture).has('rating-mix')).toBeFalse();
  }));

  it('shows the empty state', fakeAsync(() => {
    doubles.api.getCoverage.and.returnValue(of({ ...COVERAGE, rows: [], restricted_count: 0 }));
    open();
    expect(page(fixture).everything()).toContain('No company matches.');
    expect(page(fixture).has('coverage')).toBeFalse();
  }));

  it('A coverage question: a turn with the origin coverage, shown under the table', fakeAsync(() => {
    open();
    part(StubAskBoxComponent).ask.emit({ text: 'Which targets were raised?' });
    settle();
    expect(doubles.runner.run).toHaveBeenCalledOnceWith({
      origin: 'coverage',
      question: 'Which targets were raised?',
      conversation_id: null,
      suggestion_id: null,
    });
    const answer = page(fixture).all('asked-answer')[0];
    // A second question: the first answer stays under it.
    doubles.runner.run.and.returnValue(
      of({ ...TURN, turn_id: 'second', origin: 'coverage', scope: null }),
    );
    part(StubAskBoxComponent).ask.emit({ text: 'And which were cut?' });
    settle();
    expect(doubles.runner.run.calls.mostRecent().args[0].conversation_id).toBe(TURN.conversation_id);
    expect(page(fixture).all('asked-answer').length).toBe(2);
    expect(page(fixture).all('asked-answer')[1]).toBe(answer);
    const table = page(fixture).all('coverage')[0];
    expect(answer.compareDocumentPosition(table)).toBe(Node.DOCUMENT_POSITION_PRECEDING);

    part(StubTurnComponent).openSource.emit(SOURCE);
    settle();
    expect(part(StubSourcesComponent).active).toBe(1);
    expect(part(StubSourcesComponent).focusActive).toHaveBeenCalled();
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    part(StubSourcesComponent).openReport.emit(SOURCE);
    expect(navigate).toHaveBeenCalledOnceWith(['/reports', 'RPT000123'], {
      queryParams: { page: 3 },
      state: { highlight: SOURCE.quote, back: '/' },
    });
  }));

  it('The stream fails: the question is asked again', fakeAsync(() => {
    const failed: ShownTurn = { ...TURN, origin: 'coverage', status: 'failed', scope: null };
    doubles.runner.run.and.returnValue(of(failed));
    open();
    part(StubAskBoxComponent).ask.emit({ text: 'Which targets were raised?' });
    settle();
    part(StubTurnComponent).again.emit();
    expect(doubles.runner.run).toHaveBeenCalledTimes(2);
    expect(doubles.runner.run.calls.mostRecent().args[0]).toEqual({
      origin: 'coverage',
      question: failed.question,
      scope: null,
      company_key: null,
      conversation_id: TURN.conversation_id,
    });
  }));

  it('A source that is the summary of the whole report: opens it with no text to mark', fakeAsync(() => {
    open();
    part(StubAskBoxComponent).ask.emit({ text: 'Summarise the newest report' });
    settle();
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    part(StubSourcesComponent).openReport.emit({ ...SOURCE, whole_report: true });
    expect(navigate).toHaveBeenCalledOnceWith(['/reports', 'RPT000123'], {
      queryParams: { page: 3 },
      state: { highlight: null, back: '/' },
    });
  }));

  it('A user with no linked analyst: adds a company and removes one', fakeAsync(() => {
    doubles.api.searchCompanies.and.returnValue(of({ items: [RAIL] }));
    doubles.api.putMyList.and.returnValue(of({ editable: true, companies: [PIPELINES, RAIL] }));
    open();
    const input = page(fixture).all('add-company')[0] as HTMLInputElement;
    input.dispatchEvent(new Event('focusin'));
    input.value = 'ZZ';
    input.dispatchEvent(new Event('input'));
    settle();
    document.querySelector<HTMLElement>('mat-option')!.click();
    settle();
    expect(doubles.api.putMyList).toHaveBeenCalledOnceWith({
      company_keys: ['ZZPL:XZZA', 'ZZRL:XZZA'],
    });
    expect(page(fixture).all('my-name').length).toBe(2);
    settle(); // `ngModel` writes the emptied field one turn later
    expect(input.value).toBe('');

    page(fixture).all('my-name')[0].querySelector('button')!.click();
    expect(doubles.api.putMyList.calls.mostRecent().args).toEqual([{ company_keys: ['ZZRL:XZZA'] }]);
  }));

  it('says that a change of "My names" is being saved, until the reply', fakeAsync(() => {
    const saved = new Subject<MyList>();
    doubles.api.putMyList.and.returnValue(saved);
    open();
    page(fixture).all('my-name')[0].querySelector('button')!.click();
    settle();
    expect(page(fixture).text('saving')).toBe('Saving…');

    saved.next({ editable: true, companies: [] });
    saved.complete();
    settle();
    expect(page(fixture).has('saving')).toBeFalse();
  }));

  it('keeps the list and says so when a change is not saved', fakeAsync(() => {
    doubles.api.putMyList.and.returnValue(throwError(() => new Error('Server text')));
    open();
    page(fixture).all('my-name')[0].querySelector('button')!.click();
    settle();
    expect(page(fixture).text('save-failed')).toBe('The change was not saved. Try again.');
    expect(page(fixture).all('my-name').length).toBe(1);
  }));

  it('"Remove": the focus goes to the next name, and "Undo" puts the company back at its place', fakeAsync(() => {
    const three = [PIPELINES, RAIL, { ...RAIL, company_key: 'ZZ:XZZA', name: 'Sample Zinc Co.' }];
    const keys = three.map((company) => company.company_key);
    doubles.api.getMyList.and.returnValue(of({ editable: true, companies: three }));
    doubles.api.putMyList.and.callFake(({ company_keys }) =>
      of({
        editable: true,
        companies: company_keys.map((key) => three.find((one) => one.company_key === key)!),
      }),
    );
    open();
    document.body.append(fixture.nativeElement);
    const press = (button: HTMLElement) => {
      button.focus();
      button.click();
      settle();
    };
    const remove = (at: number) =>
      press(page(fixture).all('my-name')[at].querySelector('button')!);
    const focused = () => document.activeElement?.getAttribute('aria-label');

    remove(1);
    expect(focused()).toBe('Remove Sample Zinc Co.');
    expect(page(fixture).text('names-note')).toBe('Sample Rail Co. was removed from your list.');
    press(page(fixture).all('undo')[0]);
    expect(doubles.api.putMyList.calls.mostRecent().args).toEqual([{ company_keys: keys }]);
    expect(focused()).toBe('Remove Sample Rail Co.');
    expect(page(fixture).has('undo')).toBeFalse();

    remove(2); // the last one: the focus goes to the one before it
    expect(focused()).toBe('Remove Sample Rail Co.');
    remove(1);
    remove(0);
    expect(document.activeElement).toBe(page(fixture).all('add-company')[0]);
  }));

  it('A company that is on the list already: says so, and saves nothing', fakeAsync(() => {
    open();
    fixture.componentInstance.add(PIPELINES);
    settle();
    expect(page(fixture).text('names-note')).toBe(`${PIPELINES.name} is already on your list.`);
    expect(doubles.api.putMyList).not.toHaveBeenCalled();
  }));

  it('shows the list of a user with a linked analyst, with nothing to change', fakeAsync(() => {
    doubles.api.getMyList.and.returnValue(of({ editable: false, companies: [RAIL] }));
    open();
    expect(page(fixture).texts('my-name')).toEqual(['Sample Rail Co. (ZZRL)']);
    expect(page(fixture).text('names-follow')).toContain('The list follows the coverage list');
    expect(page(fixture).has('add-company')).toBeFalse();
    expect(page(fixture).all('my-names')[0].querySelector('button')).toBeNull();
  }));

  it('No coverage list is loaded: says where the values come from, and shows "My names"', fakeAsync(() => {
    doubles.api.getCoverage.and.returnValue(
      of({ ...COVERAGE, as_of: '', rows: [], restricted_count: 0 }),
    );
    open();
    const shown = page(fixture);
    expect(shown.text('no-coverage-list')).toContain('come from the reports');
    expect(shown.has('my-names')).toBeTrue();
    for (const part of ['rating-mix', 'filter-rating', 'coverage', 'coverage-footer'])
      expect(shown.has(part)).withContext(part).toBeFalse();
  }));

  it('The footer: gives the date of the coverage list', fakeAsync(() => {
    open();
    expect(page(fixture).text('coverage-footer')).toContain('25 Sep 2025');
  }));

  it('A model score beside the rating: two decimal places, a dash, and the footer line', fakeAsync(() => {
    const [restricted, rail] = COVERAGE.rows;
    const rows = [restricted, rail, { ...rail, model_score: -0.2 }, { ...rail, model_score: null }];
    doubles.api.getCoverage.and.returnValue(of({ ...COVERAGE, rows }));
    open();
    const headings = Array.from(fixture.nativeElement.querySelectorAll('thead th') as HTMLElement[]);
    expect(headings.map((heading) => heading.textContent)).toEqual([
      'Company',
      'Ticker',
      'Sector',
      'Rating',
      'Target',
      'Previous target',
      'Model score',
      'Last report',
      'Analyst',
    ]);
    expect(page(fixture).texts('model-score')).toEqual(['Not shown', '0.62', '-0.20', '–']);
    expect(page(fixture).text('model-scores-note')).toBe(
      'Model scores of 26 Sep 2025. A model score is between -1 and 1. It is a value of the ' +
        "firm's quantitative model and not a rating.",
    );
    // The screen gives the two values and no opinion on them.
    expect(page(fixture).everything()).not.toMatch(/agree|differ|in line|contradict/i);
  }));

  it('A model score beside the rating: no footer line without a date of the scores', fakeAsync(() => {
    doubles.api.getCoverage.and.returnValue(of({ ...COVERAGE, model_scores_as_of: null }));
    open();
    expect(page(fixture).has('model-scores-note')).toBeFalse();
    expect(page(fixture).has('coverage-footer')).toBeTrue();
  }));

  it('A call fails: a fixed text and a retry', fakeAsync(() => {
    doubles.api.getCoverage.and.returnValue(throwError(() => new Error('Server text')));
    open();
    expect(page(fixture).text('load-failed')).toContain('This could not be loaded.');
    expect(page(fixture).everything()).not.toContain('Server text');
    doubles.api.getCoverage.and.returnValue(of(COVERAGE));
    page(fixture).all('load-failed')[0].querySelector('button')!.click();
    settle();
    expect(page(fixture).all('coverage-row').length).toBe(2);
  }));
});
