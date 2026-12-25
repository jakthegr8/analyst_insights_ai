import {
  afterNextRender,
  booleanAttribute,
  Directive,
  ElementRef,
  inject,
  Injector,
  Input,
  NgModule,
  OnChanges,
  OnDestroy,
  OnInit,
} from '@angular/core';

/** The room between a part that the view goes to and the edge of the view. */
const ROOM = 16;
/** The end of a part counts as in view up to this distance under the lower edge. */
const NEAR = 60;

/**
 * Keeps what changes on the screen in view (docs/specs/09-web-ui.md, "The view goes to what
 * changed").
 *
 * `aiaInView`: the view goes to the part each time this value changes to one that is not empty.
 * It moves only as far as it must: a part that is in view already moves nothing.
 *
 * `follow`: when the part grows and its end was in view, the end stays in view. A user who
 * scrolled up reads on in peace, and the view follows again when they are back at the end.
 */
@Directive({ selector: '[aiaInView]', standalone: false })
export class InViewDirective implements OnInit, OnChanges, OnDestroy {
  @Input() aiaInView: string | number | null | undefined;
  @Input({ transform: booleanAttribute }) follow = false;

  private readonly part: HTMLElement = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
  private readonly injector = inject(Injector);
  private sizes?: ResizeObserver;
  private shown: string | number | null | undefined;
  /** The distance from the upper edge of the part to the end of its content. */
  private length = 0;

  ngOnInit(): void {
    if (!this.follow) return;
    this.sizes = new ResizeObserver(() => this.grow());
    this.sizes.observe(this.part);
    // A part with a least height (the newest turn of the chat view) grows inside it first.
    afterNextRender(
      () => {
        // Now, not at the first call of the observer: more than one sentence can come before it.
        this.length = this.measure();
        for (const child of this.part.children) this.sizes?.observe(child);
      },
      { injector: this.injector },
    );
  }

  ngOnChanges(): void {
    if (this.aiaInView === this.shown) return;
    this.shown = this.aiaInView;
    if (this.shown) afterNextRender(() => this.show(), { injector: this.injector });
  }

  ngOnDestroy(): void {
    this.sizes?.disconnect();
  }

  private show(): void {
    const { top, bottom, height } = this.part.getBoundingClientRect();
    const view = this.view();
    const fits = height + 2 * ROOM <= view.bottom - view.top;
    if (top < view.top || (!fits && top > view.bottom - 100)) view.move(top - view.top - ROOM);
    else if (fits && bottom > view.bottom) view.move(bottom - view.bottom + ROOM);
  }

  private measure(): number {
    const { top } = this.part.getBoundingClientRect();
    const ends = [...this.part.children].map((child) => child.getBoundingClientRect().bottom);
    return Math.max(top, ...ends) - top;
  }

  private grow(): void {
    const { top } = this.part.getBoundingClientRect();
    const before = top + this.length;
    this.length = this.measure();
    const end = top + this.length;
    const grew = end - before;
    if (grew <= 0 || before === top) return;
    const view = this.view();
    if (before < view.top || before > view.bottom + NEAR) return;
    // Much text at once: its first line stays in view, and the user reads from there.
    const way = Math.min(end - view.bottom + ROOM, before - view.top - ROOM);
    if (way > 0) view.move(way);
  }

  /** The box that scrolls the part: a box of the chat view, or the window. */
  private view(): { top: number; bottom: number; move: (way: number) => void } {
    for (let box = this.part.parentElement; box; box = box.parentElement) {
      if (box === document.body) break;
      if (/auto|scroll/.test(getComputedStyle(box).overflowY)) {
        const { top, bottom } = box.getBoundingClientRect();
        const scroller = box;
        return { top, bottom, move: (way) => (scroller.scrollTop += way) };
      }
    }
    return { top: 0, bottom: window.innerHeight, move: (way) => window.scrollBy(0, way) };
  }
}

@NgModule({ declarations: [InViewDirective], exports: [InViewDirective] })
export class InViewModule {}
