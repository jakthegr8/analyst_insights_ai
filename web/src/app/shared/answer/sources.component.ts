import { Component, ElementRef, EventEmitter, inject, Input, Output } from '@angular/core';

import { Source } from '../../core/api.types';
import { UtcPipe } from './utc.pipe';

/** The sources of one report, under one title. A fact with no report stands alone. */
interface ReportSources {
  key: string;
  title: string;
  /** "Company note · 26 Sep 2025 · Analyst A" */
  meta: string;
  sources: Source[];
  stated: Source['stated'];
  newer: Source['newer_report'];
  /** The user cannot open this report. */
  closed: boolean;
  /** A private note of the user, and what happened to it since the answer. */
  note: boolean;
  state: Source['note_state'];
}

/** The place in a note as the parameter of its screen: "Page 14", "Paragraph 2" or "0:04:21". */
export function placeParams(place: string | null | undefined): Record<string, number> {
  const time = /^(\d+):(\d\d):(\d\d)$/.exec(place ?? '');
  if (time) return { t: Number(time[1]) * 3600 + Number(time[2]) * 60 + Number(time[3]) };
  const [, kind, no] = /^(page|paragraph)s? (\d+)/i.exec(place ?? '') ?? [];
  if (!kind) return {};
  return kind.toLowerCase() === 'page' ? { page: Number(no) } : { p: Number(no) };
}

/** What the link of a note says: where it leads in the note. */
export function noteLinkText(source: Source): string {
  const { page, t } = placeParams(source.place);
  if (page) return `Open page ${page}`;
  return t === undefined ? 'Open the note' : `Play from ${source.place}`;
}

/** The text to mark in the file: none for the summary of the whole report, which is not in it. */
export function textToMark(source: Source): string | null {
  return source.whole_report ? null : source.quote;
}

/**
 * The source list, one box for each report: its passages with number, pages and quote, the
 * stated rating and target, the current rating and target when a source has `current`, and the
 * newer-report note.
 */
@Component({
  selector: 'aia-sources',
  standalone: false,
  templateUrl: './sources.component.html',
  styleUrl: './panel.css',
})
export class SourcesComponent {
  @Input() sources: Source[] = [];
  /** The number (`no`) of the source that is shown as active, or `null`. */
  @Input() active: number | null = null;
  /** The answer read notes: a source from a report then says that it is one. */
  @Input() labels = false;
  @Output() readonly openReport = new EventEmitter<Source>();
  /** The user chooses the number of a source: its sentences are marked. `null`: none is chosen. */
  @Output() readonly choose = new EventEmitter<Source | null>();
  /** The user leaves a source with the Escape key. */
  @Output() readonly leave = new EventEmitter<Source>();

  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);
  private grouped: { from: Source[]; reports: ReportSources[] } = { from: [], reports: [] };

  /** The reports in the order of their first source. */
  get reports(): ReportSources[] {
    if (this.grouped.from !== this.sources) {
      this.grouped = { from: this.sources, reports: group(this.sources) };
    }
    return this.grouped.reports;
  }

  /** Moves the focus to the active source, after the user chose its number in an answer. */
  focusActive(): void {
    // After the change of `active` is on the screen.
    setTimeout(() => this.host.nativeElement.querySelector<HTMLElement>('.active')?.focus());
  }

  readonly pagesOf = pages;
  readonly noteLinkText = noteLinkText;

  /** The server cuts a long quote at a word end: the dots say that the text goes on. */
  quoteOf(source: Source): string {
    const quote = cells(source.quote ?? '');
    return /[.!?…:;"”’)\]]$/.test(quote) ? quote : `${quote}…`;
  }

  reportLink(documentId: string, page?: number | null): string {
    return `#/reports/${encodeURIComponent(documentId)}${page ? `?page=${page}` : ''}`;
  }

  noteLink(source: Source): string {
    const [place] = Object.entries(placeParams(source.place));
    const query = place ? `?${place.join('=')}` : '';
    return `#/notes/${encodeURIComponent(source.note_id ?? '')}${query}`;
  }

  /** A plain click goes through the router, which carries the passage to mark. */
  open(event: MouseEvent, source: Source): void {
    if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    this.openReport.emit(source);
  }
}

/**
 * The rows of a table of a report come as "Rating | Buy". A row of two cells reads
 * "Rating: Buy", and a longer row has a dot between its cells.
 */
export function cells(text: string): string {
  if (!text.includes(' | ')) return text;
  return text
    .split('\n')
    .map((row) => {
      const parts = row.split(' | ');
      return parts.length === 2 ? parts.join(': ') : parts.join(' · ');
    })
    .join('\n');
}

/** "page 3", "pages 3 to 4", the place in a note, or nothing for a source with no page. */
export function pages(source: Source): string {
  if (source.kind === 'note') return source.place ?? '';
  const { page_from: from, page_to: to } = source;
  if (from === null) return '';
  return to === null || to === from ? `page ${from}` : `pages ${from} to ${to}`;
}

function group(sources: Source[]): ReportSources[] {
  const utc = new UtcPipe();
  const reports = new Map<string, ReportSources>();
  for (const source of sources) {
    const note = source.kind === 'note';
    const key = note
      ? `note-${source.note_id}@${source.version}`
      : source.document_id
        ? `${source.document_id}@${source.version}`
        : `no-${source.no}`;
    let report = reports.get(key);
    if (!report) {
      const about = [note ? null : source.doc_kind, utc.transform(source.published_at), source.analyst_name];
      report = {
        key,
        title: source.title ?? source.label ?? '',
        meta: about.filter(Boolean).join(' · '),
        sources: [],
        stated: null,
        newer: null,
        closed: false,
        note,
        state: null,
      };
      reports.set(key, report);
    }
    report.sources.push(source);
    report.stated ??= source.stated;
    report.newer ??= source.newer_report;
    report.closed ||= !note && source.can_open === false;
    report.state ??= source.note_state;
  }
  return [...reports.values()];
}
