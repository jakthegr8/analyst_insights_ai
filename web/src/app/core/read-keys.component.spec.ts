import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ReadKeysComponent } from './read-keys.component';
import { SingleKeysService } from './single-keys.service';

describe('The key R', () => {
  let fixture: ComponentFixture<ReadKeysComponent>;
  let screen: HTMLElement;
  let read: string[];

  /** A screen with a question box and this many texts to read aloud. */
  function show(texts: number): void {
    screen.innerHTML = '<textarea></textarea>';
    for (let no = 1; no <= texts; no += 1) add(`${no}`);
  }

  function add(name: string): HTMLElement {
    const part = document.createElement('aia-read-aloud');
    part.innerHTML = '<button type="button">Read aloud</button>';
    part.firstElementChild!.addEventListener('click', () => read.push(name));
    return screen.appendChild(part);
  }

  const press = (key: string, more: KeyboardEventInit = {}, at: Element = document.body) => {
    at.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more }));
    fixture.detectChanges();
  };
  const asks = () => (fixture.nativeElement as HTMLElement).textContent!.trim();
  const numbers = () => [...screen.querySelectorAll('button')].map((b) => b.dataset['key']);

  beforeEach(() => {
    TestBed.configureTestingModule({ declarations: [ReadKeysComponent] });
    fixture = TestBed.createComponent(ReadKeysComponent);
    fixture.detectChanges();
    screen = document.body.appendChild(document.createElement('div'));
    read = [];
  });

  afterEach(() => screen.remove());

  it('One text: R reads it at once. No text: nothing happens', () => {
    show(0);
    press('r');
    expect([read, asks()]).toEqual([[], '']);
    show(1);
    press('r');
    press('R', { shiftKey: true });
    expect([read, asks()]).toEqual([['1', '1'], '']);
  });

  it('The user turned the keys off: R reads nothing', () => {
    const keys = TestBed.inject(SingleKeysService);
    keys.on = false;
    show(1);
    press('r');
    expect(read).toEqual([]);
    localStorage.removeItem('aia.keys');
  });

  it('More texts: R asks for a number, and the number reads its text', () => {
    show(3);
    press('2');
    press('r');
    expect(asks()).toBe('Read which one? Press 1 to 3.');
    expect(numbers()).toEqual(['1', '2', '3']);
    // The user scrolls to see the numbers, and a number with no text asks again.
    press('PageDown');
    press('4');
    press('0');
    expect(read).toEqual([]);
    press('2');
    expect(read).toEqual(['2']);
    expect([asks(), ...numbers()]).toEqual(['', undefined, undefined, undefined]);
    press('1');
    expect(read).toEqual(['2']);
  });

  it('Escape, a key in a field and a new screen take the question back', () => {
    show(2);
    for (const leave of [
      () => press('Escape'),
      () => press('1', {}, screen.querySelector('textarea')!),
      () => screen.replaceChildren(),
    ]) {
      press('r');
      expect(asks()).not.toBe('');
      leave();
      fixture.detectChanges();
      press('1');
      expect(asks()).toBe('');
    }
    expect(read).toEqual([]);
  });

  it('Ten texts or more: the first digit waits for a second one', () => {
    jasmine.clock().install();
    try {
      show(12);
      press('r');
      press('1');
      press('2');
      expect(read).toEqual(['12']);
      press('r');
      press('1');
      expect(read).toEqual(['12']);
      jasmine.clock().tick(1000);
      expect(read).toEqual(['12', '1']);
      press('r');
      press('2');
      expect(read).toEqual(['12', '1', '2']);
    } finally {
      jasmine.clock().uninstall();
    }
  });

  it('A key that types, a key of the browser and a held key read nothing', () => {
    show(1);
    press('r', {}, screen.querySelector('textarea')!);
    press('r', { metaKey: true });
    press('r', { ctrlKey: true });
    press('r', { repeat: true });
    expect(read).toEqual([]);
  });

  it('A hidden text has no number, and the full window of a report covers them all', () => {
    show(2);
    add('hidden').hidden = true;
    press('r');
    expect(asks()).toBe('Read which one? Press 1 to 2.');
    press('Escape');
    const dialog = screen.appendChild(document.createElement('dialog'));
    dialog.showModal();
    press('r');
    expect(asks()).toBe('');
    dialog.close();
  });
});
