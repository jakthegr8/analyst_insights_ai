import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';

import { SessionService } from '../core/session.service';
import { session } from '../shared/answer/samples';
import { SignInComponent } from './sign-in.component';

describe('SignInComponent', () => {
  let http: HttpTestingController;
  let fixture: ComponentFixture<SignInComponent>;
  let page: HTMLElement;
  let went: jasmine.Spy;

  const part = <T extends HTMLElement>(id: string) =>
    page.querySelector<T>(`[data-testid="${id}"]`) as T;
  const settle = async () => {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  };
  const type = (id: string, value: string) => {
    part<HTMLInputElement>(id).value = value;
    part(id).dispatchEvent(new Event('input'));
  };

  beforeEach(async () => {
    TestBed.configureTestingModule({
      declarations: [SignInComponent],
      imports: [FormsModule],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        {
          provide: ActivatedRoute,
          useValue: { snapshot: { queryParamMap: convertToParamMap({ next: '/reports/R1' }) } },
        },
      ],
    });
    http = TestBed.inject(HttpTestingController);
    went = spyOn(TestBed.inject(Router), 'navigateByUrl').and.resolveTo(true);
    fixture = TestBed.createComponent(SignInComponent);
    page = fixture.nativeElement;
    await settle();
    http.expectOne('/api/session').flush(null, { status: 401, statusText: 'Unauthorized' });
    await settle();
  });

  async function signIn(): Promise<ReturnType<HttpTestingController['expectOne']>> {
    type('user-name', 'P01');
    type('password', 'sample');
    part('sign-in').click();
    await settle();
    return http.expectOne({ method: 'POST', url: '/api/session' });
  }

  it('shows the form and the six capability cards', () => {
    expect(page.querySelectorAll('[data-testid="capability"]').length).toBe(6);
    expect(part('session-ended')).toBeNull();
  });

  it('puts the focus on the user name when the screen opens', () => {
    document.body.appendChild(page);
    fixture.componentInstance.ngAfterViewInit();
    expect(document.activeElement).toBe(part('user-name'));
  });

  it('An empty sign-in: says what is missing at the field, and sends nothing', async () => {
    document.body.appendChild(page);
    const errors = () => ['user-name', 'password'].map((id) => part(`${id}-error`).textContent);
    const press = async () => {
      part('sign-in').click();
      await settle();
    };
    expect(errors()).toEqual(['', '']);

    await press();
    expect(errors()).toEqual(['Enter your user name.', 'Enter your password.']);
    expect(part('user-name').getAttribute('aria-invalid')).toBe('true');
    expect(part('user-name').getAttribute('aria-describedby')).toBe(part('user-name-error').id);
    expect(document.activeElement).toBe(part('user-name'));

    type('user-name', 'P01');
    await settle();
    expect(errors()).toEqual(['', 'Enter your password.']);
    await press();
    expect(document.activeElement).toBe(part('password'));

    type('password', 'sample');
    await settle();
    expect(errors()).toEqual(['', '']);
    expect(part('password').getAttribute('aria-invalid')).toBe('false');
    http.expectNone({ method: 'POST', url: '/api/session' });
  });

  it('A deep link without a session: opens the wanted screen after sign-in', async () => {
    const call = await signIn();
    expect(call.request.body).toEqual({ sign_in_name: 'P01', password: 'sample' });
    call.flush(session);
    expect(went).toHaveBeenCalledOnceWith('/reports/R1');
  });

  it('The session ends during use: the screen says so', async () => {
    TestBed.inject(SessionService).ended = true;
    await settle();
    expect(part('session-ended').textContent?.trim()).toBe('Your session ended. Sign in again.');
  });

  it('A failed sign-in: one text, and an empty password field', async () => {
    (await signIn()).flush(null, { status: 401, statusText: 'Unauthorized' });
    await settle();
    expect(part('message').textContent).toBe('The user name or the password is not correct.');
    expect(part('password-error').textContent).toBe('');
    expect(part<HTMLInputElement>('password').value).toBe('');
    expect(part<HTMLInputElement>('user-name').value).toBe('P01');
  });

  it('A button waits: the sign-in button is busy until the reply, and sends no second call', async () => {
    const button = part<HTMLButtonElement>('sign-in');
    expect(button.getAttribute('aria-busy')).toBe('false');
    const call = await signIn();
    expect(button.getAttribute('aria-busy')).toBe('true');
    expect(button.textContent?.trim()).toBe('Signing in…');
    button.click();
    await settle();
    http.expectNone({ method: 'POST', url: '/api/session' });

    call.flush(null, { status: 401, statusText: 'Unauthorized' });
    await settle();
    expect(button.getAttribute('aria-busy')).toBe('false');
    expect(button.textContent?.trim()).toBe('Sign in');
  });

  it('keeps the sign-in button busy until the next screen is open', async () => {
    let opened!: (done: boolean) => void;
    went.and.returnValue(new Promise<boolean>((resolve) => (opened = resolve)));
    (await signIn()).flush(session);
    await settle();
    expect(part('sign-in').getAttribute('aria-busy')).toBe('true');
    opened(true);
    await settle();
    expect(part('sign-in').getAttribute('aria-busy')).toBe('false');
  });

  it('says how long to wait after too many tries', async () => {
    (await signIn()).flush(null, {
      status: 429,
      statusText: 'Too Many Requests',
      headers: { 'Retry-After': '30' },
    });
    await settle();
    expect(part('message').textContent).toBe('Too many tries. Try again in 30 seconds.');
  });

  it('A temporary password: the change form, with the button off until it is right', async () => {
    (await signIn()).flush({ ...session, must_change_password: true });
    await settle();
    expect(went).not.toHaveBeenCalled();
    const button = part<HTMLButtonElement>('change-password');
    const enter = async (next: string, again: string) => {
      type('current-password', 'sample');
      type('new-password', next);
      type('repeated-password', again);
      await settle();
      return !button.disabled;
    };
    expect(await enter('', '')).toBeFalse();
    expect(await enter('eleven char', 'eleven char')).toBeFalse();
    expect(await enter('twelve chars', 'twelve charz')).toBeFalse();
    expect(await enter('twelve chars', 'twelve chars')).toBeTrue();

    button.click();
    const call = http.expectOne('/api/session/password');
    expect(call.request.body).toEqual({
      current_password: 'sample',
      new_password: 'twelve chars',
    });
    call.flush(null, { status: 422, statusText: 'Unprocessable Content' });
    await settle();
    expect(part('message').textContent).toContain('The password was not changed.');

    button.click();
    http
      .expectOne('/api/session/password')
      .flush(null, { status: 204, statusText: 'No Content' });
    expect(went).toHaveBeenCalledOnceWith('/reports/R1');
  });

  it('A temporary password: a field that was left says why the button is off', async () => {
    (await signIn()).flush({ ...session, must_change_password: true });
    await settle();
    const leave = async (id: string, value: string) => {
      type(id, value);
      await settle();
      const before = part(`${id}-error`).textContent;
      part(id).dispatchEvent(new Event('blur'));
      await settle();
      expect(part(id).getAttribute('aria-describedby')).toContain(part(`${id}-error`).id);
      return [before, part(`${id}-error`).textContent];
    };
    expect(await leave('new-password', 'eleven char')).toEqual([
      '',
      'The new password needs at least 12 characters.',
    ]);
    expect(await leave('repeated-password', 'eleven chat')).toEqual([
      '',
      'The two entries are not the same.',
    ]);
    type('new-password', 'twelve chars');
    type('repeated-password', 'twelve chars');
    await settle();
    expect(part('new-password-error').textContent).toBe('');
    expect(part('repeated-password-error').textContent).toBe('');
  });
});
