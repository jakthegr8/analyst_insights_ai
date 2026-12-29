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
  FeedbackRequest,
  Health,
  MyList,
  MyListRequest,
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

  /** The address of the development sign-in. The route exists only in a development build. */
  devLogin(as: string, next = '/'): string {
    return `/dev/login?as=${encodeURIComponent(as)}&next=${encodeURIComponent(next)}`;
  }
}
