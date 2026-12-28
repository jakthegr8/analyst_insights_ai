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
} from '@angular/core';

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
  @Input({ required: true }) turn!: ShownTurn;
  /** The number (`no`) of the source that the screen shows as chosen: its sentences are marked. */
  @Input() active: number | null = null;
  /** How many reports the user can read. A decline after a search names the number. */
  @Input() reportCount: number | null = null;
  /** A copy or a feedback of this turn that the server did not take: the text to show. */
  @Input() problem = '';
  /** The user opens the source of a citation. */
  @Output() readonly openSource = new EventEmitter<Source>();
  /** The user chooses the number of the source that is shown as chosen: no source is chosen. */
  @Output() readonly clearSource = new EventEmitter<void>();
  /** The user stops the running turn. The control shows only on a screen that listens. */
  @Output() readonly stop = new EventEmitter<void>();
  /** The user asks the question of a failed turn again. */
  @Output() readonly again = new EventEmitter<void>();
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

  copied = false;
  /** A feedback of this turn went out. */
  sent = false;
  rated: FeedbackRequest['rating'] | null = null;
  /** The reason form of a thumbs-down is open. */
  asking = false;
  reason: FeedbackRequest['reason'] = null;
  comment = '';

  private readonly clipboard = inject(Clipboard);
  private copiedTimer?: ReturnType<typeof setTimeout>;

  ngOnChanges(changes: SimpleChanges): void {
    const before: ShownTurn | undefined = changes['turn']?.previousValue;
    if (before && before.turn_id !== this.turn.turn_id) {
      this.copied = this.sent = this.asking = false;
      this.rated = this.reason = null;
      this.comment = '';
    }
  }

  ngOnDestroy(): void {
    clearTimeout(this.copiedTimer);
  }

  /** The first sentence with a view tag: its hint shows by itself when the answer arrives. */
  get introSeq(): number | undefined {
    return this.turn.blocks.find(({ view }) => view && view !== 'firm')?.seq;
  }

  hintId(block: Block): string {
    return `view-hint-${this.turn.turn_id}-${block.seq}`;
  }

  /** Only fixed texts of the server, as under a greeting: no AI wrote them. The path of a turn
      comes at its end, so the blocks decide: the label must not show and then go. */
  get fixedReply(): boolean {
    return this.turn.blocks.every(({ kind, notice_kind }) => kind === 'notice' && !notice_kind);
  }

  get stepText(): string {
    return this.turn.step ? STEPS[this.turn.step] : 'Sending the question…';
  }

  /** A sentence of the answer gives the firm view: one line says so, in place of a tag on each. */
  get firmView(): boolean {
    return this.turn.blocks.some(({ view }) => view === 'firm');
  }

  readonly cells = cells;

  get sentences(): Block[] {
    return this.turn.blocks.filter(({ kind }) => kind === 'sentence' || kind === 'passage');
  }

  /**
   * What a decline after a search can say for sure: where the search looked. A path with no
   * search has no evidence gate, and then the line does not show.
   */
  get searched(): string {
    if (this.turn.decline?.reason !== 'no_evidence' || !this.turn.checks?.evidence_gate) return '';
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

  /** What the reader says: the label, then the released sentences with no citation numbers. */
  get spoken(): string {
    return [this.turn.label, ...this.sentences.map((block) => block.text)]
      .filter(Boolean)
      .join('\n');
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
          source.title,
          source.label,
          source.doc_kind,
          utc.transform(source.published_at),
          pages(source),
        ];
        return `[${source.no}] ${about.filter(Boolean).join(', ')}`;
      }),
    ].join('\n');
    this.copied = this.clipboard.copy(text);
    if (!this.copied) return;
    this.sent = false;
    this.copy.emit();
    // The word "Copied" goes after a moment, so that the next copy says it again.
    clearTimeout(this.copiedTimer);
    this.copiedTimer = setTimeout(() => (this.copied = false), 3000);
  }

  up(): void {
    this.asking = false;
    this.rated = 'up';
    this.copied = false;
    this.sent = true;
    this.feedback.emit({ rating: 'up' });
  }

  down(): void {
    this.asking = false;
    this.rated = 'down';
    this.copied = false;
    this.sent = true;
    this.feedback.emit({
      rating: 'down',
      reason: this.reason,
      comment: this.comment.trim() || null,
    });
  }
}
