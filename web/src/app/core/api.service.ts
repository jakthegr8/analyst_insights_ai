import { Injectable } from '@angular/core';
import { Observable } from 'rxjs';

import {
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
  SessionState,
  SignInRequest,
  StarterList,
  StartersQuery,
  Turn,
  TurnAccepted,
  TurnRequest,
} from './api.types';
import { notBuilt } from './not-built';

/**
 * The API client: one method per operation of contracts/openapi.yaml, named as its
 * `operationId`. Every call goes to the same origin through `HttpClient`.
 *
 * Stub with the final signatures. Session S7 writes the bodies; session S8 calls the methods.
 * Two operations are not calls of `HttpClient`, so their methods give the address:
 * `streamTurn` (an event stream, opened by `TurnStreamService`) and `devLogin` (a page
 * address that the browser opens; the reply is a redirect).
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  getHealth(): Observable<Health> {
    return notBuilt('S7', 'ApiService.getHealth');
  }

  signIn(body: SignInRequest): Observable<SessionState> {
    void body;
    return notBuilt('S7', 'ApiService.signIn');
  }

  getSession(): Observable<SessionState> {
    return notBuilt('S7', 'ApiService.getSession');
  }

  signOut(): Observable<void> {
    return notBuilt('S7', 'ApiService.signOut');
  }

  changePassword(body: PasswordChangeRequest): Observable<void> {
    void body;
    return notBuilt('S7', 'ApiService.changePassword');
  }

  createTurn(body: TurnRequest): Observable<TurnAccepted> {
    void body;
    return notBuilt('S7', 'ApiService.createTurn');
  }

  getTurn(turnId: string): Observable<Turn> {
    void turnId;
    return notBuilt('S7', 'ApiService.getTurn');
  }

  /** The address of the event stream of a turn. */
  streamTurn(turnId: string): string {
    return `/api/turns/${encodeURIComponent(turnId)}/events`;
  }

  sendFeedback(turnId: string, body: FeedbackRequest): Observable<void> {
    void [turnId, body];
    return notBuilt('S7', 'ApiService.sendFeedback');
  }

  recordCopy(turnId: string): Observable<void> {
    void turnId;
    return notBuilt('S7', 'ApiService.recordCopy');
  }

  listConversations(): Observable<ConversationList> {
    return notBuilt('S7', 'ApiService.listConversations');
  }

  getConversation(conversationId: string): Observable<Conversation> {
    void conversationId;
    return notBuilt('S7', 'ApiService.getConversation');
  }

  listStarters(query: StartersQuery): Observable<StarterList> {
    void query;
    return notBuilt('S7', 'ApiService.listStarters');
  }

  searchCompanies(q: string): Observable<CompanyOptionList> {
    void q;
    return notBuilt('S7', 'ApiService.searchCompanies');
  }

  listReports(query: ReportsQuery = {}): Observable<ReportList> {
    void query;
    return notBuilt('S7', 'ApiService.listReports');
  }

  getReportFacets(): Observable<ReportFacets> {
    return notBuilt('S7', 'ApiService.getReportFacets');
  }

  getReport(documentId: string): Observable<ReportDetail> {
    void documentId;
    return notBuilt('S7', 'ApiService.getReport');
  }

  /** The PDF of a report. */
  getReportFile(documentId: string): Observable<Blob> {
    void documentId;
    return notBuilt('S7', 'ApiService.getReportFile');
  }

  getCoverage(query: CoverageQuery = {}): Observable<CoverageList> {
    void query;
    return notBuilt('S7', 'ApiService.getCoverage');
  }

  getMyList(): Observable<MyList> {
    return notBuilt('S7', 'ApiService.getMyList');
  }

  putMyList(body: MyListRequest): Observable<MyList> {
    void body;
    return notBuilt('S7', 'ApiService.putMyList');
  }

  /** The address of the development sign-in. The route exists only in a development build. */
  devLogin(as: string, next = '/'): string {
    return `/dev/login?as=${encodeURIComponent(as)}&next=${encodeURIComponent(next)}`;
  }
}
