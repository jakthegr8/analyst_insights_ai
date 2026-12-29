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
