import { HttpErrorResponse } from '@angular/common/http';
import { ANIMATION_MODULE_TYPE, Type } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter, Router } from '@angular/router';
import { NgxUiLoaderService } from 'ngx-ui-loader';
import { BehaviorSubject, NEVER, of, throwError } from 'rxjs';

import { ApiService } from '../core/api.service';
import { ModelDetail, NoteDetail } from '../core/api.types';
import { SessionService } from '../core/session.service';
import { page } from '../shared/report-viewer/testing';
import { DraftComponent } from './draft.component';
import { ModelComponent } from './model.component';
import { lostSource, numberOf, problemOf, yearRanges } from './model-values';
import { ModelNewComponent } from './model-new.component';
import { NoteNewComponent } from './note-new.component';
import { clock, paragraphs, placesText } from './note-words';
import { NoteComponent, wayBack } from './note.component';
import { NotesListComponent } from './notes-list.component';
import { NotesModule } from './notes.module';
import { detail, draft, item, limits, list, note, quote, result, summary } from './samples';

const refused = (status: number, code: string, message: string) =>
  throwError(() => new HttpErrorResponse({ status, error: { error: { code, message } } }));

describe('The words and numbers of the notes', () => {
  it('reads a number as typed, and never a comma as something else', () => {
    expect(['1,250', '4.5', '−150', ' 8 ', '.5'].map(numberOf)).toEqual([1250, 4.5, -150, 8, 0.5]);
    expect(numberOf('')).toBeNull();
    expect(['4,5', '4,50', 'abc', '1 250', '-', '.', '1e5'].map(numberOf)).toEqual(
      Array(7).fill(undefined),
    );
  });

  it('says why a value cannot stand', () => {
    expect(problemOf('discount_rate', [0])).toContain('above zero');
    expect(problemOf('shares', [0])).toContain('above zero');
    expect(problemOf('tax_rate', [101])).toContain('100');
    expect(problemOf('output', [1, -1])).toContain('below zero');
    expect(problemOf('price', [undefined])).toContain('Type a number');
    expect(problemOf('tax_rate', [0])).toBe('');
    expect(problemOf('net_debt', [-150])).toBe('');
    expect(problemOf('price', [null])).toBe('');
  });

  it('joins the years of one value', () => {
    expect(yearRanges([420, 180, 45, 45, 15], 2027).map(({ years }) => years)).toEqual([
      '2027',
      '2028',
      '2029–30',
      '2031',
    ]);
    expect(yearRanges([1, 1], 2099)[0].years).toBe('2099–2100');
  });

  it('writes places, times and paragraphs', () => {
    expect(placesText(['Page 2', 'Page 12', 'Page 14'])).toBe('pages 2, 12 and 14');
    expect(placesText(['Paragraph 2'])).toBe('paragraph 2');
    expect(placesText(['0:04:21'])).toBe('0:04:21');
    expect(clock(261.8)).toBe('0:04:21');
    expect(paragraphs({ text: 'One\r\n\r\n  \r\nTwo' })).toEqual(['One', 'Two']);
    expect(wayBack('/chat?conversation=1').text).toBe('Back to the conversation');
    expect(wayBack('https://example.test').link).toBe('/notes');
  });
});

describe('The screens of the notes', () => {
  let api: jasmine.SpyObj<ApiService>;
  let session: { notes: string };
  let query: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  let went: jasmine.Spy;
  let fixture: ComponentFixture<unknown>;

  beforeEach(() => {
    api = jasmine.createSpyObj<ApiService>('ApiService', {
      listNotes: of(list()),
      listModels: of({ items: [] }),
      listDrafts: of({ items: [] }),
      createNote: of(note()),
      getNote: of(note()),
      updateNote: of(note()),
      deleteNote: of(undefined),
      restoreNote: of(note()),
      getNoteFile: NEVER,
      getModel: of(detail()),
      updateModel: of(detail()),
      proposeInputs: of(detail()),
      createDraft: NEVER,
      getDraft: of(draft()),
      searchCompanies: NEVER,
    });
    session = { notes: 'own' };
    query = new BehaviorSubject(convertToParamMap({}));
    TestBed.configureTestingModule({
      imports: [NotesModule],
      providers: [
        provideRouter([]),
        { provide: ANIMATION_MODULE_TYPE, useValue: 'NoopAnimations' },
        { provide: ApiService, useValue: api },
        { provide: SessionService, useValue: session },
        {
          provide: NgxUiLoaderService,
          useValue: jasmine.createSpyObj('NgxUiLoaderService', ['start', 'stop']),
        },
        {
          provide: ActivatedRoute,
          useValue: {
            queryParamMap: query,
            paramMap: of(convertToParamMap({ note_id: 'n1', model_id: 'm1', draft_id: 'd1' })),
            snapshot: { queryParamMap: convertToParamMap({}) },
          },
        },
      ],
    });
    const router = TestBed.inject(Router);
    went = spyOn(router, 'navigate').and.resolveTo(true);
    spyOn(router, 'navigateByUrl').and.resolveTo(true);
  });

  afterEach(() => {
    fixture?.destroy();
    history.replaceState(null, '');
  });

  async function show<T>(component: Type<T>) {
    const made = TestBed.createComponent(component);
    fixture = made;
    await settle();
    return { screen: made.componentInstance, ...page(made) };
  }

  async function settle(): Promise<void> {
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
  }

  function type(field: HTMLElement, value: string): void {
    (field as HTMLInputElement).value = value;
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.dispatchEvent(new Event('change'));
    fixture.detectChanges();
  }

  describe('the list', () => {
    it('shows the text of each note, the filters, and a status only where one matters', async () => {
      const items = [
        item({ left_out: 1 }),
        item({ note_id: 'n2', source: 'pdf', status: 'failed', reason: 'no_text', company: null }),
        item({ note_id: 'n3', restricted: true, kind: 'call' }),
        item({ note_id: 'n4' }),
      ];
      api.listNotes.and.returnValue(of(list({ items })));
      const { has, texts, text } = await show(NotesListComponent);
      expect(texts('note-status').length).toBe(3);
      expect(texts('excerpt')[0]).toBe('First copper in the middle of 2028.');
      const [ready, failed, restricted] = texts('note-status');
      expect(ready).toContain('1 passage left out');
      expect(failed).toContain('No text found');
      expect(restricted).toContain('Only the note opens');
      expect(text('notes-count')).toBe('4 notes');
      // Four notes are all in view: no list filters them.
      expect(has('notes-kind-filter')).toBeFalse();
      query.next(convertToParamMap({ kind: 'call' }));
      await settle();
      expect(texts('note-row').length).toBe(1);
      expect(text('notes-count')).toBe('1 of 4 notes');
      expect(has('notes-kind-filter')).toBeTrue();
      expect(api.listNotes).toHaveBeenCalledTimes(1);
      query.next(convertToParamMap({ words: 'copper' }));
      expect(api.listNotes).toHaveBeenCalledWith('copper');
    });

    it('says how to start when the account holds nothing', async () => {
      api.listNotes.and.returnValue(of(list({ items: [] })));
      const { has } = await show(NotesListComponent);
      expect(has('first-visit')).toBeTrue();
      expect(has('ask-notes')).toBeFalse();
    });

    it('gives a shared account no control that saves', async () => {
      session.notes = 'samples';
      const { has, text } = await show(NotesListComponent);
      expect(has('new-note')).toBeFalse();
      expect(has('tab-deleted')).toBeFalse();
      expect(has('samples-only')).toBeTrue();
      expect(text('notes-count')).toBe('1 note');
    });

    it('hands a question over to the chat, which asks it of the notes', async () => {
      const { all, click } = await show(NotesListComponent);
      click('ask-notes-send');
      expect(went).not.toHaveBeenCalled();
      type(all('notes-question')[0], ' What is the net debt? ');
      click('ask-notes-send');
      const state = { question: 'What is the net debt?', answerFrom: 'notes' };
      expect(went).toHaveBeenCalledWith(['/chat'], { state });
    });

    it('brings a deleted note back', async () => {
      query.next(convertToParamMap({ tab: 'deleted' }));
      api.listNotes.and.returnValue(of(list({ deleted: [summary({ erased_on: '2027-01-28' })] })));
      const { click, text } = await show(NotesListComponent);
      expect(text('deleted-row')).toContain('28 Jan 2027');
      click('restore');
      expect(api.restoreNote).toHaveBeenCalledWith('n1');
      expect(text('restored')).toContain('is back in your notes');
    });
  });

  describe('a new note', () => {
    it('sends the text with its title, and shows what the server refuses', async () => {
      api.createNote.and.returnValue(refused(429, 'day_limit', 'The limit of today is reached.'));
      const { all, click, text, has, screen } = await show(NoteNewComponent);
      click('save-note');
      expect(text('save-problem')).toBe('Write the note first.');
      type(all('note-text')[0], 'The mine opens in 2028.');
      expect(has('save-problem')).withContext('the text is there now').toBeFalse();
      type(all('note-title')[0], 'Site visit');
      click('save-note');
      const form = api.createNote.calls.mostRecent().args[0];
      expect([form.get('title'), form.get('text'), form.get('kind')]).toEqual([
        'Site visit',
        'The mine opens in 2028.',
        'meeting',
      ]);
      expect(form.has('company_key')).toBeFalse();
      expect(text('save-problem')).toBe('The limit of today is reached.');
      expect(screen.unsaved).toBeTrue();
    });

    it('records only after the people agreed', async () => {
      const microphone = spyOn(navigator.mediaDevices, 'getUserMedia').and.rejectWith(new Error());
      const { all, click, text } = await show(NoteNewComponent);
      click('source-recording');
      await settle();
      expect(all('record')[0].getAttribute('aria-disabled')).toBe('true');
      click('record');
      expect(microphone).not.toHaveBeenCalled();
      click('agreed');
      await settle();
      click('record');
      await settle();
      expect(microphone).toHaveBeenCalled();
      expect(text('file-problem')).toContain('The microphone could not be opened');
    });

    it('needs the agreement for a sound file too', async () => {
      const { screen, click, text, has } = await show(NoteNewComponent);
      click('source-recording');
      screen.files.recording = new File(['x'], 'call.m4a', { type: 'audio/mp4' });
      await settle();
      click('save-note');
      expect(text('save-problem')).toContain('agreed to be recorded');
      expect(api.createNote).not.toHaveBeenCalled();
      click('agreed');
      await settle();
      expect(has('save-problem')).toBeFalse();
    });

    it('takes the message away when a PDF is chosen', async () => {
      const { screen, click, text, has } = await show(NoteNewComponent);
      click('source-pdf');
      click('save-note');
      expect(text('save-problem')).toBe('Choose a PDF or a picture first.');
      screen.pickPdf(new File(['x'], 'plan.pdf', { type: 'application/pdf' }));
      await settle();
      expect(has('save-problem')).toBeFalse();
    });

    it('adds the words of a transcript under the text that is there', async () => {
      const { screen } = await show(NoteNewComponent);
      screen.text = 'My own line.';
      await screen.pickTranscript(new File(['Words.'], 'call.txt'));
      expect(screen.text).toBe('My own line.\n\nWords.');
      await screen.pickTranscript(new File(['x'], 'call.docx'));
      expect(screen.fileProblem).toContain('TXT, VTT or SRT');
    });

    it('says so when a picture or a video cannot be read', async () => {
      const { screen } = await show(NoteNewComponent);
      await screen.pickPage(new File(['x'], 'broken.png', { type: 'image/png' }));
      expect(screen.fileProblem).toContain('broken.png');
      expect(screen.files.pdf).toBeNull();
      await screen.pickSound(new File(['x'], 'broken.mp4', { type: 'video/mp4' }));
      expect(screen.fileProblem).toContain('No sound');
      expect(screen.files.recording).toBeNull();
      expect(screen.converting).toBeFalse();
    });

    it('takes the message away in a new model too', async () => {
      const { all, click, text, has } = await show(ModelNewComponent);
      click('save-model');
      expect(text('save-problem')).toBe('Give the model a name.');
      type(all('model-name')[0], 'North Pit');
      expect(has('save-problem')).toBeFalse();
    });

    it('offers no recording when the server has no service for it', async () => {
      api.listNotes.and.returnValue(of(list({ limits: { ...limits, recording_minutes: 0 } })));
      const { has } = await show(NoteNewComponent);
      expect(has('source-pdf')).toBeTrue();
      expect(has('source-recording')).toBeFalse();
    });

    it('refuses a file that is no PDF or too large', async () => {
      const { screen } = await show(NoteNewComponent);
      screen.pickPdf(new File(['x'], 'notes.txt', { type: 'text/plain' }));
      expect(screen.fileProblem).toContain('is no PDF');
      const large = new File(['x'], 'large.pdf', { type: 'application/pdf' });
      Object.defineProperty(large, 'size', { value: 21 * 1024 * 1024 });
      screen.pickPdf(large);
      expect(screen.fileProblem).toContain('The limit is 20 MB');
      expect(screen.files.pdf).toBeNull();
    });
  });

  describe('a note', () => {
    it('numbers the paragraphs and marks the one of the address', async () => {
      query.next(convertToParamMap({ p: '2' }));
      const { all } = await show(NoteComponent);
      const lines = [...all('paragraphs')[0].children];
      expect(lines.map((line) => line.textContent)).toEqual([
        '1First copper in the middle of 2028.',
        '2The cash cost is $2.10 a pound.',
      ]);
      expect(lines[1].classList).toContain('marked');
      expect(document.activeElement).toBe(lines[1]);
    });

    it('names what goes with the note before it is deleted', async () => {
      const used_by: NoteDetail['used_by'] = [
        { kind: 'model', id: 'm1', name: 'NAV of the mine', created_at: '2026-12-30T10:00:00Z' },
        { kind: 'draft', id: 'd1', name: 'First draft', created_at: '2026-12-30T10:00:00Z' },
      ];
      api.getNote.and.returnValue(of(note({ used_by })));
      const { all, click, text } = await show(NoteComponent);
      const dialog = all('delete-dialog')[0] as HTMLDialogElement;
      click('delete-note');
      expect(dialog.open).toBeTrue();
      expect(text('delete-dialog')).toContain('30 days');
      expect(text('delete-uses')).toContain('NAV of the mine');
      expect(text('delete-uses')).toContain('First draft is erased with the note');
      click('delete-no');
      expect(dialog.open).toBeFalse();
      expect(api.deleteNote).not.toHaveBeenCalled();
      click('delete-note');
      click('delete-yes');
      expect(api.deleteNote).toHaveBeenCalledWith('n1');
    });

    it('keeps the text of the user when another window changed the note', async () => {
      api.updateNote.and.returnValue(refused(409, 'changed_meanwhile', 'Changed meanwhile.'));
      const { all, click, text, has } = await show(NoteComponent);
      click('edit-note');
      await settle();
      type(all('edit-text')[0], ' ');
      click('save-change');
      expect(text('save-problem')).toContain('The note needs a text.');
      type(all('edit-text')[0], 'My own words');
      expect(has('save-problem')).toBeFalse();
      click('save-change');
      expect(text('save-problem')).toBe('Changed meanwhile.');
      expect((all('edit-text')[0] as HTMLTextAreaElement).value).toBe('My own words');
      expect(has('take-newer')).toBeTrue();
      type(all('edit-text')[0], 'My own words, again');
      expect(has('take-newer')).withContext('the newer note is still there').toBeTrue();
      expect(api.updateNote.calls.mostRecent().args[1].version).toBe(1);
    });

    it('shows a shared account no change', async () => {
      session.notes = 'samples';
      const { has } = await show(NoteComponent);
      expect(has('edit-note') || has('delete-note')).toBeFalse();
      expect(has('ask-on-notes')).toBeTrue();
    });

    it('marks what was said at the second of the address', async () => {
      const parts = [
        { start: 0, end: 260, speaker: 1, text: 'Good morning.' },
        { start: 261.4, end: 300, speaker: 2, text: 'The cost is $2.25.' },
      ];
      api.getNote.and.returnValue(of(note({ source: 'recording', text: null, seconds: 300, parts })));
      query.next(convertToParamMap({ t: '261' }));
      const { all, texts, text } = await show(NoteComponent);
      await settle();
      expect(all('part')[1].classList).toContain('marked');
      expect(texts('part')[1]).toContain('Speaker 2');
      expect(text('sound-time')).toBe('0:04:21 of 0:05:00');
    });
  });

  describe('a NAV model', () => {
    const answers = (given: ModelDetail) => api.getModel.and.returnValue(of(given));
    const sent = () => api.updateModel.calls.mostRecent().args[1];

    it('names what waits, and shows no NAV', async () => {
      const proposals = [
        { values: [2.1], source: quote },
        { values: [2.25], source: { ...quote, place: 'Paragraph 2' } },
      ];
      answers(detail({ unit_cost: { state: 'proposed', proposals } }));
      const { text, has } = await show(ModelComponent);
      expect(text('waiting')).toBe('8 inputs wait for you');
      expect(text('result')).toContain('Operating cost: choose one of 2 values');
      expect(text('state-unit_cost')).toContain('Two notes differ. Choose one.');
      expect(text('state-tax_rate')).toContain('Not in your notes. Type it.');
      expect(has('nav-value')).toBeFalse();
      expect(api.proposeInputs).not.toHaveBeenCalled();
    });

    it('approves the proposal that the user chose', async () => {
      const proposals = [
        { values: [2.1], source: quote },
        { values: [2.25], source: quote },
      ];
      answers(detail({ unit_cost: { state: 'proposed', proposals } }));
      const { all, has, click } = await show(ModelComponent);
      expect(has('approve-unit_cost')).toBeFalse();
      all('choice')[1].click();
      fixture.detectChanges();
      click('approve-unit_cost');
      expect(sent()).toEqual({ version: 1, inputs: [{ name: 'unit_cost', proposal: 1 }] });
    });

    it('saves a typed value, and sends no text that is no number', async () => {
      const { all, text } = await show(ModelComponent);
      type(all('value-tax_rate')[0], '4,5');
      expect(text('input-problem')).toContain('Type a number');
      expect(api.updateModel).not.toHaveBeenCalled();
      type(all('value-tax_rate')[0], '27');
      expect(sent()).toEqual({ version: 1, inputs: [{ name: 'tax_rate', values: [27] }] });
    });

    it('takes the version that the change before it made', async () => {
      const next = detail();
      next.model.version = 2;
      api.updateModel.and.returnValue(of(next));
      const { all } = await show(ModelComponent);
      type(all('value-tax_rate')[0], '27');
      type(all('value-shares')[0], '210');
      expect(sent().version).toBe(2);
    });

    it('takes a value for each year', async () => {
      const { all, click, has } = await show(ModelComponent);
      click('change-output');
      await settle();
      const years = all('year');
      expect(years.length).toBe(3);
      ['0', '40', '110'].forEach((value, at) => type(years[at], value));
      click('save-output');
      expect(sent().inputs).toEqual([{ name: 'output', values: [0, 40, 110] }]);
      expect(has('year')).toBeFalse();
    });

    it('asks for a check when the note of a value was deleted', async () => {
      const source = { ...quote, quote: '' };
      const lost = detail({ net_debt: { state: 'proposed', values: [150], source } });
      expect(lost.model.inputs.filter(lostSource).length).toBe(1);
      answers(lost);
      const { all, click, text } = await show(ModelComponent);
      await settle();
      expect(text('state-net_debt')).toContain('The note of this value was deleted.');
      expect((all('value-net_debt')[0] as HTMLInputElement).value).toBe('150');
      click('keep-net_debt');
      expect(sent().inputs).toEqual([{ name: 'net_debt', values: [150] }]);
    });

    it('reads the model again when another window changed it', async () => {
      api.updateModel.and.returnValue(refused(409, 'changed_meanwhile', 'Changed meanwhile.'));
      const { all, text } = await show(ModelComponent);
      type(all('value-tax_rate')[0], '27');
      expect(api.getModel).toHaveBeenCalledTimes(2);
      expect(text('model-said')).toBe('Changed meanwhile.');
    });

    it('looks in the notes once after the model was made', async () => {
      history.replaceState({ look: true }, '');
      await show(ModelComponent);
      expect(api.proposeInputs).toHaveBeenCalledTimes(1);
      expect(history.state.look).toBeUndefined();
    });

    it('shows the figures of the server', async () => {
      const typed = (values: number[]) => ({ values, state: 'typed' as const });
      answers(
        detail(
          {
            output: typed([0, 40, 110]),
            price: typed([4.5]),
            unit_cost: typed([2.1]),
            capital_spending: typed([420, 180, 45]),
            tax_rate: typed([27]),
            discount_rate: typed([8]),
            net_debt: typed([150]),
            shares: typed([210]),
          },
          result,
        ),
      );
      const { text, all } = await show(ModelComponent);
      expect(text('nav-per-share')).toBe('1.32');
      expect(text('nav-value')).toContain('The company, US$ million277');
      const heads = [...all('sensitivity')[0].querySelectorAll('thead th')].map((cell) =>
        cell.textContent?.trim(),
      );
      expect(heads).toEqual(['Discount rate', '3.60', '4.05', '4.50', '4.95', '5.40']);
      expect(all('sensitivity')[0].querySelectorAll('.here').length).toBe(1);
      expect(text('years')).toContain('Cash flow after tax−420−84219');
    });
  });

  it('a draft names what is missing and links its sources', async () => {
    const { text, all } = await show(DraftComponent);
    expect(text('section-industry')).toContain('No source found in your notes.');
    expect(text('section-missing')).toContain('Industry has no source in your notes.');
    expect(text('section-missing')).toContain('Copper price has no source: you typed the value.');
    expect(text('section-sources')).toContain('12 Dec 2026, pages 2, 12 and 14');
    expect(all('section-company')[0].querySelector('sup a')?.getAttribute('href')).toContain(
      '/notes/n1?page=2',
    );
    expect(went).not.toHaveBeenCalled();
  });
});
