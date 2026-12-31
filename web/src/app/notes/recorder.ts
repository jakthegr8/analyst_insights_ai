/** The recorder of the browser for one recording, with its time. */
export class Recorder {
  seconds = 0;
  on = false;

  private media?: MediaRecorder;
  private stream?: MediaStream;
  private clock?: ReturnType<typeof setInterval>;
  private pieces: Blob[] = [];
  private closed = false;

  /** `done` gets the sound when the recording ends, by the user or at the limit. */
  constructor(
    private readonly maxSeconds: number,
    private readonly done: (sound: File) => void,
  ) {}

  static get works(): boolean {
    return typeof MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia;
  }

  /** Rejects when the user or the browser gives no microphone. */
  async start(): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    // The user left the page while the browser asked for the microphone.
    if (this.closed) return this.release();
    const media = new MediaRecorder(this.stream);
    this.media = media;
    this.pieces = [];
    media.ondataavailable = ({ data }) => this.pieces.push(data);
    media.onstop = () => {
      this.release();
      if (this.closed) return;
      const type = media.mimeType || 'audio/webm';
      const ending = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm';
      this.done(new File(this.pieces, `recording.${ending}`, { type: type.split(';')[0] }));
    };
    // A piece each second: what was recorded until then is in the memory.
    media.start(1000);
    this.on = true;
    const start = performance.now();
    this.clock = setInterval(() => {
      this.seconds = (performance.now() - start) / 1000;
      if (this.seconds >= this.maxSeconds) this.stop();
    }, 250);
  }

  stop(): void {
    if (this.media?.state === 'recording') this.media.stop();
  }

  /** The page closes: nothing is kept, and the microphone goes off. */
  close(): void {
    this.closed = true;
    this.stop();
    this.release();
  }

  private release(): void {
    this.on = false;
    clearInterval(this.clock);
    this.stream?.getTracks().forEach((track) => track.stop());
  }
}

/** The length of a sound file, or `null` when the browser cannot say it. */
export function lengthOf(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const sound = new Audio();
    const end = (length: number | null) => {
      URL.revokeObjectURL(url);
      resolve(length);
    };
    sound.preload = 'metadata';
    // A file of a recorder has no length in its head: the browser says "Infinity".
    sound.onloadedmetadata = () => end(Number.isFinite(sound.duration) ? sound.duration : null);
    sound.onerror = () => end(null);
    sound.src = url;
  });
}
