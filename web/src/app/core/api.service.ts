import { HttpClient, HttpResponse } from '@angular/common/http';
import { inject, Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import {
  Brief,
  CompanyOptionList,
  Conversation,
  ConversationList,
  CoverageList,
  CoverageQuery,
  DraftDetail,
  DraftList,
  DraftSummary,
  FeedbackRequest,
  Health,
  ModelChange,
  ModelDetail,
  ModelList,
  ModelRequest,
  MyList,
  MyListRequest,
  NoteChange,
  NoteDetail,
  NoteList,
  PasswordChangeRequest,
  ReportDetail,
  ReportFacets,
  ReportList,
  ReportsQuery,
  ResultsDetail,
  ResultsQuery,
  ResultsSeason,
  SessionState,
  SignInRequest,
  StarterList,
  StartersQuery,
  Transcription,
  Turn,
  TurnAccepted,
  TurnRequest,
} from './api.types';

/** The parameters that have a value: `HttpClient` would send `undefined` as a word. */
function given(query: object): Record<string, string | number | boolean> {
  return Object.fromEntries(Object.entries(query).filter(([, value]) => value != null));
}

/**
 * The API client: one method per operation of contracts/openapi.yaml, named as its
 * `operationId`. Every call goes to the same origin through `HttpClient`.
 *
 * Two operations are not calls of `HttpClient`, so their methods give the address:
 * `streamTurn` (an event stream, opened by `TurnStreamService`) and `devLogin` (a page
 * address that the browser opens; the reply is a redirect).
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);

  getHealth(): Observable<Health> {
    return this.http.get<Health>('/healthz');
  }

  signIn(body: SignInRequest): Observable<SessionState> {
    return this.http.post<SessionState>('/api/session', body);
  }

  getSession(): Observable<SessionState> {
    return this.http.get<SessionState>('/api/session');
  }

  signOut(): Observable<void> {
    return this.http.delete<void>('/api/session');
  }

  changePassword(body: PasswordChangeRequest): Observable<void> {
    return this.http.post<void>('/api/session/password', body);
  }

  createTurn(body: TurnRequest): Observable<TurnAccepted> {
    return this.http.post<TurnAccepted>('/api/turns', body);
  }

  getTurn(turnId: string): Observable<Turn> {
    return this.http.get<Turn>(`/api/turns/${encodeURIComponent(turnId)}`);
  }

  /** The address of the event stream of a turn. */
  streamTurn(turnId: string): string {
    return `/api/turns/${encodeURIComponent(turnId)}/events`;
  }

  suggestLater(turnId: string): Observable<StarterList> {
    return this.http.post<StarterList>(
      `/api/turns/${encodeURIComponent(turnId)}/suggestions`,
      null,
    );
  }

  sendFeedback(turnId: string, body: FeedbackRequest): Observable<void> {
    return this.http.post<void>(`/api/turns/${encodeURIComponent(turnId)}/feedback`, body);
  }

  recordCopy(turnId: string): Observable<void> {
    return this.http.post<void>(`/api/turns/${encodeURIComponent(turnId)}/copy`, null);
  }

  listConversations(): Observable<ConversationList> {
    return this.http.get<ConversationList>('/api/conversations');
  }

  getConversation(conversationId: string): Observable<Conversation> {
    return this.http.get<Conversation>(
      `/api/conversations/${encodeURIComponent(conversationId)}`,
    );
  }

  /** For the user it is gone. The records of the firm are kept. */
  deleteConversation(conversationId: string): Observable<void> {
    return this.http.delete<void>(`/api/conversations/${encodeURIComponent(conversationId)}`);
  }

  /** The text as sound, for an `AudioContext`. */
  readAloud(text: string): Observable<ArrayBuffer> {
    return this.http.post('/api/speech', { text }, { responseType: 'arraybuffer' });
  }

  transcribe(audio: Blob): Observable<Transcription> {
    return this.http.post<Transcription>('/api/speech/transcription', audio);
  }

  listStarters(query: StartersQuery): Observable<StarterList> {
    return this.http.get<StarterList>('/api/starters', { params: given(query) });
  }

  /** `with_reports`: only the companies for which `listReports` gives the user a report. */
  searchCompanies(q: string, with_reports?: true): Observable<CompanyOptionList> {
    return this.http.get<CompanyOptionList>('/api/companies', {
      params: given({ q, with_reports }),
    });
  }

  listReports(query: ReportsQuery = {}): Observable<ReportList> {
    return this.http.get<ReportList>('/api/reports', { params: given(query) });
  }

  getReportFacets(): Observable<ReportFacets> {
    return this.http.get<ReportFacets>('/api/reports/facets');
  }

  getReport(documentId: string): Observable<ReportDetail> {
    return this.http.get<ReportDetail>(`/api/reports/${encodeURIComponent(documentId)}`);
  }

  /**
   * The PDF of a report. With the tag of a file that the page holds, the server replies 304 for
   * that file: `HttpClient` gives a 304 as an error.
   */
  getReportFile(documentId: string, ifNoneMatch?: string): Observable<HttpResponse<Blob>> {
    return this.http.get(`/api/reports/${encodeURIComponent(documentId)}/file`, {
      headers: ifNoneMatch ? { 'If-None-Match': ifNoneMatch } : {},
      observe: 'response',
      responseType: 'blob',
    });
  }

  getCoverage(query: CoverageQuery = {}): Observable<CoverageList> {
    return this.http.get<CoverageList>('/api/coverage', { params: given(query) });
  }

  getBrief(): Observable<Brief> {
    return this.http.get<Brief>('/api/brief');
  }

  listResults(query: ResultsQuery = {}): Observable<ResultsSeason> {
    return this.http.get<ResultsSeason>('/api/results', { params: given(query) });
  }

  getResults(documentId: string): Observable<ResultsDetail> {
    return this.http.get<ResultsDetail>(`/api/results/${encodeURIComponent(documentId)}`);
  }

  getMyList(): Observable<MyList> {
    return this.http.get<MyList>('/api/my-list');
  }

  putMyList(body: MyListRequest): Observable<MyList> {
    return this.http.put<MyList>('/api/my-list', body);
  }

  /** `words`: only the notes that hold each of these words. */
  listNotes(words?: string): Observable<NoteList> {
    return this.http.get<NoteList>('/api/notes', { params: given({ words: words || null }) });
  }

  /** The fields of the form, with `text` or `file`. */
  createNote(form: FormData): Observable<NoteDetail> {
    return this.http.post<NoteDetail>('/api/notes', form);
  }

  getNote(noteId: string): Observable<NoteDetail> {
    return this.http.get<NoteDetail>(`/api/notes/${encodeURIComponent(noteId)}`);
  }

  updateNote(noteId: string, body: NoteChange): Observable<NoteDetail> {
    return this.http.put<NoteDetail>(`/api/notes/${encodeURIComponent(noteId)}`, body);
  }

  deleteNote(noteId: string): Observable<void> {
    return this.http.delete<void>(`/api/notes/${encodeURIComponent(noteId)}`);
  }

  restoreNote(noteId: string): Observable<NoteDetail> {
    return this.http.post<NoteDetail>(`/api/notes/${encodeURIComponent(noteId)}/restore`, null);
  }

  /** The PDF or the sound of a note. */
  getNoteFile(noteId: string): Observable<Blob> {
    return this.file(`/api/notes/${encodeURIComponent(noteId)}/file`);
  }

  listModels(): Observable<ModelList> {
    return this.http.get<ModelList>('/api/models');
  }

  createModel(body: ModelRequest): Observable<ModelDetail> {
    return this.http.post<ModelDetail>('/api/models', body);
  }

  getModel(modelId: string): Observable<ModelDetail> {
    return this.http.get<ModelDetail>(`/api/models/${encodeURIComponent(modelId)}`);
  }

  updateModel(modelId: string, body: ModelChange): Observable<ModelDetail> {
    return this.http.put<ModelDetail>(`/api/models/${encodeURIComponent(modelId)}`, body);
  }

  deleteModel(modelId: string): Observable<void> {
    return this.http.delete<void>(`/api/models/${encodeURIComponent(modelId)}`);
  }

  proposeInputs(modelId: string): Observable<ModelDetail> {
    return this.http.post<ModelDetail>(
      `/api/models/${encodeURIComponent(modelId)}/proposals`,
      null,
    );
  }

  getModelWorkbook(modelId: string): Observable<Blob> {
    return this.file(`/api/models/${encodeURIComponent(modelId)}/workbook`);
  }

  listDrafts(): Observable<DraftList> {
    return this.http.get<DraftList>('/api/drafts');
  }

  createDraft(modelId: string): Observable<DraftSummary> {
    return this.http.post<DraftSummary>('/api/drafts', { model_id: modelId });
  }

  getDraft(draftId: string): Observable<DraftDetail> {
    return this.http.get<DraftDetail>(`/api/drafts/${encodeURIComponent(draftId)}`);
  }

  deleteDraft(draftId: string): Observable<void> {
    return this.http.delete<void>(`/api/drafts/${encodeURIComponent(draftId)}`);
  }

  getDraftFile(draftId: string): Observable<Blob> {
    return this.file(`/api/drafts/${encodeURIComponent(draftId)}/file`);
  }

  private file(address: string): Observable<Blob> {
    return this.http.get(address, { responseType: 'blob' });
  }

  /** The address of the development sign-in. The route exists only in a development build. */
  devLogin(as: string, next = '/'): string {
    return `/dev/login?as=${encodeURIComponent(as)}&next=${encodeURIComponent(next)}`;
  }
}
