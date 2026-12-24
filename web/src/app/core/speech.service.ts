import { inject, Injectable, NgZone } from '@angular/core';
import { BehaviorSubject, Observable } from 'rxjs';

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

/** Why the microphone gave no words. */
export type ListenProblem = 'blocked' | 'no_language' | 'no_service' | 'failed';

/** The parts of the speech recognition of the browser that this service uses. */
interface Recognition {
  lang: string;
  processLocally: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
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
 * Speech in the browser: the microphone writes a question, and a voice reads an answer.
 *
 * The microphone uses the language pack of the device when the browser has one. With none, the
 * browser recognises the speech with the service of its maker, unless `onDeviceOnly` is set.
 * The reader stays on the device: a network voice would send the text of an answer away, so a
 * device with no voice of its own reads nothing.
 */
@Injectable({ providedIn: 'root' })
export class SpeechService {
  private readonly zone = inject(NgZone);
  private readonly reader = new BehaviorSubject<object | null>(null);

  /** A spoken question must not leave the device. */
  onDeviceOnly = ON_DEVICE_ONLY;

  /** The part that reads now, or `null`. One part reads at a time. */
  readonly reading$: Observable<object | null> = this.reader.asObservable();

  constructor() {
    // A browser loads its voices after the first question for them.
    if (this.canRead) speechSynthesis.getVoices();
  }

  /** The browser can recognise speech: on the device, when `onDeviceOnly` is set. */
  get canListen(): boolean {
    const type = recognitionType();
    return !!type && (!this.onDeviceOnly || (!!type.available && !!type.install));
  }

  get canRead(): boolean {
    return 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window;
  }

  /**
   * Listens for one phrase and gives its words. Completes when the browser stops listening,
   * and fails with a `ListenProblem`. The end of the subscription ends the listening.
   */
  listen(): Observable<string> {
    return new Observable<string>((out) => {
      const type = recognitionType();
      let recognition: Recognition | undefined;
      let ended = false;
      const fail = (problem: ListenProblem) => this.zone.run(() => out.error(problem));
      this.onDevice(type).then(
        (onDevice) => {
          if (ended) return;
          if (!type || (!onDevice && this.onDeviceOnly)) return fail('no_language');
          recognition = new type();
          recognition.lang = LANGUAGE;
          // With no pack on the device, the browser uses the service of its maker.
          if (onDevice) recognition.processLocally = true;
          recognition.onresult = ({ resultIndex, results }) => {
            for (let at = resultIndex; at < results.length; at += 1) {
              // A phrase that the browser may still change is not given.
              if (!results[at].isFinal) continue;
              const words = joinSpelled(results[at][0].transcript.trim());
              if (words) this.zone.run(() => out.next(words));
            }
          };
          recognition.onerror = ({ error }) => {
            // Silence and a stop by the user are no problem: the listening only ends.
            if (error === 'not-allowed') fail('blocked');
            else if (error === 'network' || error === 'service-not-allowed') fail('no_service');
            else if (error === 'language-not-supported') fail('no_language');
            else if (error !== 'no-speech' && error !== 'aborted') fail('failed');
          };
          recognition.onend = () => this.zone.run(() => out.complete());
          recognition.start();
        },
        () => fail('failed'),
      );
      return () => {
        ended = true;
        recognition?.abort();
      };
    });
  }

  /** Reads the text with a voice of the device. `false`: the device has none. */
  read(text: string, by: object): boolean {
    this.stop();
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
    if (!this.canRead) return;
    speechSynthesis.cancel();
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
