import { Injectable } from '@angular/core';

import { keep, kept } from '../kept';

/**
 * Which parts of the chat view are open. The browser keeps each choice
 * (docs/specs/09-web-ui.md, "The chat view has a side bar and a panel that close").
 */
@Injectable({ providedIn: 'root' })
export class ChatFrameService {
  private side = kept('chat.side') !== 'closed';
  private panel = kept('chat.panel') !== 'closed';
  private blink = kept('chat.motion') !== 'off';

  /**
   * Set by the chat screen: its panel stands beside the thread now. In a window of middle width
   * the panel needs the room of the side bar.
   */
  panelBeside: (() => boolean) | null = null;
  /** Where the control "Skip" of the frame leads, when the screen names a place: the question box. */
  skipTo: (() => void) | null = null;

  /** The side bar is open. When it is closed, it is a rail of icons. */
  get sideOpen(): boolean {
    return this.side;
  }
  set sideOpen(open: boolean) {
    this.side = open;
    keep('chat.side', open ? 'open' : 'closed');
  }

  /** The panel with the sources and the checks is open. */
  get panelOpen(): boolean {
    return this.panel;
  }
  set panelOpen(open: boolean) {
    this.panel = open;
    keep('chat.panel', open ? 'open' : 'closed');
  }

  /** The large mark of the empty screen blinks. */
  get motion(): boolean {
    return this.blink;
  }
  set motion(on: boolean) {
    this.blink = on;
    keep('chat.motion', on ? 'on' : 'off');
  }
}
