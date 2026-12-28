import { Component, EventEmitter, Input, NgZone, Output } from '@angular/core';
import { ComponentFixture, fakeAsync, TestBed, tick } from '@angular/core/testing';
import { NgxExtendedPdfViewerService } from 'ngx-extended-pdf-viewer';
import { of, Subject, throwError } from 'rxjs';

import { ReportViewerComponent, searchFor, StartedFile } from './report-viewer.component';
import { page, serviceDoubles } from './testing';

/** Stands in for the library, which needs its scripts and a worker. */
@Component({
  // eslint-disable-next-line @angular-eslint/component-selector
  selector: 'ngx-extended-pdf-viewer',
  standalone: false,
  template: '',
})
class StubPdfComponent {
  @Input() src?: Blob;
  @Input() page?: number;
  @Input() height = '';
  @Input() zoom = '';
  @Input() theme = '';
  @Input() language = '';
  @Input() textLayer = false;
  @Input() showToolbar = true;
  @Input() sidebarVisible?: boolean;
  @Input() showBorders = true;
  @Input() enableDragAndDrop = true;
  @Input() ignoreKeyboard = false;
  @Input() replaceBrowserPrint = true;
  @Input() useInlineScripts = true;
  @Output() readonly pageChange = new EventEmitter<number>();
  @Output() readonly pagesLoaded = new EventEmitter<{ pagesCount: number }>();
  @Output() readonly pdfLoadingFailed = new EventEmitter<Error>();
  @Output() readonly updateFindMatchesCount = new EventEmitter<{ total: number }>();
}

describe('ReportViewerComponent', () => {
  const file = new Blob(['%PDF'], { type: 'application/pdf' });
  let doubles: ReturnType<typeof serviceDoubles>;
  let pdf: jasmine.SpyObj<NgxExtendedPdfViewerService>;
  let fixture: ComponentFixture<ReportViewerComponent>;
  let pages: number[];

  const library = () =>
    fixture.debugElement.children[0].query((node) => node.componentInstance instanceof StubPdfComponent)
      ?.componentInstance as StubPdfComponent;

  function open(
    inputs: { page?: number; highlight?: string; startedFile?: StartedFile } = {},
  ): void {
    fixture = TestBed.createComponent(ReportViewerComponent);
    fixture.componentRef.setInput('document_id', 'RPT000123');
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
    pages = [];
    fixture.componentInstance.pageChange.subscribe((number) => pages.push(number));
    fixture.detectChanges();
  }

  function pagesLoaded(count = 5): void {
    library().pagesLoaded.emit({ pagesCount: count });
    fixture.detectChanges();
  }

  beforeEach(() => {
    doubles = serviceDoubles();
    doubles.files.get.and.returnValue(of(file));
    pdf = jasmine.createSpyObj<NgxExtendedPdfViewerService>('pdf', ['find']);
    TestBed.configureTestingModule({
      declarations: [ReportViewerComponent, StubPdfComponent],
      providers: [...doubles.providers, { provide: NgxExtendedPdfViewerService, useValue: pdf }],
    });
  });

  it('opens the file of the report at the page, with no inline script', () => {
    open({ page: 3 });
    expect(doubles.files.get).toHaveBeenCalledOnceWith('RPT000123');
    expect(library().src).toBe(file);
    expect(library().page).toBe(3);
    expect(library().useInlineScripts).toBeFalse();
    pagesLoaded();
    expect(page(fixture).text('viewer-page')).toBe('· page 3 of 5');
  });

  it('says which page the user moves to, and not the page 1 of a file that still loads', () => {
    open({ page: 3 });
    library().pageChange.emit(1);
    expect(pages).toEqual([]);
    pagesLoaded();
    library().pageChange.emit(4);
    page(fixture).click('viewer-next');
    page(fixture).click('viewer-previous');
    expect(pages).toEqual([4, 4, 2]);
  });

  it('fills the window and goes back, with the same viewer and file', () => {
    open({ page: 3 });
    pagesLoaded();
    const box = fixture.nativeElement.querySelector('dialog') as HTMLDialogElement;
    const before = library();
    expect(before.sidebarVisible).toBeFalse();
    page(fixture).click('viewer-full');
    expect(box.matches(':modal')).toBeTrue();
    expect(page(fixture).text('viewer-full')).toBe('Close full window');

    page(fixture).click('viewer-full');
    expect(box.matches(':modal')).toBeFalse();
    expect(box.open).toBeTrue();
    expect(page(fixture).text('viewer-full')).toBe('Full window');

    // Escape, and a browser that closes the dialog without asking.
    for (const end of [
      () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })),
      () => {
        box.close();
        box.dispatchEvent(new Event('close'));
      },
    ]) {
      page(fixture).click('viewer-full');
      end();
      fixture.detectChanges();
      expect(box.matches(':modal')).toBeFalse();
      expect(box.open).toBeTrue();
    }
    expect(library()).toBe(before);
    expect(doubles.files.get).toHaveBeenCalledTimes(1);
  });

  it('goes to the last page when the wanted page is after it', () => {
    open({ page: 9 });
    pagesLoaded();
    expect(pages).toEqual([5]);
  });

  it('marks the cited text when the pages are loaded, and again when it changes', fakeAsync(() => {
    open({ page: 3, highlight: 'the target' });
    tick();
    expect(pdf.find).not.toHaveBeenCalled();
    pagesLoaded();
    tick(100); // the library still goes to the page once more
    expect(pdf.find).not.toHaveBeenCalled();
    tick(50);
    expect(pdf.find).toHaveBeenCalledOnceWith(searchFor('the target')!, { highlightAll: true });

    fixture.componentRef.setInput('highlight', null);
    fixture.detectChanges();
    tick();
    expect(pdf.find.calls.mostRecent().args[0]).toBe('');
  }));

  it('finds the cited text whatever the signs, the spaces and the order of the columns', () => {
    const found = (quote: string, page: string) =>
      page.match(new RegExp(searchFor(quote)!, 'gi')) ?? [];
    expect(found('Price | $36.00\nTarget | 40', 'x Price: $ 36.00 Target 40 y')).toEqual([
      'Price: $ 36.00 Target 40',
    ]);
    // "é" is two characters in the text of the viewer.
    expect(found('Café (net) sales', 'our Cafe\u0301 net-sales')).toEqual(['Cafe\u0301 net-sales']);
    // One short text is found as whole words only.
    expect(found('Rent', 'current rent')).toEqual(['rent']);
    // Another column stands between the two parts: each part is marked.
    const one = 'one two three four five six seven eight';
    const two = 'nine ten eleven twelve thirteen fourteen';
    expect(found(`${one} ${two}`, `${one} OTHER COLUMN ${two}`).length).toBe(2);
    // A short rest is not searched by itself.
    expect(found(`${one} of the`, 'the end of the page')).toEqual([]);
    expect(searchFor(' | ')).toBeNull();
  });

  it('says that the cited text is marked only when the file holds it', fakeAsync(() => {
    open({ highlight: 'Price | $36.00' });
    pagesLoaded();
    tick();
    library().updateFindMatchesCount.emit({ total: 0 });
    fixture.detectChanges();
    expect(page(fixture).has('viewer-marked')).toBeFalse();
    library().updateFindMatchesCount.emit({ total: 1 });
    fixture.detectChanges();
    expect(page(fixture).has('viewer-marked')).toBeTrue();
  }));

  it('ends the wait when the library reports the pages outside the zone of Angular', async () => {
    open();
    fixture.autoDetectChanges(true);
    expect(fixture.nativeElement.textContent).toContain('Loading the report…');
    TestBed.inject(NgZone).runOutsideAngular(() => library().pagesLoaded.emit({ pagesCount: 5 }));
    await fixture.whenStable();
    expect(page(fixture).text('viewer-page')).toBe('· page 1 of 5');
    expect(fixture.nativeElement.textContent).not.toContain('Loading the report…');
  });

  it('shows the note when the library reports the matches outside the zone of Angular', async () => {
    open({ highlight: 'the target' });
    pagesLoaded();
    fixture.autoDetectChanges(true);
    TestBed.inject(NgZone).runOutsideAngular(() =>
      library().updateFindMatchesCount.emit({ total: 1 }),
    );
    await fixture.whenStable();
    expect(page(fixture).has('viewer-marked')).toBeTrue();
  });

  it('A call fails: the file cannot be loaded, and the user tries again', () => {
    doubles.files.get.and.returnValue(throwError(() => new Error('500')));
    open();
    expect(page(fixture).text('viewer-failed')).toContain('This could not be loaded.');
    doubles.files.get.and.returnValue(of(file));
    page(fixture).all('viewer-failed')[0].querySelector('button')!.click();
    fixture.detectChanges();
    expect(library().src).toBe(file);
  });

  it('is on the page before the file, with no document: its code loads meanwhile', () => {
    const request = new Subject<Blob>();
    doubles.files.get.and.returnValue(request);
    open({ page: 3 });
    expect(library().src).toBeUndefined();
    expect(library().page).toBe(3);
    expect(fixture.nativeElement.textContent).toContain('Loading the report…');
    expect(page(fixture).has('viewer-page')).toBeFalse();
    request.next(file);
    fixture.detectChanges();
    expect(library().src).toBe(file);
    expect(fixture.nativeElement.textContent).toContain('Loading the report…');
    pagesLoaded();
    expect(fixture.nativeElement.textContent).not.toContain('Loading the report…');
  });

  it('Another report in the same part: a new viewer of the library, with no earlier file', () => {
    const second = new Subject<Blob>();
    doubles.files.get.and.returnValues(of(file), second);
    open();
    pagesLoaded();
    const first = library();
    expect(first.src).toBe(file);

    fixture.componentRef.setInput('document_id', 'RPT000124');
    fixture.detectChanges();
    // The viewer that held the first file is gone: it cannot show that file late.
    expect(library()).not.toBe(first);
    expect(library().src).toBeUndefined();
    expect(page(fixture).has('viewer-page')).toBeFalse();
    const other = new Blob(['%PDF other'], { type: 'application/pdf' });
    second.next(other);
    fixture.detectChanges();
    expect(library().src).toBe(other);
  });

  it('shows the file of a started request, and asks for none itself', () => {
    const request = new Subject<Blob>();
    open({ startedFile: new StartedFile('RPT000123', request) });
    expect(library().src).toBeUndefined();
    request.next(file);
    request.complete();
    fixture.detectChanges();
    expect(library().src).toBe(file);
    expect(doubles.files.get).not.toHaveBeenCalled();
  });

  it('A call fails: a started request failed before the viewer came, and the user tries again', () => {
    open({ startedFile: new StartedFile('RPT000123', throwError(() => new Error('500'))) });
    expect(page(fixture).text('viewer-failed')).toContain('This could not be loaded.');
    expect(doubles.files.get).not.toHaveBeenCalled();
    page(fixture).all('viewer-failed')[0].querySelector('button')!.click();
    fixture.detectChanges();
    expect(doubles.files.get).toHaveBeenCalledOnceWith('RPT000123');
    expect(library().src).toBe(file);
  });

  it('asks for the file itself when the started request is of another report', () => {
    const other = new Subject<Blob>();
    open({ startedFile: new StartedFile('RPT000124', other) });
    expect(doubles.files.get).toHaveBeenCalledOnceWith('RPT000123');
    other.next(new Blob(['%PDF other']));
    fixture.detectChanges();
    expect(library().src).toBe(file);
  });

  it('A started request gives its reply once, and none after it is cancelled', () => {
    const request = new Subject<Blob>();
    const started = new StartedFile('RPT000123', request);
    expect(request.observed).toBeTrue();
    expect(started.take('RPT000124')).toBeNull();
    expect(started.take('RPT000123')).not.toBeNull();
    expect(started.take('RPT000123')).toBeNull();
    started.cancel();
    expect(request.observed).toBeFalse();

    const arrived = new StartedFile('RPT000123', of(file));
    arrived.cancel();
    expect(arrived.take('RPT000123')).toBeNull();
  });
});
