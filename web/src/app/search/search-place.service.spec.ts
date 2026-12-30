import { TestBed } from '@angular/core/testing';

import { FACETS, RAIL } from '../shared/report-viewer/sample-replies';
import { SearchPlace, SearchPlaceService } from './search-place.service';

describe('SearchPlaceService', () => {
  const PLACE: SearchPlace = {
    filters: { sector: 'Transportation' },
    company: RAIL,
    applied: { sector: 'Transportation', company: RAIL.company_key },
    inUse: '',
    page: 2,
    turnId: '0b6f1c1e-2f0a-4c57-9d58-1f6f3f0c2a11',
    hitPage: 1,
  };
  let places: SearchPlaceService;

  beforeEach(() => (places = TestBed.inject(SearchPlaceService)));

  it('gives a user the place that the user left, once', () => {
    places.keep('u_one', PLACE);
    expect(places.take('u_one')).toBe(PLACE);
    expect(places.take('u_one')).toBeNull();
  });

  it('gives another user of the same page nothing, and drops the place', () => {
    places.keep('u_one', PLACE);
    expect(places.take('u_two')).toBeNull();
    // The first user signs in again on the same page: the place is not there any more.
    expect(places.take('u_one')).toBeNull();
  });

  it('gives the filter values to their user only, at every return', () => {
    places.keepFacets('u_one', FACETS);
    expect(places.facets('u_one')).toBe(FACETS);
    expect(places.facets('u_one')).toBe(FACETS);
    expect(places.facets('u_two')).toBeNull();
    expect(places.facets('u_one')).toBeNull();
    places.keepFacets('', FACETS);
    expect(places.facets('')).toBeNull();
  });

  it('keeps nothing when nobody is signed in', () => {
    places.keep('', PLACE);
    expect(places.take('')).toBeNull();
  });

  it('keeps the place in memory only: the browser stores nothing', () => {
    localStorage.clear();
    sessionStorage.clear();
    places.keep('u_one', PLACE);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });
});
