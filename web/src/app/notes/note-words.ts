import { HttpErrorResponse } from '@angular/common/http';

import { ApiError, NoteDetail, NoteSummary } from '../core/api.types';

export const KINDS: { value: NoteSummary['kind']; text: string }[] = [
  { value: 'meeting', text: 'Meeting' },
  { value: 'call', text: 'Call' },
  { value: 'document', text: 'Document' },
  { value: 'other', text: 'Other' },
];

/** "Meeting", "Call", "Document" or "Other". */
export function kindText({ kind }: NoteSummary): string {
  return KINDS.find(({ value }) => value === kind)!.text;
}

/** "2 notes", "1 note". */
export function counted(count: number, one: string, more = `${one}s`): string {
  return `${count} ${count === 1 ? one : more}`;
}

/** "PDF, 38 pages", "Recording, 42 minutes" or "Typed". */
export function sourceText(note: NoteSummary): string {
  if (note.source === 'typed') return 'Typed';
  if (note.source === 'pdf') {
    return note.page_count ? `PDF, ${counted(note.page_count, 'page')}` : 'PDF';
  }
  if (!note.seconds) return 'Recording';
  const minutes = Math.round(note.seconds / 60);
  return `Recording, ${minutes ? counted(minutes, 'minute') : 'under 1 minute'}`;
}

export function companyText(company: NoteSummary['company']): string {
  return company ? `${company.name} (${company.ticker})` : '';
}

/** Why the reading of a note failed: the state, and what the user can do. */
export function failedText({ reason, source }: NoteSummary): { state: string; help: string } {
  if (reason === 'no_text') {
    return source === 'recording'
      ? { state: 'No speech found', help: 'The recording holds no words that can be read.' }
      : { state: 'No text found', help: 'The file holds too little text that can be read.' };
  }
  if (reason === 'too_long') return { state: 'Too long', help: 'The note holds too much text.' };
  return { state: 'Not read', help: 'The file cannot be read.' };
}

/** The numbered paragraphs of a typed note. An empty line is none. */
export function paragraphs(note: Pick<NoteDetail, 'text'>): string[] {
  return (note.text ?? '')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}

/** The time in a recording: "0:04:21". */
export function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  const two = (value: number) => String(value).padStart(2, '0');
  return `${Math.floor(whole / 3600)}:${two(Math.floor(whole / 60) % 60)}:${two(whole % 60)}`;
}

const LIST = new Intl.ListFormat('en-GB', { type: 'conjunction' });

/** "Page 2", "Page 12", "Page 14": "pages 2, 12 and 14". */
export function placesText(places: string[]): string {
  const kinds = new Map<string, string[]>();
  for (const place of places) {
    const [, kind, no] = /^(Page|Paragraph) (\d+)$/.exec(place) ?? ['', '', place];
    kinds.set(kind, [...(kinds.get(kind) ?? []), no]);
  }
  return [...kinds]
    .map(([kind, all]) =>
      `${kind.toLowerCase()}${kind && all.length > 1 ? 's' : ''} ${LIST.format(all)}`.trim(),
    )
    .join(', ');
}

export function listed(words: string[]): string {
  return LIST.format(words);
}

export function today(): string {
  return new Date().toISOString().slice(0, 10);
}

/** What the server says of a request that failed. */
export function messageOf(error: HttpErrorResponse): string {
  if (error.status === 0) return 'No connection to the server. Check the network and try again.';
  const body = error.error as Partial<ApiError> | null;
  return body?.error?.message ?? 'This did not work. Try again.';
}

export function codeOf(error: HttpErrorResponse): string | undefined {
  return (error.error as Partial<ApiError> | null)?.error?.code;
}

/** Of a request for a file: its error is a file too. */
export async function fileMessageOf(error: HttpErrorResponse): Promise<string> {
  if (!(error.error instanceof Blob)) return messageOf(error);
  const text = await error.error.text();
  let body: unknown = null;
  try {
    body = JSON.parse(text);
  } catch {
    // A reply of something between the browser and the server: no message in it.
  }
  return messageOf(new HttpErrorResponse({ status: error.status, error: body }));
}

/** Gives the browser a file to save. */
export function save(file: Blob, name: string): void {
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  // A character that a file name cannot hold in every system.
  link.download = name.replace(/[\\/:*?"<>|]+/g, ' ').trim();
  link.click();
  // The browser reads the address after this call: Safari saves nothing when it is gone by then.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
