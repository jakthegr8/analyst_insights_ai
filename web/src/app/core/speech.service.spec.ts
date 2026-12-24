import { TestBed } from '@angular/core/testing';

import { joinSpelled, SpeechService } from './speech.service';

interface Result {
  isFinal: boolean;
  0: { transcript: string };
  length: 1;
}

/** The speech recognition of a browser, driven by a test. */
class FakeRecognition {
  static state = 'available';
  static asked: unknown[] = [];
  static installs = 0;
  static last: FakeRecognition | null = null;

  static available(options: unknown): Promise<string> {
    FakeRecognition.asked.push(options);
    return Promise.resolve(FakeRecognition.state);
  }

  static install(): Promise<boolean> {
    FakeRecognition.installs += 1;
    return Promise.resolve(true);
  }

  lang = '';
  processLocally = false;
  started = false;
  aborted = false;
  onresult: ((event: { resultIndex: number; results: Result[] }) => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;

  constructor() {
    FakeRecognition.last = this;
  }

  start(): void {
    this.started = true;
  }

  abort(): void {
    this.aborted = true;
  }

  hear(...phrases: [string, boolean][]): void {
    const results = phrases.map(([transcript, isFinal]) => ({
      isFinal,
      0: { transcript },
      length: 1 as const,
    }));
    this.onresult?.({ resultIndex: 0, results });
  }
}

class FakeUtterance {
  voice: unknown = null;
  lang = '';
  onend: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly text: string) {}
}

const voice = (name: string, localService: boolean, lang = 'en-US', chosen = false) =>
  ({ name, localService, lang, default: chosen }) as SpeechSynthesisVoice;

describe('SpeechService', () => {
  const browser = window as unknown as Record<string, unknown>;
  const real = {
    recognition: browser['SpeechRecognition'],
    prefixed: browser['webkitSpeechRecognition'],
    utterance: browser['SpeechSynthesisUtterance'],
  };
  let said: FakeUtterance[];
  let voices: SpeechSynthesisVoice[];

  /** What a subscriber of `listen` gets. */
  function listen(service: SpeechService) {
    const got = { words: [] as string[], problem: '', ended: false };
    const hearing = service.listen().subscribe({
      next: (words) => got.words.push(words),
      error: (problem: string) => (got.problem = problem),
      complete: () => (got.ended = true),
    });
    return { got, hearing };
  }

  /** Runs the promises of `available` and `install`. */
  const settle = () => new Promise((done) => setTimeout(done));

  beforeEach(() => {
    Object.assign(FakeRecognition, {
      state: 'available',
      asked: [],
      installs: 0,
      last: null,
    });
    browser['SpeechRecognition'] = FakeRecognition;
    browser['SpeechSynthesisUtterance'] = FakeUtterance;
    said = [];
    voices = [voice('Network voice', false), voice('Other', true, 'fr-FR'), voice('Local', true)];
    spyOn(speechSynthesis, 'getVoices').and.callFake(() => voices);
    spyOn(speechSynthesis, 'speak').and.callFake((speech) => {
      said.push(speech as unknown as FakeUtterance);
    });
    spyOn(speechSynthesis, 'cancel');
  });

  afterEach(() => {
    browser['SpeechRecognition'] = real.recognition;
    browser['webkitSpeechRecognition'] = real.prefixed;
    browser['SpeechSynthesisUtterance'] = real.utterance;
  });

  it('The microphone: the words are recognised on the device', async () => {
    const { got } = listen(TestBed.inject(SpeechService));
    await settle();
    const recognition = FakeRecognition.last!;
    expect(FakeRecognition.asked).toEqual([{ langs: ['en-US'], processLocally: true }]);
    expect(FakeRecognition.installs).toBe(0);
    expect([recognition.lang, recognition.processLocally, recognition.started]).toEqual([
      'en-US',
      true,
      true,
    ]);

    // A phrase that the browser may still change is not given.
    recognition.hear(['rating on', false]);
    recognition.hear([' rating on ZZRL ', true]);
    expect(got.words).toEqual(['rating on ZZRL']);
    recognition.onend?.();
    expect([got.ended, got.problem]).toEqual([true, '']);
  });

  it('A ticker that the speaker spells: its letters become one word in capitals', async () => {
    expect(joinSpelled('price target on z z b k today')).toBe('price target on ZZBK today');
    expect(joinSpelled('Z Z R L and z z p l')).toBe('ZZRL and ZZPL');
    // Two letters, and words, stay as the recogniser wrote them.
    expect(joinSpelled('plan a b for a rail name')).toBe('plan a b for a rail name');
    const { got } = listen(TestBed.inject(SpeechService));
    await settle();
    FakeRecognition.last!.hear(['rating on z z r l', true]);
    expect(got.words).toEqual(['rating on ZZRL']);
  });

  it('A browser with no language pack on the device: its own service recognises the speech', async () => {
    FakeRecognition.state = 'unavailable';
    const { got } = listen(TestBed.inject(SpeechService));
    await settle();
    const recognition = FakeRecognition.last!;
    expect([recognition.started, recognition.processLocally]).toEqual([true, false]);
    recognition.hear(['rating on ZZRL', true]);
    expect([got.words, got.problem]).toEqual([['rating on ZZRL'], '']);

    // A pack that the browser can get is fetched for the next time, and nobody waits for it.
    FakeRecognition.state = 'downloadable';
    listen(TestBed.inject(SpeechService));
    await settle();
    expect(FakeRecognition.installs).toBe(1);
    expect(FakeRecognition.last!.processLocally).toBeFalse();
  });

  it('A question must not leave the device: the pack is fetched first, or nothing listens', async () => {
    const service = TestBed.inject(SpeechService);
    service.onDeviceOnly = true;
    FakeRecognition.state = 'downloadable';
    listen(service);
    await settle();
    expect(FakeRecognition.installs).toBe(1);
    expect(FakeRecognition.last!.processLocally).toBeTrue();

    FakeRecognition.last = null;
    FakeRecognition.state = 'unavailable';
    const { got } = listen(service);
    await settle();
    expect(got.problem).toBe('no_language');
    expect(FakeRecognition.last).toBeNull();
  });

  it('The microphone is blocked: the listening fails, and silence only ends it', async () => {
    const service = TestBed.inject(SpeechService);
    const blocked = listen(service);
    await settle();
    FakeRecognition.last!.onerror?.({ error: 'not-allowed' });
    expect(blocked.got.problem).toBe('blocked');

    // A browser whose maker runs no speech service for it.
    const alone = listen(service);
    await settle();
    FakeRecognition.last!.onerror?.({ error: 'network' });
    expect(alone.got.problem).toBe('no_service');

    const silent = listen(service);
    await settle();
    FakeRecognition.last!.onerror?.({ error: 'no-speech' });
    FakeRecognition.last!.onend?.();
    expect([silent.got.problem, silent.got.ended]).toEqual(['', true]);
  });

  it('The user stops the microphone: the browser stops listening', async () => {
    const { hearing } = listen(TestBed.inject(SpeechService));
    await settle();
    hearing.unsubscribe();
    expect(FakeRecognition.last!.aborted).toBeTrue();
  });

  it('A browser with no speech recognition: it cannot listen', () => {
    const service = TestBed.inject(SpeechService);
    browser['SpeechRecognition'] = browser['webkitSpeechRecognition'] = undefined;
    expect(service.canListen).toBeFalse();
    browser['webkitSpeechRecognition'] = FakeRecognition;
    expect(service.canListen).toBeTrue();
    // A browser that recognises speech on a server only, where a question must stay.
    browser['webkitSpeechRecognition'] = class {};
    expect(service.canListen).toBeTrue();
    service.onDeviceOnly = true;
    expect(service.canListen).toBeFalse();
  });

  it('Read aloud: a voice of the device, in the language of the answers', () => {
    const service = TestBed.inject(SpeechService);
    expect(service.read('The target is $36.00.', {})).toBeTrue();
    expect(said.map(({ text, voice: by }) => [text, (by as SpeechSynthesisVoice).name])).toEqual([
      ['The target is $36.00.', 'Local'],
    ]);
  });

  it('Read aloud: the English voice that the user set for the device comes first', () => {
    const name = () => (said.at(-1)!.voice as SpeechSynthesisVoice).name;
    const service = TestBed.inject(SpeechService);
    voices = [voice('Novelty', true), voice('Chosen', true, 'en-IN', true)];
    service.read('The target is $36.00.', {});
    expect(name()).toBe('Chosen');
    // A device with no voice of the language reads with another English one.
    voices = [voice('Other', true, 'fr-FR', true), voice('British', true, 'en-GB')];
    service.read('The target is $36.00.', {});
    expect(name()).toBe('British');
  });

  it('A device with no voice of its own: nothing is read', () => {
    voices = [voice('Network voice', false)];
    let reader: object | null = {};
    const service = TestBed.inject(SpeechService);
    service.reading$.subscribe((by) => (reader = by));
    expect(service.read('The target is $36.00.', {})).toBeFalse();
    expect(said).toEqual([]);
    expect(reader).toBeNull();
  });

  it('Read aloud: one part reads at a time', () => {
    const [first, second] = [{}, {}];
    let reader: object | null = null;
    const service = TestBed.inject(SpeechService);
    service.reading$.subscribe((by) => (reader = by));
    service.read('First.', first);
    expect(reader!).toBe(first);
    service.read('Second.', second);
    expect(speechSynthesis.cancel).toHaveBeenCalledTimes(2);
    // The browser ends the first text after the second one started.
    said[0].onend?.();
    expect(reader!).toBe(second);
    said[1].onend?.();
    expect(reader).toBeNull();
  });
});
