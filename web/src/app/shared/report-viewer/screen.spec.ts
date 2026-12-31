import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';

@Component({
  standalone: false,
  template: `
    <div class="field">
      <label for="sector">Sector</label>
      <select id="sector">
        <option>All sectors</option>
      </select>
    </div>
  `,
  styleUrl: './screen.css',
})
class HostComponent {}

describe('The styles of a screen', () => {
  it('The arrow of a list of choices: the page draws it, with room at its right', () => {
    TestBed.configureTestingModule({ declarations: [HostComponent] });
    const fixture = TestBed.createComponent(HostComponent);
    document.body.appendChild(fixture.nativeElement); // Styles count only on the page.
    fixture.detectChanges();
    const style = getComputedStyle(fixture.nativeElement.querySelector('select'));
    // Not the arrow of the browser, which stands at the very edge of the box.
    expect(style.appearance).toBe('none');
    expect(style.backgroundImage).toContain('data:image/svg+xml');
    expect(style.backgroundRepeat).toBe('no-repeat');
    expect(style.backgroundPosition).toBe('calc(100% - 13px) 50%, calc(100% - 38px) 50%'); // 13 pixels from the right, and the line of its cell
    // The text of a choice does not run under the arrow.
    expect(style.paddingRight).toBe('48px');
    expect(style.borderRadius).toBe('0px');
    fixture.nativeElement.remove();
  });
});
