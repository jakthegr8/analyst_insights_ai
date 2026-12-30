import { Component, HostListener, inject, OnDestroy } from '@angular/core';

import { SingleKeysService } from './single-keys.service';

/** How long a first digit waits for a second one, on a screen with ten texts or more. */
const SECOND_DIGIT_MS = 1000;

/**
 * The key R presses the button "Read aloud" of the screen. With more than one text to read, R puts
 * a number on each button, from the top of the page down, and asks for one. It presses the buttons
 * that show, so a key does what a click does. A key that types stays with its field.
 */
@Component({
  selector: 'aia-read-keys',
  standalone: false,
  template: `<p role="status" data-testid="read-which">{{
    asking ? 'Read which one? Press 1 to ' + buttons.length + '.' : ''
  }}</p>`,
  styles: `
    /* In the middle of the upper edge: the lower edge has the question box of the chat view. */
    p {
      position: fixed;
      top: 12px;
      left: 50%;
      /* Over the screen and its side navs, under a menu of the library. */
      z-index: 900;
      margin: 0;
      padding: 8px 16px;
      transform: translateX(-50%);
      border: 1px solid var(--aia-line-strong);
      background: var(--aia-paper);
      box-shadow: var(--aia-float-shadow);
      color: var(--aia-ink);
      font-weight: 500;
      white-space: nowrap;
    }

    p:empty {
      display: none;
    }
  `,
})
export class ReadKeysComponent implements OnDestroy {
  /** The buttons that have a number now. */
  buttons: HTMLButtonElement[] = [];
  private readonly keys = inject(SingleKeysService);
  private typed = '';
  private wait?: ReturnType<typeof setTimeout>;

  /** R asked for a number. The buttons of a screen that the user left are gone. */
  get asking(): boolean {
    return this.buttons.some((button) => button.isConnected);
  }

  ngOnDestroy(): void {
    this.close();
  }

  /**
   * A click in a scrolling part of the screen gives that whole part the focus, and the next key
   * would put a ring around it. The ring of a part is for a user who moves with Tab (styles.css).
   */
  @HostListener('document:pointerdown', ['false'])
  @HostListener('document:keydown.tab', ['true'])
  @HostListener('document:keydown.shift.tab', ['true'])
  ring(shows: boolean): void {
    document.documentElement.toggleAttribute('data-no-ring', !shows);
  }

  @HostListener('document:keydown', ['$event'])
  key(event: KeyboardEvent): void {
    if (event.defaultPrevented || event.isComposing || event.repeat) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    // The full window of a report covers the buttons.
    if (document.querySelector('dialog:modal')) return;
    const field = (event.target as HTMLElement).closest(
      'input, textarea, select, [contenteditable]',
    );
    if (field || event.key === 'Escape') this.close();
    else if (event.key.toLowerCase() === 'r' && this.keys.on) this.read();
    else if (this.asking && /^\d$/.test(event.key)) this.choose(event.key);
  }

  private read(): void {
    this.close();
    // The button shows what is read.
    this.ring(false);
    const all = document.querySelectorAll<HTMLButtonElement>('aia-read-aloud button');
    // A hidden part of a screen has no box.
    const buttons = [...all].filter((button) => button.getClientRects().length);
    if (buttons.length < 2) return buttons[0]?.click();
    this.buttons = buttons;
    // The style of the button shows the number (voice.components.css).
    buttons.forEach((button, i) => (button.dataset['key'] = `${i + 1}`));
  }

  private choose(digit: string): void {
    clearTimeout(this.wait);
    this.typed += digit;
    const no = Number(this.typed);
    const button = this.buttons[no - 1];
    if (!button) {
      this.typed = '';
      return;
    }
    const press = () => {
      this.close();
      button.click();
    };
    // 1 of 12 texts: the user can still mean 10, 11 or 12.
    if (no * 10 > this.buttons.length) press();
    else this.wait = setTimeout(press, SECOND_DIGIT_MS);
  }

  private close(): void {
    clearTimeout(this.wait);
    this.typed = '';
    for (const button of this.buttons) delete button.dataset['key'];
    this.buttons = [];
  }
}
