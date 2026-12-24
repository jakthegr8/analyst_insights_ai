import { Clipboard } from '@angular/cdk/clipboard';
import {
  Component,
  EventEmitter,
  inject,
  Input,
  OnChanges,
  Output,
  SimpleChanges,
} from '@angular/core';

import { Block, FeedbackRequest, Source } from '../../core/api.types';
import { ShownTurn, TurnStep } from '../../core/turn-runner.service';
import { pages } from './sources.component';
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
  styleUrl: './turn.component.css',
})
export class TurnComponent implements OnChanges {
  @Input({ required: true }) turn!: ShownTurn;
  /** The number (`no`) of the source that the screen shows as chosen: its sentences are marked. */
  @Input() active: number | null = null;
  /** The user opens the source of a citation. */
  @Output() readonly openSource = new EventEmitter<Source>();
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

  copied = false;
  rated: FeedbackRequest['rating'] | null = null;
  /** The reason form of a thumbs-down is open. */
  asking = false;
  reason: FeedbackRequest['reason'] = null;
  comment = '';

  private readonly clipboard = inject(Clipboard);

  ngOnChanges(changes: SimpleChanges): void {
    const before: ShownTurn | undefined = changes['turn']?.previousValue;
    if (before && before.turn_id !== this.turn.turn_id) {
      this.copied = this.asking = false;
      this.rated = this.reason = null;
      this.comment = '';
    }
  }

  get stepText(): string {
    return this.turn.step ? STEPS[this.turn.step] : 'Sending the question…';
  }

  get sentences(): Block[] {
    return this.turn.blocks.filter(({ kind }) => kind === 'sentence' || kind === 'passage');
  }

  cite(no: number): void {
    const source = this.turn.sources.find((item) => item.no === no);
    if (source) this.openSource.emit(source);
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
    if (this.copied) this.copy.emit();
  }

  up(): void {
    this.asking = false;
    this.rated = 'up';
    this.feedback.emit({ rating: 'up' });
  }

  down(): void {
    this.asking = false;
    this.rated = 'down';
    this.feedback.emit({
      rating: 'down',
      reason: this.reason,
      comment: this.comment.trim() || null,
    });
  }
}
