import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ShownTurn } from '../../core/turn-runner.service';
import { page, serviceDoubles } from '../report-viewer/testing';
import { AnswerModule } from './answer.module';
import { block, source, turn } from './samples';
import { noteLinkText, placeParams, SourcesComponent } from './sources.component';
import { headingsOf, givesFirmView, TurnComponent } from './turn.component';

const note = source({
  no: 2,
  kind: 'note',
  document_id: null,
  passage_id: null,
  note_id: 'n1',
  title: 'Site visit, North Pit mine',
  published_at: '2026-12-12',
  page_from: 14,
  page_to: 14,
  place: 'Page 14',
  quote: 'a cash cost of $2.10 a pound',
});
const both = turn({
  evidence_from: 'both',
  blocks: [
    block({ seq: 1, citations: [2] }),
    block({ seq: 2, citations: [2] }),
    block({ seq: 3, citations: [1] }),
  ],
  sources: [source(), note],
}) as ShownTurn;

describe('A turn that read notes', () => {
  beforeEach(() =>
    TestBed.configureTestingModule({
      imports: [AnswerModule],
      providers: serviceDoubles().providers,
    }),
  );

  function show<T extends object>(component: new () => T, given: Partial<T>) {
    const fixture: ComponentFixture<T> = TestBed.createComponent(component);
    Object.entries(given).forEach(([name, value]) => fixture.componentRef.setInput(name, value));
    fixture.detectChanges();
    return { fixture, ...page(fixture) };
  }

  it('leads to the place in the note', () => {
    expect(placeParams('Page 14')).toEqual({ page: 14 });
    expect(placeParams('Paragraph 2')).toEqual({ p: 2 });
    expect(placeParams('0:04:21')).toEqual({ t: 261 });
    expect(placeParams(null)).toEqual({});
    expect(noteLinkText(note)).toBe('Open page 14');
    expect(noteLinkText({ ...note, place: 'Paragraph 2' })).toBe('Open the note');
    expect(noteLinkText({ ...note, place: '0:04:21' })).toBe('Play from 0:04:21');
  });

  it('puts a heading where the kind of the source changes, in an answer from both', () => {
    expect([...headingsOf(both)]).toEqual([
      [1, 'From your notes'],
      [3, 'From published reports'],
    ]);
    expect(headingsOf({ ...both, evidence_from: 'notes' }).size).toBe(0);
    expect(headingsOf(turn() as ShownTurn).size).toBe(0);
  });

  it('gives no view of the firm for a sentence of a note', () => {
    expect(givesFirmView(both)).toBeTrue();
    expect(givesFirmView({ ...both, blocks: [both.blocks[0]] })).toBeFalse();
  });

  it('marks no third party on a sentence of a note, and still marks the management', () => {
    const blocks = [
      block({ seq: 1, citations: [2], view: 'third_party' }),
      block({ seq: 2, citations: [1], view: 'third_party' }),
      block({ seq: 3, citations: [2], view: 'management' }),
    ];
    const { texts } = show(TurnComponent, { turn: { ...both, blocks } });
    expect(texts('view')).toEqual(['Third-party view', 'Management view']);
  });

  it('labels each source and links the note', () => {
    const { texts, all } = show(SourcesComponent, { sources: both.sources, labels: true });
    expect(texts('source-label')).toEqual(['Published report', 'My note']);
    expect(all('open-note')[0].getAttribute('href')).toBe('#/notes/n1?page=14');
  });

  it('labels no source of an answer from reports alone', () => {
    expect(show(SourcesComponent, { sources: [source()] }).has('source-label')).toBeFalse();
  });

  it('says that a note was changed, and gives no link to a deleted one', () => {
    const changed = show(SourcesComponent, { sources: [{ ...note, note_state: 'changed' }] });
    expect(changed.text('note-state')).toBe('The note was changed since.');
    expect(changed.has('open-note')).toBeTrue();
    const deleted = show(SourcesComponent, {
      sources: [{ ...note, title: null, quote: null, place: null, note_state: 'deleted' }],
    });
    expect(deleted.text('note-state')).toBe('This note was deleted.');
    expect(deleted.has('open-note')).toBeFalse();
  });

  it('names what it read, and offers the reports for what the notes do not say', () => {
    expect(show(TurnComponent, { turn: both }).text('answered-from')).toContain(
      'Answered from: your notes and published reports.',
    );
    const declined = turn({
      status: 'declined',
      evidence_from: 'notes',
      blocks: [],
      sources: [],
      decline: {
        reason: 'no_evidence',
        text: 'Your notes do not hold an answer to this question.',
        offer: { kind: 'ask_reports', options: [] },
      },
    } as never) as ShownTurn;
    const { fixture, click } = show(TurnComponent, { turn: declined });
    const asked = jasmine.createSpy();
    fixture.componentInstance.askReports.subscribe(asked);
    click('ask-reports');
    expect(asked).toHaveBeenCalledTimes(1);
  });
});
