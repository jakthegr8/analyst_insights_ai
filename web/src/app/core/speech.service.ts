import { inject, Injectable, NgZone } from '@angular/core';
import {
  BehaviorSubject,
  concatMap,
  from,
  Observable,
  Subscription,
  switchMap,
  timeout,
  timer,
} from 'rxjs';

import { ApiService } from './api.service';
import { SessionService } from './session.service';

// shortcut: one language, upgrade when a user asks questions in another one.
const LANGUAGE = 'en-US';
const ON_DEVICE = { langs: [LANGUAGE], processLocally: true };

/**
 * "z z b k" is a ticker that the speaker spelled. The company finder knows "ZZBK": three or more
 * single letters in a row become one word in capitals.
 */
export function joinSpelled(words: string): string {
  return words.replace(/\b(?:[A-Za-z] ){2,}[A-Za-z]\b/g, (letters) =>
    letters.replace(/ /g, '').toUpperCase(),
  );
}

/**
 * `false`: a browser with no language pack on the device recognises the speech with the service
 * of its maker, which then gets the sound of the question. `true`: such a browser shows no
 * microphone button. Set it to `true` where a spoken question must not leave the device.
 */
const ON_DEVICE_ONLY = false;

/** Why the microphone gave no words. `again`: the server did not answer, the browser is next. */
export type ListenProblem = 'again' | 'blocked' | 'no_language' | 'no_service' | 'failed';

/** The longest wait for the server: then the browser reads or listens. */
const SERVER_WAIT_MS = 15_000;
/** After a failure of the server, the browser does that part alone for this long. */
const SERVER_REST_MS = 60_000;
/**
 * A recording ends after this much silence behind speech, with no speech at all, or at last. One
 * that a held button records ends with the button, or at last.
 */
const QUIET_MS = 1500;
const NO_SPEECH_MS = 8000;
const LONGEST_MS = 30_000;
/**
 * The level of sound that is speech, and the share of the loudest speech that still is.
 * shortcut: in a loud room the recording ends only with the button, or after 30 seconds: take a
 * real detector of speech when users report it.
 */
const LOUD = 0.02;
const LOUD_SHARE = 0.15;

/**
 * The recording as a WAV file of 16,000 samples a second: the one form that every recogniser of
 * the server takes.
 */
async function asWav(recording: Blob): Promise<Blob> {
  const rate = 16_000;
  // The context gives the sound in its own rate.
  const context = new OfflineAudioContext(1, 1, rate);
  const samples = (await context.decodeAudioData(await recording.arrayBuffer())).getChannelData(0);
  const file = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const name = (at: number, letters: string) =>
    [...letters].forEach((letter, i) => file.setUint8(at + i, letter.charCodeAt(0)));
  name(0, 'RIFF');
  file.setUint32(4, 36 + samples.length * 2, true);
  name(8, 'WAVEfmt ');
  file.setUint32(16, 16, true);
  file.setUint16(20, 1, true); // PCM
  file.setUint16(22, 1, true); // one channel
  file.setUint32(24, rate, true);
  file.setUint32(28, rate * 2, true);
  file.setUint16(32, 2, true);
  file.setUint16(34, 16, true);
  name(36, 'data');
  file.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, i) =>
    file.setInt16(44 + i * 2, Math.max(-1, Math.min(1, sample)) * 0x7fff, true),
  );
  return new Blob([file], { type: 'audio/wav' });
}

/**
 * The first sentence alone, then whole sentences of 300 characters or more together: the voice
 * starts after one short call, and the next sound is there before the last one ends.
 */
export function inPieces(text: string): string[] {
  const pieces: string[] = [];
  let piece = '';
  for (const word of text.trim().split(/\s+/)) {
    piece = piece ? `${piece} ${word}` : word;
    if (/[.!?]$/.test(word) && piece.length >= (pieces.length ? 300 : 20)) {
      pieces.push(piece);
      piece = '';
    }
  }
  return piece ? [...pieces, piece] : pieces;
}

/** The parts of the speech recognition of the browser that this service uses. */
interface Recognition {
  lang: string;
  processLocally: boolean;
  continuous: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  /** Ends the listening, and gives the words of what was heard. */
  stop(): void;
  abort(): void;
}

interface RecognitionEvent {
  resultIndex: number;
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>;
}

interface RecognitionType {
  new (): Recognition;
  available?(options: typeof ON_DEVICE): Promise<string>;
  install?(options: typeof ON_DEVICE): Promise<boolean>;
}

function recognitionType(): RecognitionType | undefined {
  const browser = window as unknown as Record<string, RecognitionType | undefined>;
  return browser['SpeechRecognition'] ?? browser['webkitSpeechRecognition'];
}

/**
 * Speech: the microphone writes a question, and a voice reads an answer. The speech service of the
 * server does both when it has one. When it has none, or did not answer, the browser does.
 *
 * In the browser, the microphone uses the language pack of the device when the browser has one. With none, the
 * browser recognises the speech with the service of its maker, unless `onDeviceOnly` is set.
 * The reader stays on the device: a network voice would send the text of an answer away, so a
 * device with no voice of its own reads nothing.
 */
@Injectable({ providedIn: 'root' })
export class SpeechService {
  private readonly zone = inject(NgZone);
  private readonly reader = new BehaviorSubject<object | null>(null);

  private readonly api = inject(ApiService);
  private readonly session = inject(SessionService);
  /** When the server is asked again to read and to listen, by the clock of the page. */
  private readsAgainAt = 0;
  private listensAgainAt = 0;
  private player?: AudioContext;
  private sources: AudioBufferSourceNode[] = [];
  private fetching = Subscription.EMPTY;
  /** Ends the listening that runs, and has its words written down. */
  private finishRecording: (() => void) | null = null;

  /** A spoken question must not leave the device. */
  onDeviceOnly = ON_DEVICE_ONLY;

  /** The part that reads now, or `null`. One part reads at a time. */
  readonly reading$: Observable<object | null> = this.reader.asObservable();

  constructor() {
    // A browser loads its voices after the first question for them.
    if ('speechSynthesis' in window) speechSynthesis.getVoices();
  }

  private get serverSpeaks(): boolean {
    return (
      !!this.session.state?.speech &&
      performance.now() >= this.readsAgainAt &&
      'AudioContext' in window
    );
  }

  private get serverListens(): boolean {
    return (
      !!this.session.state?.speech &&
      !this.onDeviceOnly &&
      !!navigator.mediaDevices &&
      'MediaRecorder' in window &&
      // A browser with no recogniser of its own tries the server again.
      (performance.now() >= this.listensAgainAt || !recognitionType())
    );
  }

  /** The microphone can write: with the server, or with the browser (`onDeviceOnly`: only there). */
  get canListen(): boolean {
    if (this.serverListens) return true;
    const type = recognitionType();
    return !!type && (!this.onDeviceOnly || (!!type.available && !!type.install));
  }

  get canRead(): boolean {
    return (
      this.serverSpeaks || ('speechSynthesis' in window && 'SpeechSynthesisUtterance' in window)
    );
  }

  /**
   * Listens for one phrase and gives its words. Completes when the browser stops listening,
   * and fails with a `ListenProblem`. The end of the subscription ends the listening.
   * `writing` is called when the listening has ended and its words are being written.
   * `held`: the user holds a button. Silence does not end the listening: `finish` does.
   */
  listen(writing: () => void = () => undefined, held = false): Observable<string> {
    return this.serverListens ? this.record(writing, held) : this.recognise(writing, held);
  }

  /** Ends the listening and keeps its words. `false`: nothing was heard, so there is none to keep. */
  finish(): boolean {
    const finish = this.finishRecording;
    this.finishRecording = null;
    finish?.();
    return !!finish;
  }

  /** Records one phrase, and has the server write it down. */
  private record(writing: () => void, held: boolean): Observable<string> {
    return new Observable<string>((out) => {
      let left = false;
      let release = (): void => undefined;
      let request = Subscription.EMPTY;
      const fail = (problem: ListenProblem) => this.zone.run(() => out.error(problem));

      const start = (stream: MediaStream) => {
        const recorder = new MediaRecorder(stream, { audioBitsPerSecond: 32_000 });
        const parts: Blob[] = [];
        const input = sound.createMediaStreamSource(stream);
        const meter = sound.createAnalyser();
        input.connect(meter);
        const wave = new Float32Array(meter.fftSize);
        const began = performance.now();
        let loudest = 0;
        let lastLoud = 0;

        const finish = () => recorder.state !== 'inactive' && recorder.stop();
        const watch = setInterval(() => {
          meter.getFloatTimeDomainData(wave);
          const level = Math.sqrt(wave.reduce((sum, at) => sum + at * at, 0) / wave.length);
          const now = performance.now();
          loudest = Math.max(loudest, level);
          if (level > Math.max(LOUD, loudest * LOUD_SHARE)) lastLoud = now;
          if (now - began > LONGEST_MS) finish();
          else if (held) return;
          else if (!lastLoud && now - began > NO_SPEECH_MS) {
            // Nobody spoke: nothing is sent.
            this.zone.run(() => out.complete());
          } else if (lastLoud && now - lastLoud > QUIET_MS) finish();
        }, 100);
        release = () => {
          clearInterval(watch);
          input.disconnect();
          for (const track of stream.getTracks()) track.stop(); // the browser's red dot goes
          // The next recording can run while this one is written down.
          if (this.finishRecording === finish) this.finishRecording = null;
        };
        recorder.ondataavailable = ({ data }) => parts.push(data);
        recorder.onstop = () => {
          if (left) return;
          release();
          this.zone.run(() => {
            writing();
            const recording = new Blob(parts, { type: recorder.mimeType || 'audio/webm' });
            request = from(asWav(recording).catch(() => recording))
              .pipe(
                switchMap((sound) => this.api.transcribe(sound)),
                timeout(SERVER_WAIT_MS),
              )
              .subscribe({
                next: ({ text }) => {
                  // The recogniser ends a phrase as a sentence. A topic has no full stop.
                  const words = joinSpelled(text.trim().replace(/\.$/, ''));
                  if (words) out.next(words);
                  out.complete();
                },
                error: () => {
                  this.listensAgainAt = performance.now() + SERVER_REST_MS;
                  out.error('again');
                },
              });
          });
        };
        this.finishRecording = finish;
        recorder.start();
      };

      // In the click itself: a browser lets a page work with sound only then.
      const sound = this.audio();
      this.zone.runOutsideAngular(() =>
        navigator.mediaDevices.getUserMedia({ audio: true }).then(
          (stream) => {
            if (left) return stream.getTracks().forEach((track) => track.stop());
            try {
              start(stream);
            } catch {
              release();
              stream.getTracks().forEach((track) => track.stop());
              fail('failed');
            }
          },
          (error: DOMException) => fail(error.name === 'NotAllowedError' ? 'blocked' : 'failed'),
        ),
      );
      return () => {
        left = true;
        release();
        request.unsubscribe();
      };
    });
  }

  /** The one player of the page. It starts in a click, and stays allowed to play after it. */
  private audio(): AudioContext {
    this.player ??= new AudioContext();
    void this.player.resume();
    return this.player;
  }

  private recognise(writing: () => void, held: boolean): Observable<string> {
    return new Observable<string>((out) => {
      const type = recognitionType();
      let recognition: Recognition | undefined;
      let ended = false;
      const phrases: string[] = [];
      const finish = () => {
        recognition?.stop();
        writing();
      };
      const fail = (problem: ListenProblem) => this.zone.run(() => out.error(problem));
      this.onDevice(type).then(
        (onDevice) => {
          if (ended) return;
          if (!type || (!onDevice && this.onDeviceOnly)) return fail('no_language');
          recognition = new type();
          recognition.lang = LANGUAGE;
          // With no pack on the device, the browser uses the service of its maker.
          if (onDevice) recognition.processLocally = true;
          recognition.continuous = held;
          recognition.onresult = ({ resultIndex, results }) => {
            for (let at = resultIndex; at < results.length; at += 1) {
              // A phrase that the browser may still change is not given.
              if (!results[at].isFinal) continue;
              const words = joinSpelled(results[at][0].transcript.trim());
              // A held button gives all its phrases at once, when it ends.
              if (held && words) phrases.push(words);
              else if (words) this.zone.run(() => out.next(words));
            }
          };
          recognition.onerror = ({ error }) => {
            // Silence and a stop by the user are no problem: the listening only ends.
            if (error === 'not-allowed') fail('blocked');
            else if (error === 'network' || error === 'service-not-allowed') fail('no_service');
            else if (error === 'language-not-supported') fail('no_language');
            else if (error !== 'no-speech' && error !== 'aborted') fail('failed');
          };
          recognition.onend = () =>
            this.zone.run(() => {
              if (phrases.length) out.next(phrases.join(' '));
              out.complete();
            });
          recognition.start();
          if (held) this.finishRecording = finish;
        },
        () => fail('failed'),
      );
      return () => {
        ended = true;
        if (this.finishRecording === finish) this.finishRecording = null;
        recognition?.abort();
      };
    });
  }

  /** Reads the text. `noVoice` is called when neither the server nor the device can. */
  read(text: string, by: object, noVoice: () => void = () => undefined): void {
    this.stop();
    if (!this.serverSpeaks) {
      if (!this.readOnDevice(text, by)) noVoice();
      return;
    }
    const player = this.audio();
    this.reader.next(by);
    const pieces = inPieces(text);
    let read = 0;
    let ends = 0; // when the sound that was given to the player ends, by its clock
    this.fetching = from(pieces)
      .pipe(
        concatMap((piece) =>
          this.api.readAloud(piece).pipe(
            timeout(SERVER_WAIT_MS),
            switchMap((sound) => player.decodeAudioData(sound)),
          ),
        ),
      )
      .subscribe({
        next: (sound) => {
          const source = player.createBufferSource();
          source.buffer = sound;
          source.connect(player.destination);
          const starts = Math.max(player.currentTime, ends);
          ends = starts + sound.duration;
          source.start(starts);
          this.sources.push(source);
          read += 1;
          if (read < pieces.length) return;
          source.onended = () =>
            this.zone.run(() => this.sources.includes(source) && this.reader.next(null));
        },
        error: () => {
          this.readsAgainAt = performance.now() + SERVER_REST_MS;
          // The device reads what is left, after the sound that plays now.
          const rest = pieces.slice(read).join(' ');
          this.fetching = timer(Math.max(0, ends - player.currentTime) * 1000).subscribe(() => {
            if (this.readOnDevice(rest, by)) return;
            this.reader.next(null);
            noVoice();
          });
        },
      });
  }

  /** Reads with a voice of the device. `false`: the device has none. */
  private readOnDevice(text: string, by: object): boolean {
    if (!('speechSynthesis' in window)) return false;
    const voices = speechSynthesis.getVoices().filter((voice) => voice.localService);
    // The voice that the user set for the device, when it speaks English: the first English
    // voice of a list can be a novelty voice.
    // shortcut: a device whose own voice speaks another language reads with its first en-US
    // voice. Add a choice of voice when a user asks for one.
    const english = voices.filter(({ lang }) => lang.startsWith('en'));
    const voice =
      english.find((one) => one.default) ??
      english.find(({ lang }) => lang.replace('_', '-') === LANGUAGE) ??
      english[0] ??
      voices.find((one) => one.default) ??
      voices[0];
    if (!voice) return false;
    const speech = new SpeechSynthesisUtterance(text);
    speech.voice = voice;
    speech.lang = voice.lang;
    // The end of a text that another part has replaced changes nothing.
    speech.onend = speech.onerror = () =>
      this.zone.run(() => this.reader.value === by && this.reader.next(null));
    this.reader.next(by);
    speechSynthesis.speak(speech);
    return true;
  }

  stop(): void {
    this.fetching.unsubscribe();
    const playing = this.sources;
    this.sources = [];
    for (const source of playing) source.stop();
    if ('speechSynthesis' in window) speechSynthesis.cancel();
    this.reader.next(null);
  }

  /**
   * The language pack is on the device. A pack that the browser can get is fetched: for the
   * next time, or for this one when a question must not leave the device.
   */
  private async onDevice(type: RecognitionType | undefined): Promise<boolean> {
    if (!type?.available || !type.install) return false;
    try {
      const state = await type.available(ON_DEVICE);
      if (state === 'available') return true;
      if (state === 'unavailable') return false;
      const fetched = type.install(ON_DEVICE).catch(() => false);
      return this.onDeviceOnly ? await fetched : false;
    } catch {
      return false;
    }
  }
}
