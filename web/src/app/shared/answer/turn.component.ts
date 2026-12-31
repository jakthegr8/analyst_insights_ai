import { Clipboard } from '@angular/cdk/clipboard';
import {
  Component,
  ElementRef,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  OnDestroy,
  Output,
  SimpleChanges,
  ViewChild,
} from '@angular/core';

import { ICONS } from '../../core/chat-frame/icons';
import { Block, FeedbackRequest, Source } from '../../core/api.types';
import { ShownTurn, TurnStep } from '../../core/turn-runner.service';
import { cells, pages } from './sources.component';
import { UtcPipe } from './utc.pipe';

const STEPS: Record<TurnStep, string> = {
  checks: 'Checking the question…',
  routing: 'Reading the question…',
  lookup: 'Looking up the lists…',
  searching: 'Searching the reports…',
  reading: 'Checking the evidence…',
  writing: 'Writing from the passages…',
  checking: 'Checking each sentence against its source…',
};

/** A sentence of a note gives no view of the firm, whatever the view of its passage. */
export function givesFirmView(turn: ShownTurn): boolean {
  return turn.blocks.some((block) => block.view === 'firm' && !citesNote(turn, block));
}

export function citesNote(turn: ShownTurn, block: Block): boolean {
  return turn.sources.some(({ no, kind }) => kind === 'note' && block.citations.includes(no));
}

/** What a turn read, as the words after "Answered from:" and "Searched:". */
const READ = { notes: 'your notes', both: 'your notes and published reports' };

/**
 * One turn, running or ended: the status step, the label, the source line, blocks with
 * citation numbers, view tags and labels, notices, a decline with its offer, the saved time.
 * Content of the screen inside `aia-turn` shows beside the controls of an ended turn.
 */
@Component({
  selector: 'aia-turn',
  standalone: false,
  templateUrl: './turn.component.html',
  styleUrls: ['./citation.css', './turn.component.css'],
})
export class TurnComponent implements OnChanges, OnDestroy {
  readonly icons = ICONS;
  @Input({ required: true }) turn!: ShownTurn;
  /** The number (`no`) of the source that the screen shows as chosen: its sentences are marked. */
  @Input() active: number | null = null;
  /** How many reports the user can read. A decline after a search names the number. */
  @Input() reportCount: number | null = null;
  /** A copy of this turn that the server did not take: the text to show. */
  @Input() problem = '';
  /** The line on the firm view shows. A screen shows it once for a conversation. */
  @Input() viewLine = true;
  /** The company of a clarification that the user chose: its `company_key`. */
  @Input() chosen: string | null = null;
  /** The user opens the source of a citation. */
  @Output() readonly openSource = new EventEmitter<Source>();
  /** The user chooses the number of the source that is shown as chosen: no source is chosen. */
  @Output() readonly clearSource = new EventEmitter<void>();
  /** The user stops the running turn. The control shows only on a screen that listens. */
  @Output() readonly stop = new EventEmitter<void>();
  /** The user asks the question of a failed or stopped turn again. */
  @Output() readonly again = new EventEmitter<void>();
  /** The user changes the question of a stopped turn. The control shows only on a screen that listens. */
  @Output() readonly edit = new EventEmitter<void>();
  /** The user takes the offer to ask the reports what the notes do not say. */
  @Output() readonly askReports = new EventEmitter<void>();
  /** The user takes the offer to ask the same question of all reports. */
  @Output() readonly askAllReports = new EventEmitter<void>();
  /** The user chooses a company of a clarification: its `company_key`. */
  @Output() readonly chooseOption = new EventEmitter<string>();
  @Output() readonly feedback = new EventEmitter<FeedbackRequest>();
  /** The answer is on the clipboard. */
  // The specification names this output `copy`: the user copies the answer.
  // eslint-disable-next-line @angular-eslint/no-output-native
  @Output() readonly copy = new EventEmitter<void>();

  readonly views = {
    firm: 'Firm view',
    management: 'Management view',
    third_party: 'Third-party view',
  };
  /** What a view tag means: the text of its hint. One line of the answer names the firm view. */
  readonly viewHints = {
    management: 'Management view: what the management of the company said.',
    third_party: 'Third-party view: a view from outside the firm and the company.',
  };
  readonly labels = {
    stale_number: 'Newer value on the coverage list',
    calculated: 'Calculated',
    older_evidence: 'Older source',
    partial: 'Partial',
    mixed_attribution: 'More than one speaker in the source',
  };
  readonly reasons: { value: NonNullable<FeedbackRequest['reason']>; text: string }[] = [
    { value: 'wrong_fact', text: 'Wrong fact' },
    { value: 'wrong_source', text: 'Wrong source' },
    { value: 'missing', text: 'Something is missing' },
    { value: 'not_useful', text: 'Not useful' },
    { value: 'other', text: 'Other' },
  ];

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);

  @ViewChild('poor') private poor?: ElementRef<HTMLButtonElement>;

  copied = false;
  /** What the server did with the last feedback. */
  said = '';
  /** A copy or a feedback that failed. */
  trouble = '';
  /** The rating on its way to the server. */
  private sending: FeedbackRequest['rating'] | null = null;
  /** The reason form of a thumbs-down is open. */
  asking = false;
  reason: FeedbackRequest['reason'] = null;
  comment = '';

  private readonly clipboard = inject(Clipboard);
  private copiedTimer?: ReturnType<typeof setTimeout>;

  /** The heading over a sentence, by its `seq`, in an answer from notes and reports. */
  headings = new Map<number, string>();

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['turn']) this.headings = headingsOf(this.turn);
    // "Copied" does not stand beside the text that says what failed.
    if (changes['problem'] && this.problem) this.copied = false;
    const before: ShownTurn | undefined = changes['turn']?.previousValue;
    if (before && before.turn_id !== this.turn.turn_id) {
      this.copied = this.asking = false;
      this.sending = this.reason = null;
      this.comment = this.said = this.trouble = '';
    } else if (before && this.sending && this.turn.feedback) {
      const { sending } = this;
      this.sending = null;
      if (this.turn.feedback === 'sent') {
        this.said = sending === 'none' ? 'Feedback taken back' : 'Feedback sent';
      } else {
        this.trouble = 'The feedback was not saved. Try again.';
        this.asking = sending === 'down'; // with the reason and the comment as they were
      }
    }
  }

  /** The rating that shows as pressed: the one on its way, or the one that the server holds. */
  get rated(): 'up' | 'down' | null {
    const rating = this.sending ?? this.turn.rating ?? null;
    return rating === 'none' ? null : rating;
  }

  get failedText(): string {
    const cut = this.turn.blocks.length ? ' This answer is not complete.' : '';
    if (!this.turn.lost) return `The assistant cannot answer at the moment.${cut}`;
    return cut ? `The connection was lost.${cut}` : 'The connection was lost before an answer came.';
  }

  /** '[removed]': the turn failed before the personal-data check, so the server has no question. */
  get hasQuestion(): boolean {
    return !!this.turn.question && this.turn.question !== '[removed]';
  }

  ngOnDestroy(): void {
    clearTimeout(this.copiedTimer);
  }

  /** The first sentence with a view tag: its hint shows by itself when the answer arrives. */
  get introSeq(): number | undefined {
    return this.turn.blocks.find((block) => this.viewTag(block))?.seq;
  }

  /** The view that a tag marks. "Third party" says nothing on a note: its source is the user's. */
  viewTag(block: Block): 'management' | 'third_party' | null {
    if (!block.view || block.view === 'firm') return null;
    return block.view === 'third_party' && citesNote(this.turn, block) ? null : block.view;
  }

  hintId(block: Block): string {
    return `view-hint-${this.turn.turn_id}-${block.seq}`;
  }

  /** What the turn read, when it read notes. */
  get readFrom(): string {
    const from = this.turn.evidence_from ?? 'reports';
    return from === 'reports' ? '' : READ[from];
  }

  get stepText(): string {
    if (this.turn.step === 'searching' && this.readFrom) return `Searching ${this.readFrom}…`;
    return this.turn.step ? STEPS[this.turn.step] : 'Sending the question…';
  }

  /** A sentence of the answer gives the firm view: one line says so, in place of a tag on each. */
  get firmView(): boolean {
    return this.viewLine && givesFirmView(this.turn);
  }

  readonly cells = cells;

  get sentences(): Block[] {
    return this.turn.blocks.filter(({ kind }) => kind === 'sentence' || kind === 'passage');
  }

  /** A decline with no offer: the screens that answer without a question can still help. */
  get hasNextSteps(): boolean {
    const { decline } = this.turn;
    const reasons = ['no_evidence', 'out_of_scope', 'restricted'];
    return !!decline && !decline.offer && reasons.includes(decline.reason);
  }

  /**
   * What a decline after a search can say for sure: where the search looked. A path with no
   * search has no evidence gate, and then the line does not show.
   */
  get searched(): string {
    if (this.turn.decline?.reason !== 'no_evidence' || !this.turn.checks?.evidence_gate) return '';
    if (this.readFrom) return `Searched: ${this.readFrom}. Too little evidence for an answer.`;
    if (this.turn.scope) return 'Searched: this report. Too little evidence for an answer.';
    const count = this.reportCount === null ? '' : `${this.reportCount.toLocaleString('en-GB')} `;
    return `Searched: the ${count}reports that you can read. Too little evidence for an answer.`;
  }

  /** "Rating | Buy": one row of a table of the report, as its name and its value. */
  pair(text: string): { key: string; value: string } | null {
    const parts = text.split(' | ');
    if (parts.length !== 2 || parts[0].length > 40 || /[.!?]$/.test(parts[0])) return null;
    return { key: parts[0], value: parts[1] };
  }

  /** The source is the summary of the whole report: no passage of the file. */
  wholeReport(no: number): boolean {
    return !!this.turn.sources.find((source) => source.no === no)?.whole_report;
  }

  /** The value in force of a sentence with an old value, from the source that the sentence cites. */
  currentOf(block: Block): Source['current'] {
    if (!block.labels.includes('stale_number')) return null;
    const cited = this.turn.sources.find(({ no, current }) => current && block.citations.includes(no));
    return cited?.current ?? null;
  }

  /** What the reader says: the released sentences alone. The label stays on the screen. */
  get spoken(): string {
    return this.sentences.map((block) => block.text).join('\n');
  }

  /** A second choice of the chosen number takes the choice away. */
  cite(no: number): void {
    if (no === this.active) return this.clearSource.emit();
    const source = this.turn.sources.find((item) => item.no === no);
    if (source) this.openSource.emit(source);
  }

  /** Scrolls to the first marked sentence, after the user chose its number in the source list. */
  showCited(): void {
    // After the change of `active` is on the screen. With no choice, no sentence is marked.
    setTimeout(() =>
      this.host.nativeElement.querySelector('.cited')?.scrollIntoView({ block: 'nearest' }),
    );
  }

  /** The user leaves the source: the focus goes back to the first number that leads to it. */
  focusCitation(no: number): void {
    const numbers = this.host.nativeElement.querySelectorAll<HTMLElement>('.citation');
    [...numbers].find((number) => number.textContent?.trim() === String(no))?.focus();
  }

  hitLink(documentId: string, page: number | null): string {
    return `#/reports/${encodeURIComponent(documentId)}${page ? `?page=${page}` : ''}`;
  }

  /** The label, the released sentences with their citation numbers, and the source list. */
  copyAnswer(): void {
    const utc = new UtcPipe();
    const text = [
      this.turn.label,
      '',
      ...this.sentences.map((block) =>
        [block.text, block.citations.map((no) => `[${no}]`).join('')].filter(Boolean).join(' '),
      ),
      '',
      'Sources',
      ...this.turn.sources.map((source) => {
        const about = [
          source.kind === 'note' && 'My note',
          source.title,
          source.label,
          source.kind !== 'note' && source.doc_kind,
          utc.transform(source.published_at),
          pages(source),
        ];
        return `[${source.no}] ${about.filter(Boolean).join(', ')}`;
      }),
    ].join('\n');
    this.said = this.trouble = '';
    this.copied = this.clipboard.copy(text);
    if (!this.copied) {
      this.trouble = 'The answer was not copied. Select the text and copy it.';
      return;
    }
    this.copy.emit();
    // The word "Copied" goes after a moment, so that the next copy says it again.
    clearTimeout(this.copiedTimer);
    this.copiedTimer = setTimeout(() => (this.copied = false), 3000);
  }

  /** A second press of a chosen thumb takes the rating back. */
  up(): void {
    this.send({ rating: this.rated === 'up' ? 'none' : 'up' });
  }

  /** The thumbs-down opens and closes its form. */
  poorAnswer(): void {
    if (this.rated === 'down' && !this.asking) this.send({ rating: 'none' });
    else this.asking = !this.asking;
  }

  down(): void {
    this.send({ rating: 'down', reason: this.reason, comment: this.comment.trim() || null });
    this.poor?.nativeElement.focus();
  }

  /** The form leaves the screen: the focus goes to the control that opened it. */
  cancel(): void {
    this.asking = false;
    this.poor?.nativeElement.focus();
  }

  private send(body: FeedbackRequest): void {
    if (this.sending) return;
    this.asking = this.copied = false;
    this.said = this.trouble = '';
    this.sending = body.rating;
    this.feedback.emit(body);
  }
}

/** Each sentence cites notes or reports, never both: a heading stands where the kind changes. */
export function headingsOf(turn: ShownTurn): Map<number, string> {
  const headings = new Map<number, string>();
  if (turn.evidence_from !== 'both') return headings;
  let last = '';
  for (const block of turn.blocks) {
    if (block.kind === 'notice' || !block.citations.length) continue;
    const heading = citesNote(turn, block) ? 'From your notes' : 'From published reports';
    if (heading !== last) headings.set(block.seq, heading);
    last = heading;
  }
  return headings;
}
