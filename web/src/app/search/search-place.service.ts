import { Injectable } from '@angular/core';

import { CompanyOption, ReportFacets, ReportsQuery } from '../core/api.types';

export type Filters = Omit<ReportsQuery, 'company' | 'page' | 'page_size'>;
export type Applied = Omit<ReportsQuery, 'page' | 'page_size'>;

/** What a user chose on the search screen. It holds no row, no hit and no text of an answer. */
export interface SearchPlace {
  /** What the filter fields hold, with the chosen company. */
  filters: Filters;
  /** A text: the user typed it and chose no company. */
  company: CompanyOption | string | null;
  /** The filters and the page of the list that is shown. */
  applied: Applied;
  /** These filters in words. */
  inUse: string;
  page: number;
  /** The topic search that is shown, and the page of its results. */
  turnId: string | null;
  hitPage: number;
}

/**
 * Where a user left the search screen, so that the way back shows it as it was
 * (docs/specs/09-web-ui.md, "Back to the report search"). It is kept in memory only: a filter can
 * name a company, and a reload of the page starts fresh.
 */
@Injectable({ providedIn: 'root' })
export class SearchPlaceService {
  private kept: { userKey: string; place: SearchPlace } | null = null;
  private values: { userKey: string; facets: ReportFacets } | null = null;

  /** Without a user nothing is kept. */
  keep(userKey: string, place: SearchPlace): void {
    this.kept = userKey ? { userKey, place } : null;
  }

  /** The place of this user, once. The place of another user of the same page is dropped. */
  take(userKey: string): SearchPlace | null {
    const kept = this.kept;
    this.kept = null;
    return kept?.userKey === userKey ? kept.place : null;
  }

  /** The filter values of the last read: the screen shows at once with them, and reads them again. */
  keepFacets(userKey: string, facets: ReportFacets): void {
    this.values = userKey ? { userKey, facets } : null;
  }

  /** The filter values of this user. Those of another user of the same page are dropped. */
  facets(userKey: string): ReportFacets | null {
    if (this.values?.userKey !== userKey) this.values = null;
    return this.values?.facets ?? null;
  }
}
