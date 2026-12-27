import { TestBed } from '@angular/core/testing';

import { NEVER, of, throwError } from 'rxjs';

import { ApiService } from './api.service';
import { SessionService } from './session.service';
import { inPieces, joinSpelled, SpeechService } from './speech.service';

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
  continuous = false;
  stopped = false;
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

  stop(): void {
    this.stopped = true;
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
  let session: { state: { speech: boolean } };
  let api: { transcribe: jasmine.Spy; readAloud: jasmine.Spy };
  let voices: SpeechSynthesisVoice[];

  /** What a subscriber of `listen` gets. */
  function listen(service: SpeechService, held = false) {
    const got = { words: [] as string[], problem: '', ended: false, writing: 0 };
    const hearing = service.listen(() => (got.writing += 1), held).subscribe({
      next: (words) => got.words.push(words),
      error: (problem: string) => (got.problem = problem),
      complete: () => (got.ended = true),
    });
    return { got, hearing };
  }

  /** Runs the promises of `available` and `install`. */
  const settle = () => new Promise((done) => setTimeout(done));

  beforeEach(() => {
    session = { state: { speech: false } };
    api = { transcribe: jasmine.createSpy(), readAloud: jasmine.createSpy() };
    TestBed.configureTestingModule({
      providers: [
        { provide: SessionService, useValue: session },
        { provide: ApiService, useValue: api },
      ],
    });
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

  it('A held button: the browser listens until the end, and gives all phrases at once', async () => {
    const service = TestBed.inject(SpeechService);
    const { got } = listen(service, true);
    expect(service.finish()).withContext('nothing listens yet').toBeFalse();
    await settle();
    const recognition = FakeRecognition.last!;
    expect(recognition.continuous).toBeTrue();
    recognition.hear(['rating on', true]);
    recognition.hear(['z z r l', true]);
    expect(got.words).toEqual([]);
    expect(service.finish()).toBeTrue();
    expect([recognition.stopped, recognition.aborted, got.writing]).toEqual([true, false, 1]);
    // The end is asked for once: a next press that does not listen yet has nothing to end.
    expect(service.finish()).toBeFalse();
    recognition.onend?.();
    expect([got.words, got.ended]).toEqual([['rating on ZZRL'], true]);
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
    service.read('The target is $36.00.', {});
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
    const noVoice = jasmine.createSpy();
    service.read('The target is $36.00.', {}, noVoice);
    expect(noVoice).toHaveBeenCalledTimes(1);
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

  // --- With the speech service of the server ---------------------------------

  /** A tone or silence in the place of the microphone. The recorder is that of the browser. */
  function microphone(loud: boolean): MediaStream {
    const context = new AudioContext();
    const tone = context.createOscillator();
    const volume = context.createGain();
    volume.gain.value = loud ? 0.5 : 0;
    const out = context.createMediaStreamDestination();
    tone.connect(volume).connect(out);
    tone.start();
    spyOn(navigator.mediaDevices, 'getUserMedia').and.resolveTo(out.stream);
    return out.stream;
  }
  const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
  /** A quarter of a second of silence, as a WAV file. */
  function wav(): ArrayBuffer {
    const [rate, samples] = [8000, 2000];
    const view = new DataView(new ArrayBuffer(44 + samples * 2));
    const word = (at: number, name: string) =>
      [...name].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)));
    word(0, 'RIFF');
    view.setUint32(4, 36 + samples * 2, true);
    word(8, 'WAVEfmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, rate, true);
    view.setUint32(28, rate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    word(36, 'data');
    view.setUint32(40, samples * 2, true);
    return view.buffer;
  }

  it('The server writes the question down: a recording goes to it, and no browser service hears it', async () => {
    session.state.speech = true;
    const stream = microphone(true);
    api.transcribe.and.returnValue(of({ text: 'Rating on z z r l.' }));
    const service = TestBed.inject(SpeechService);
    expect(service.finish()).toBeFalse();
    const { got } = listen(service);
    await wait(300);
    expect(service.finish()).toBeTrue();
    await wait(200);
    const sent = api.transcribe.calls.mostRecent().args[0] as Blob;
    // A WAV file with 16,000 samples a second, which every recogniser of the server takes.
    const file = new DataView(await sent.arrayBuffer());
    expect(sent.type).toBe('audio/wav');
    expect([0, 8, 36].map((at) => file.getUint32(at))).toEqual([
      0x52494646, 0x57415645, 0x64617461,
    ]);
    expect([file.getUint16(22, true), file.getUint32(24, true)]).toEqual([1, 16_000]);
    expect(file.getUint32(40, true)).toBe(sent.size - 44);
    expect(sent.size).toBeGreaterThan(44 + 0.1 * 32_000);
    const loudest = Math.max(
      ...Array.from({ length: (sent.size - 44) / 2 }, (_, i) => file.getInt16(44 + i * 2, true)),
    );
    expect(loudest).toBeGreaterThan(0.3 * 0x7fff);
    expect([got.words, got.ended]).toEqual([['Rating on ZZRL'], true]);
    expect(stream.getTracks()[0].readyState).toBe('ended');
    expect(FakeRecognition.last).toBeNull();
  });

  it('Silence ends a recording, and does not end one that a held button records', async () => {
    session.state.speech = true;
    const stream = microphone(false);
    // The end of one recording turns its own stream off.
    const getUserMedia = navigator.mediaDevices.getUserMedia as jasmine.Spy;
    getUserMedia.and.callFake(() => Promise.resolve(stream.clone()));
    const now = spyOn(performance, 'now').and.returnValue(1000);
    const service = TestBed.inject(SpeechService);
    const [click, press] = [listen(service), listen(service, true)];
    await wait(200);
    now.and.returnValue(10_000);
    await wait(200);
    expect([click.got.ended, press.got.ended, press.got.writing]).toEqual([true, false, 0]);
    // The longest recording ends in both cases.
    api.transcribe.and.returnValue(of({ text: '' }));
    now.and.returnValue(32_000);
    await wait(300);
    expect([press.got.ended, press.got.writing]).toEqual([true, 1]);
  });

  it('A user who leaves while it records: nothing is sent, and the microphone is off', async () => {
    session.state.speech = true;
    const stream = microphone(true);
    const { hearing } = listen(TestBed.inject(SpeechService));
    await wait(200);
    hearing.unsubscribe();
    await wait(200);
    expect(api.transcribe).not.toHaveBeenCalled();
    expect(stream.getTracks()[0].readyState).toBe('ended');
  });

  it('The server does not answer: the browser listens the next time', async () => {
    session.state.speech = true;
    microphone(true);
    api.transcribe.and.returnValue(throwError(() => new Error('503')));
    const service = TestBed.inject(SpeechService);
    const { got } = listen(service);
    await wait(200);
    service.finish();
    await wait(200);
    expect(got.problem).toBe('again');
    listen(service);
    await settle();
    expect(FakeRecognition.last!.started).toBeTrue();
    // The voice of the server is another part: it still reads.
    api.readAloud.and.returnValue(NEVER);
    service.read('The target is $36.00.', {});
    expect(api.readAloud).toHaveBeenCalledTimes(1);
    expect(said).toEqual([]);
    service.stop();
  });

  it('The server is asked again a minute after it did not answer', async () => {
    session.state.speech = true;
    const now = spyOn(performance, 'now').and.returnValue(1000);
    const service = TestBed.inject(SpeechService);
    api.readAloud.and.returnValue(throwError(() => new Error('503')));
    service.read('First.', {});
    await wait(20);
    now.and.returnValue(60_999);
    service.read('Second.', {});
    expect(api.readAloud).toHaveBeenCalledTimes(1);
    now.and.returnValue(61_000);
    api.readAloud.and.returnValue(NEVER);
    service.read('Third.', {});
    expect(api.readAloud).toHaveBeenCalledTimes(2);
    service.stop();
  });

  it('The microphone is blocked for a recording: the listening fails', async () => {
    session.state.speech = true;
    spyOn(navigator.mediaDevices, 'getUserMedia').and.rejectWith(
      new DOMException('no', 'NotAllowedError'),
    );
    const { got } = listen(TestBed.inject(SpeechService));
    await settle();
    expect(got.problem).toBe('blocked');
  });

  it('A question must not leave the device: the server hears nothing', () => {
    session.state.speech = true;
    const service = TestBed.inject(SpeechService);
    service.onDeviceOnly = true;
    listen(service);
    expect(service.finish()).toBeFalse();
    expect(api.transcribe).not.toHaveBeenCalled();
  });

  it('Read aloud with the voice of the server, and a stop before the sound comes', async () => {
    session.state.speech = true;
    const by = {};
    let reader: object | null = null;
    const service = TestBed.inject(SpeechService);
    service.reading$.subscribe((now) => (reader = now));
    api.readAloud.and.returnValue(of(wav()));
    service.read('The target is $36.00.', by);
    expect(api.readAloud).toHaveBeenCalledOnceWith('The target is $36.00.');
    expect(reader!).toBe(by);
    expect(said).toEqual([]);

    api.readAloud.and.returnValue(NEVER);
    service.read('Second.', by);
    service.stop();
    expect(reader).toBeNull();
  });

  it('A long answer: the first sentence is fetched alone, and the pieces play in order', async () => {
    const label = 'AI-generated summary, not a research report.';
    const sentence = 'The target is $36.00, up from $34.00 a year ago. ';
    const pieces = inPieces(label + ' ' + sentence.repeat(10));
    expect(pieces[0]).toBe(label);
    expect(pieces.join(' ')).toBe((label + ' ' + sentence.repeat(10)).trim());
    expect(pieces.slice(1).every((piece) => piece.length < 400 && piece.endsWith('.'))).toBeTrue();
    expect(inPieces('No mark at the end')).toEqual(['No mark at the end']);

    session.state.speech = true;
    api.readAloud.and.callFake(() => of(wav()));
    const start = spyOn(AudioBufferSourceNode.prototype, 'start').and.callThrough();
    let reader: object | null = null;
    const service = TestBed.inject(SpeechService);
    service.reading$.subscribe((now) => (reader = now));
    service.read(pieces.join(' '), {});
    await wait(150);
    expect(api.readAloud.calls.allArgs()).toEqual(pieces.map((piece) => [piece]));
    const times = start.calls.allArgs().map(([at]) => at!);
    expect(times.length).toBe(pieces.length);
    // No piece starts before the one ahead of it has ended: each is a quarter of a second.
    expect(times.slice(1).every((at, i) => at >= times[i] + 0.249)).toBeTrue();
    expect(reader).not.toBeNull();
    service.stop();
    expect(reader).toBeNull();
  });

  it('The server stops in the middle: the device reads what is left', async () => {
    session.state.speech = true;
    const [first, second] = ['The rating is unchanged today.', 'The target is $36.00.'];
    api.readAloud.and.returnValues(
      of(wav()),
      throwError(() => new Error('503')),
    );
    TestBed.inject(SpeechService).read(`${first} ${second}`, {});
    await wait(100);
    expect(said).toEqual([]);
    await wait(500);
    expect(said.map(({ text }) => text)).toEqual([second]);
  });

  it('The server has no voice now: the voice of the device reads', async () => {
    session.state.speech = true;
    const by = {};
    let reader: object | null = null;
    const service = TestBed.inject(SpeechService);
    service.reading$.subscribe((now) => (reader = now));
    api.readAloud.and.returnValue(throwError(() => new Error('503')));
    service.read('The target is $36.00.', by);
    await wait(20);
    expect(said.map(({ text }) => text)).toEqual(['The target is $36.00.']);
    expect(reader!).toBe(by);
    service.read('Second.', by);
    expect(api.readAloud).toHaveBeenCalledTimes(1);
  });
});
