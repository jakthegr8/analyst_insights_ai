import { TestBed } from '@angular/core/testing';
import { BehaviorSubject, NEVER, Subject } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { SpeechService } from '../../core/speech.service';
import { AnswerModule } from './answer.module';
import { AskBoxComponent } from './ask-box.component';
import { MicComponent, ReadAloudComponent } from './voice.components';

describe('The voice buttons', () => {
  let heard: Subject<string>;
  let writing: () => void;
  let held: boolean;
  let reader: BehaviorSubject<object | null>;
  let speech: {
    canListen: boolean;
    canRead: boolean;
    hasVoice: boolean;
    reading$: BehaviorSubject<object | null>;
    listen: (writing: () => void, held: boolean) => Subject<string>;
    finish: jasmine.Spy;
    read: jasmine.Spy;
    stop: jasmine.Spy;
  };

  const part = (root: HTMLElement, id: string) =>
    root.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  const text = (root: HTMLElement, id: string) => part(root, id)?.textContent?.trim();

  beforeEach(() => {
    reader = new BehaviorSubject<object | null>(null);
    speech = {
      canListen: true,
      canRead: true,
      hasVoice: true,
      reading$: reader,
      listen: (called, byPress) => {
        writing = called;
        held = byPress;
        return (heard = new Subject<string>());
      },
      finish: jasmine.createSpy('finish').and.returnValue(false),
      read: jasmine.createSpy('read').and.callFake((_text: string, by: object, noVoice: () => void) => {
        if (speech.hasVoice) reader.next(by);
        else noVoice();
      }),
      stop: jasmine.createSpy('stop').and.callFake(() => reader.next(null)),
    };
    TestBed.configureTestingModule({
      imports: [AnswerModule],
      providers: [
        { provide: SpeechService, useValue: speech },
        { provide: ApiService, useValue: { searchCompanies: () => NEVER } },
      ],
    });
  });

  function mic() {
    const fixture = TestBed.createComponent(MicComponent);
    const words: string[] = [];
    fixture.componentInstance.heard.subscribe((item) => words.push(item));
    fixture.detectChanges();
    const root: HTMLElement = fixture.nativeElement;
    const click = () => {
      part(root, 'mic')!.click();
      fixture.detectChanges();
    };
    return { fixture, root, words, click };
  }

  function readAloud(value: string) {
    const fixture = TestBed.createComponent(ReadAloudComponent);
    fixture.componentRef.setInput('text', value);
    fixture.detectChanges();
    const root: HTMLElement = fixture.nativeElement;
    const click = () => {
      part(root, 'read-aloud')!.click();
      fixture.detectChanges();
    };
    return { fixture, root, click };
  }

  it('A tool that cannot hold a button: a click listens for one phrase, a second one stops', () => {
    const { fixture, root, words, click } = mic();
    const button = part(root, 'mic')!;
    expect(button.getAttribute('aria-label')).toBe('Speak your question');
    expect(button.classList).not.toContain('on');

    click();
    expect(button.classList).toContain('on');
    expect(button.getAttribute('aria-label')).toBe('Stop listening');
    // The name tells the state. A pressed state beside it would read "Stop listening, pressed".
    expect(button.hasAttribute('aria-pressed')).toBeFalse();
    expect(text(root, 'mic-status')).toBe('Listening…');
    expect(held).toBeFalse();
    heard.next('rating on ZZRL');
    expect(words).toEqual(['rating on ZZRL']);
    // The browser stops after one phrase.
    heard.complete();
    fixture.detectChanges();
    expect(button.classList).not.toContain('on');

    click();
    const second = heard;
    click();
    expect(second.observed).toBeFalse();
    expect(button.classList).not.toContain('on');
    expect(text(root, 'mic-status')).toBe('');
  });

  it('The microphone: a square in the place of the microphone while it listens', () => {
    const { fixture, root, click } = mic();
    const states: boolean[] = [];
    fixture.componentInstance.listens.subscribe((state) => states.push(state));
    const icon = () => [...part(root, 'mic')!.querySelectorAll('svg > *')].map((e) => e.tagName);
    expect(icon()).toEqual(['path', 'path']);
    click();
    expect(icon()).toEqual(['rect']);
    // The screen shows no bar here: the note says that the microphone listens.
    expect(part(root, 'mic-status')!.getBoundingClientRect().width).toBeGreaterThan(40);
    heard.complete();
    fixture.detectChanges();
    expect(icon()).toEqual(['path', 'path']);
    expect(states).toEqual([true, false]);
  });

  it('The question box shows that it listens', () => {
    const fixture = TestBed.createComponent(AskBoxComponent);
    fixture.componentRef.setInput('placeholder', 'Ask about a company');
    fixture.detectChanges();
    const root: HTMLElement = fixture.nativeElement;
    const box = part(root, 'question') as HTMLTextAreaElement;
    const button = part(root, 'mic')!;
    const press = () => {
      button.click();
      fixture.detectChanges();
    };
    expect(box.placeholder).toBe('Ask about a company');
    expect(part(root, 'listening')).toBeNull();
    const height = root.querySelector('.ask-row')!.getBoundingClientRect().height;

    press();
    expect(box.placeholder).toBe('Listening…');
    const bar = part(root, 'listening')!;
    // Decoration: thin bars on the lower line of the field, which take no room.
    expect(bar.getAttribute('aria-hidden')).toBe('true');
    expect(bar.children.length).toBe(64);
    expect(getComputedStyle(bar).position).toBe('absolute');
    expect(root.querySelector('.ask-row')!.getBoundingClientRect().height).toBe(height);
    expect(bar.getBoundingClientRect().bottom).toBeLessThan(box.getBoundingClientRect().bottom);
    expect(button.getAttribute('aria-label')).toBe('Stop listening');
    expect(button.querySelector('rect')).not.toBeNull();
    // The box says it: the note beside the button is for a screen reader only.
    const note = part(root, 'mic-status')!;
    expect(note.getAttribute('role')).toBe('status');
    expect(note.textContent?.trim()).toBe('Listening…');
    expect(note.getBoundingClientRect().width).toBeLessThanOrEqual(1);

    // The words go into the box, and are not sent.
    const asked: unknown[] = [];
    fixture.componentInstance.ask.subscribe((event) => asked.push(event));
    heard.next('rating on ZZRL');
    heard.complete();
    fixture.detectChanges();
    expect(fixture.componentInstance.text).toBe('rating on ZZRL');
    expect(asked).toEqual([]);
    expect(box.placeholder).toBe('Ask about a company');
    expect(part(root, 'listening')).toBeNull();
    expect(button.getAttribute('aria-label')).toBe('Speak your question');

    // The box holds text: the bars step back. A second click stops the microphone.
    press();
    expect(part(root, 'listening')!.classList).toContain('pale');
    press();
    expect(part(root, 'listening')).toBeNull();

    // A problem shows in the note, as on every screen.
    press();
    heard.error('blocked');
    fixture.detectChanges();
    expect(part(root, 'listening')).toBeNull();
    expect(note.textContent?.trim()).toBe('The microphone is blocked for this site.');
    expect(note.getBoundingClientRect().width).toBeGreaterThan(40);
  });

  it('A second use of the control keeps the recording: "Writing…" until its words come', () => {
    const { fixture, root, words, click } = mic();
    speech.finish.and.callFake(() => {
      writing();
      return true;
    });
    click();
    click();
    expect(heard.observed).toBeTrue();
    expect(text(root, 'mic-status')).toBe('Writing…');
    expect(part(root, 'mic')!.classList).not.toContain('on');
    heard.next('rating on ZZRL');
    heard.complete();
    fixture.detectChanges();
    expect(words).toEqual(['rating on ZZRL']);
    expect(text(root, 'mic-status')).toBe('');
  });

  describe('The microphone is held', () => {
    let clock: jasmine.Spy;

    beforeEach(() => {
      clock = spyOn(performance, 'now').and.returnValue(1000);
      speech.finish.and.callFake(() => {
        writing();
        return true;
      });
    });

    const pointer = (at: EventTarget, type: string, button = 0) =>
      at.dispatchEvent(new PointerEvent(type, { button, bubbles: true }));
    const key = (type: string, name = ' ', more: KeyboardEventInit = {}, at?: Element | null) => {
      const event = new KeyboardEvent(type, { key: name, bubbles: true, cancelable: true, ...more });
      (at ?? document.body).dispatchEvent(event);
      return event;
    };

    it('It listens while the pointer is down, and stops when the user lets go', () => {
      const { fixture, root, words } = mic();
      const button = part(root, 'mic')!;
      pointer(button, 'pointerdown', 2);
      expect(fixture.componentInstance.listening).withContext('the other button').toBeFalse();

      pointer(button, 'pointerdown');
      expect([fixture.componentInstance.listening, held]).toEqual([true, true]);
      clock.and.returnValue(3000);
      // The user lets go beside the button.
      pointer(document.body, 'pointerup');
      fixture.detectChanges();
      expect(speech.finish).toHaveBeenCalledTimes(1);
      expect(text(root, 'mic-status')).toBe('Writing…');
      // The click that ends each press of a pointer starts nothing.
      button.dispatchEvent(new MouseEvent('click', { detail: 1, bubbles: true }));
      expect(fixture.componentInstance.listening).toBeFalse();
      heard.next('rating on ZZRL');
      heard.complete();
      expect(words).toEqual(['rating on ZZRL']);
    });

    it('A click is too short for a word: nothing is written, and a note says what to do', () => {
      const { fixture, root } = mic();
      pointer(part(root, 'mic')!, 'pointerdown');
      clock.and.returnValue(1299);
      pointer(window, 'pointerup');
      fixture.detectChanges();
      expect(speech.finish).not.toHaveBeenCalled();
      expect(heard.observed).toBeFalse();
      expect(text(root, 'mic-status')).toBe('Keep it pressed while you speak.');
    });

    it('Space holds it from anywhere, and another window ends the press', () => {
      const { fixture } = mic();
      const screen = fixture.componentInstance;
      expect(key('keydown').defaultPrevented).toBeTrue();
      expect(screen.listening).toBeTrue();
      const first = heard;
      // The key repeats: the page does not scroll, and nothing starts again.
      expect(key('keydown', ' ', { repeat: true }).defaultPrevented).toBeTrue();
      expect(heard).toBe(first);
      clock.and.returnValue(2000);
      expect(key('keyup').defaultPrevented).toBeTrue();
      expect(screen.listening).toBeFalse();

      key('keydown');
      clock.and.returnValue(3000);
      window.dispatchEvent(new Event('blur'));
      expect(screen.listening).toBeFalse();
      expect(speech.finish).toHaveBeenCalledTimes(2);
    });

    it('Space scrolls a part that the user reached with Tab, and does nothing while the keys are off', () => {
      const { fixture } = mic();
      document.documentElement.removeAttribute('data-no-ring'); // an earlier test can leave it
      const part = document.body.appendChild(document.createElement('div'));
      part.tabIndex = 0;
      part.style.cssText = 'height: 20px; overflow: auto';
      part.innerHTML = '<p style="height: 200px">text</p>';
      expect(key('keydown', ' ', {}, part).defaultPrevented).toBeFalse();
      // A click gave the part the focus: the key stays with the microphone.
      document.documentElement.setAttribute('data-no-ring', '');
      expect(key('keydown', ' ', {}, part).defaultPrevented).toBeTrue();
      clock.and.returnValue(2000);
      key('keyup');
      document.documentElement.removeAttribute('data-no-ring');
      part.remove();
      fixture.componentInstance.keys.on = false;
      expect(key('keydown').defaultPrevented).toBeFalse();
      localStorage.removeItem('aia.keys');
    });

    it('The next press does not drop the words of the last one', () => {
      const { fixture, root, words } = mic();
      key('keydown');
      clock.and.returnValue(2000);
      key('keyup');
      const first = heard;
      key('keydown');
      first.next('rating');
      first.complete();
      fixture.detectChanges();
      expect(words).toEqual(['rating']);
      expect(text(root, 'mic-status')).toBe('Listening…');
    });

    it('A key that types, or works another control, stays there', () => {
      const fixture = TestBed.createComponent(AskBoxComponent);
      fixture.detectChanges();
      const root: HTMLElement = fixture.nativeElement;
      const box = part(root, 'question') as HTMLTextAreaElement;
      const other = document.body.appendChild(document.createElement('div'));
      other.innerHTML = '<input /><button type="button">Other</button>';
      const listens = (at: Element | null, more?: KeyboardEventInit) => {
        const taken = key('keydown', ' ', more, at).defaultPrevented;
        expect(fixture.componentInstance.listening).toBe(taken);
        clock.and.returnValue(performance.now() + 1000);
        key('keyup', ' ', {}, at);
        heard?.complete();
        return taken;
      };
      expect(listens(other.querySelector('input'))).toBeFalse();
      expect(listens(other.querySelector('button'))).toBeFalse();
      expect(listens(null, { shiftKey: true })).toBeFalse();
      expect(listens(null, { ctrlKey: true })).toBeFalse();
      // No question starts with a space: the empty box gives the key away.
      expect(listens(box)).toBeTrue();
      box.value = 'Rating';
      expect(listens(box)).toBeFalse();
      expect(listens(part(root, 'mic'))).toBeTrue();
      // Enter is the key of a button that has the focus.
      expect(key('keydown', 'Enter', {}, part(root, 'mic')).defaultPrevented).toBeTrue();
      expect(fixture.componentInstance.listening).toBeTrue();
      key('keyup', 'Enter');
      expect(fixture.componentInstance.listening).toBeFalse();
      other.remove();
    });
  });

  it('The microphone is blocked: a fixed text', () => {
    const { fixture, root, click } = mic();
    click();
    heard.error('blocked');
    fixture.detectChanges();
    expect(text(root, 'mic-status')).toBe('The microphone is blocked for this site.');
    expect(part(root, 'mic')!.classList).not.toContain('on');
    // The note has a ground of its own: it reads on the dark band and on white.
    const note = getComputedStyle(part(root, 'mic-status')!);
    expect([note.backgroundColor, note.borderRadius]).toEqual(['rgb(255, 255, 255)', '0px']);
  });

  it('A browser with no speech recognition: no microphone button', () => {
    speech.canListen = false;
    const { root } = mic();
    expect(part(root, 'mic')).toBeNull();
    // Nothing of the part takes room in its row.
    expect(getComputedStyle(root).display).toBe('none');
  });

  it('Read aloud: the button reads the text, and stops the reading', () => {
    const { fixture, root, click } = readAloud('The target is $36.00.');
    expect(text(root, 'read-aloud')).toBe('Read aloud');
    click();
    expect(speech.read).toHaveBeenCalledOnceWith(
      'The target is $36.00.',
      fixture.componentInstance,
      jasmine.any(Function),
    );
    expect(text(root, 'read-aloud')).toBe('Stop reading');
    expect(part(root, 'read-aloud')!.classList).toContain('on');
    expect(part(root, 'read-aloud')!.hasAttribute('aria-pressed')).toBeFalse();
    click();
    expect(speech.stop).toHaveBeenCalledTimes(1);
    expect(text(root, 'read-aloud')).toBe('Read aloud');

    // The reading stops with the part: a voice does not read a screen that is gone.
    click();
    fixture.destroy();
    expect(speech.stop).toHaveBeenCalledTimes(2);
  });

  it('Read aloud: another part starts, and this button is no longer pressed', () => {
    const { fixture, root, click } = readAloud('First.');
    click();
    reader.next({});
    fixture.detectChanges();
    expect(text(root, 'read-aloud')).toBe('Read aloud');
    // The part does not stop a reading that is not its own.
    fixture.destroy();
    expect(speech.stop).not.toHaveBeenCalled();
  });

  it('A device with no voice of its own: the button says so', () => {
    speech.hasVoice = false;
    const { root, click } = readAloud('The target is $36.00.');
    click();
    expect(text(root, 'read-aloud-status')).toBe('This device has no voice to read with.');
    expect(text(root, 'read-aloud')).toBe('Read aloud');
  });

  it('No text and no speech in the browser: no button', () => {
    expect(part(readAloud('  ').root, 'read-aloud')).toBeNull();
    speech.canRead = false;
    expect(part(readAloud('The target is $36.00.').root, 'read-aloud')).toBeNull();
  });
});
