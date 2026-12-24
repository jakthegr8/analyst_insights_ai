import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { PagerModule, Pages } from './pager.component';

@Component({
  standalone: false,
  template: `
    <ul>
      @for (row of pages.of(rows); track row) {
        <li>{{ row }}</li>
      }
    </ul>
    <aia-pager
      label="Pages of the list"
      [page]="pages.page(rows)"
      [pages]="pages.count(rows)"
      (pageChange)="pages.go($event)"
    ></aia-pager>
  `,
})
class HostComponent {
  rows = Array.from({ length: 23 }, (_, index) => index + 1);
  readonly pages = new Pages(10);
}

describe('aia-pager', () => {
  let page: HTMLElement;
  let host: HostComponent;
  let detect: () => void;

  const part = (id: string) => page.querySelector<HTMLButtonElement>(`[data-testid="${id}"]`);
  const shown = () => [...page.querySelectorAll('li')].map((item) => Number(item.textContent));
  const click = (id: string) => {
    part(id)?.click();
    detect();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ declarations: [HostComponent], imports: [PagerModule] });
    const fixture = TestBed.createComponent(HostComponent);
    host = fixture.componentInstance;
    page = fixture.nativeElement;
    detect = () => fixture.detectChanges();
    detect();
  });

  it('The pages of a list: Previous and Next, and the number of the page', () => {
    expect(shown()).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
    expect(part('page')?.textContent).toBe('Page 1 of 3');
    expect(page.querySelector('nav')?.getAttribute('aria-label')).toBe('Pages of the list');
    expect(part('previous-page')?.disabled).toBeTrue();
    click('next-page');
    click('next-page');
    expect(shown()).toEqual([21, 22, 23]);
    expect(part('page')?.textContent).toBe('Page 3 of 3');
    expect(part('next-page')?.disabled).toBeTrue();
    click('previous-page');
    expect(shown()[0]).toBe(11);
    // A screen reader hears the new page.
    expect(part('page')?.getAttribute('aria-live')).toBe('polite');
  });

  it('The pages of a list: a list that got shorter shows its last page', () => {
    click('next-page');
    click('next-page');
    host.rows = host.rows.slice(0, 12);
    detect();
    expect(part('page')?.textContent).toBe('Page 2 of 2');
    expect(shown()).toEqual([11, 12]);
  });

  it('The pages of a list: a list of one page shows no button', () => {
    host.rows = [1, 2, 3];
    detect();
    expect(page.querySelector('nav')).toBeNull();
    expect(shown()).toEqual([1, 2, 3]);
  });
});
