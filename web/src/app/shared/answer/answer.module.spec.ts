import { provideHttpClient } from '@angular/common/http';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { Checks, Source, Suggestion, Turn } from '../../core/api.types';
import { AnswerModule } from './answer.module';

/** A screen that uses every shared part with every input and output of the specification. */
@Component({
  standalone: false,
  template: `
    <aia-ask-box
      placeholder="Ask a question"
      [starters]="starters"
      [busy]="false"
      (ask)="seen.push($event.text)"
    ></aia-ask-box>
    <aia-turn
      [turn]="turn"
      (openSource)="seen.push($event.no)"
      (askAllReports)="seen.push('all')"
      (chooseOption)="seen.push($event)"
      (feedback)="seen.push($event.rating)"
      (copy)="seen.push('copy')"
    ></aia-turn>
    <aia-sources [sources]="sources" [active]="1" (openReport)="seen.push($event.no)"></aia-sources>
    <aia-checks [checks]="checks"></aia-checks>
    <aia-suggestions [items]="starters" (pick)="seen.push($event.suggestion_id)"></aia-suggestions>
    <aia-brief [brief]="null" [failed]="false" [busy]="false" (ask)="seen.push($event)"></aia-brief>
  `,
})
class HostComponent {
  starters: Suggestion[] = [];
  sources: Source[] = [];
  checks: Checks | null = null;
  turn = { turn_id: 't1', status: 'running', blocks: [], sources: [] } as unknown as Turn;
  seen: unknown[] = [];
}

describe('AnswerModule', () => {
  it('gives the shared parts with the inputs and outputs of the specification', async () => {
    await TestBed.configureTestingModule({
      declarations: [HostComponent],
      imports: [AnswerModule],
      providers: [provideHttpClient()],
    }).compileComponents();
    const fixture = TestBed.createComponent(HostComponent);
    fixture.detectChanges();
    const page: HTMLElement = fixture.nativeElement;
    for (const part of ['ask-box', 'turn', 'sources', 'checks', 'suggestions', 'brief']) {
      expect(page.querySelector(`aia-${part}`)).withContext(part).not.toBeNull();
    }
  });
});
