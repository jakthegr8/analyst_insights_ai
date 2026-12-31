/**
 * The types of the API by name. Session S0 owns this file and `api.schema.ts`, which is
 * generated from contracts/openapi.yaml (`npm run api:types`). Import the types from here.
 */
import type { components, operations } from './api.schema';

type Schemas = components['schemas'];

/** The JSON body of the 200 reply of an operation. */
type Reply<Name extends keyof operations> = operations[Name] extends {
  responses: { 200: { content: { 'application/json': infer Body } } };
}
  ? Body
  : never;

/** The query parameters of an operation. */
type Query<Name extends keyof operations> = NonNullable<operations[Name]['parameters']['query']>;

/** The JSON body of the request of an operation. */
type Body<Name extends keyof operations> = operations[Name] extends {
  requestBody: { content: { 'application/json': infer Sent } };
}
  ? Sent
  : never;

// Errors
export type ApiError = Schemas['Error'];
export type ApiErrorCode = ApiError['error']['code'];

// Session
export type Health = Reply<'getHealth'>;
export type SignInRequest = Schemas['SignInRequest'];
export type PasswordChangeRequest = Schemas['PasswordChangeRequest'];
export type User = Schemas['User'];
export type SessionState = Schemas['SessionState'];
export type Transcription = Schemas['Transcription'];

// Turns
export type TurnRequest = Schemas['TurnRequest'];
/** What a question reads: the published reports, the notes of the user, or both. */
export type AnswerFrom = NonNullable<TurnRequest['sources']>;
export type TurnAccepted = Schemas['TurnAccepted'];
export type FeedbackRequest = Schemas['FeedbackRequest'];
export type Turn = Schemas['turn'];
export type Block = Schemas['block'];
export type Source = Schemas['source'];
export type Fact = Schemas['fact'];
export type Decline = Schemas['decline'];
export type Checks = Schemas['checks'];
export type Suggestion = Schemas['suggestion'];
export type StreamEvent = Schemas['StreamEvent'];
export type StreamEventName = StreamEvent['event'];
export type ConversationSummary = Schemas['ConversationSummary'];
export type ConversationList = Reply<'listConversations'>;
export type Conversation = Reply<'getConversation'>;
export type StartersQuery = Query<'listStarters'>;
export type StarterList = Reply<'listStarters'>;

// Reports and companies
export type CompanyOption = Schemas['CompanyOption'];
export type CompanyOptionList = Reply<'searchCompanies'>;
export type ReportsQuery = Query<'listReports'>;
export type ReportListItem = Schemas['ReportListItem'];
export type ReportList = Schemas['ReportList'];
export type ReportFacets = Schemas['ReportFacets'];
export type AnalystOption = Schemas['AnalystOption'];
export type KeyFact = Schemas['KeyFact'];
export type ReportDetail = Schemas['ReportDetail'];
export type ResearchArea = Schemas['research_area'];

// Coverage
export type CoverageQuery = Query<'getCoverage'>;
export type CoverageRow = Schemas['CoverageRow'];
export type CoverageList = Schemas['CoverageList'];
export type Brief = Schemas['Brief'];
export type MyList = Schemas['MyList'];
export type MyListRequest = Body<'putMyList'>;

// Quarterly results
export type ResultsQuery = Query<'listResults'>;
export type ResultsSeason = Schemas['ResultsSeason'];
export type ResultsRow = Schemas['ResultsRow'];
export type ResultsDetail = Schemas['ResultsDetail'];
export type ResultsComparison = Schemas['ResultsComparison'];
export type ResultsChange = Schemas['ResultsChange'];
export type ResultsSource = Schemas['ResultsSource'];
export type ResultsHistory = Schemas['ResultsHistory'];

// Private notes, NAV models and drafts
export type NoteList = Schemas['NoteList'];
export type NoteItem = Schemas['NoteItem'];
export type NoteSummary = Schemas['NoteSummary'];
export type NoteDetail = Schemas['NoteDetail'];
export type NoteLimits = Schemas['NoteLimits'];
export type NoteChange = Schemas['NoteChange'];
export type NoteUse = Schemas['NoteUse'];
export type NotePart = Schemas['part'];
export type ModelList = Schemas['ModelList'];
export type ModelSummary = Schemas['ModelSummary'];
export type ModelRequest = Schemas['ModelRequest'];
export type ModelChange = Schemas['ModelChange'];
export type ModelDetail = Schemas['ModelDetail'];
export type InputChange = Schemas['InputChange'];
export type NavModel = Schemas['nav_model'];
export type NavInput = Schemas['model_input'];
export type NavResult = Schemas['nav_result'];
export type InputName = Schemas['input_name'];
export type NoteQuote = Schemas['note_quote'];
export type DraftList = Schemas['DraftList'];
export type DraftSummary = Schemas['DraftSummary'];
export type DraftDetail = Schemas['DraftDetail'];
export type DraftSection = Schemas['draft_section'];
