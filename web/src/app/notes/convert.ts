/**
 * Makes of a file what the server takes: a picture becomes a PDF of one page, a video becomes its
 * sound, and a transcript becomes the text of a typed note. Nothing else leaves the browser.
 */

export const PICTURE = /\.(png|jpe?g|webp|heic|heif)$/i;
export const VIDEO = /\.(mp4|mov|m4v|webm|mkv)$/i;
/** The browser takes the whole video in its memory. */
export const VIDEO_MB = 500;

/** The longest side of a picture in the PDF: enough to read the small print of a page. */
const LONGEST = 2500;
/** The longest side of the page in points: that of A4. */
const PAGE = 842;
const RATE = 16_000;

const named = (file: File, ending: string) => file.name.replace(/\.[^.]+$/, '') + ending;

/** Rejects when the browser cannot read the picture. */
export async function pictureAsPdf(file: File): Promise<File> {
  const picture = await createImageBitmap(file);
  const scale = Math.min(1, LONGEST / Math.max(picture.width, picture.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));
  const pen = canvas.getContext('2d')!;
  // JPEG has no transparency: without this, the clear parts of a screenshot are black.
  pen.fillStyle = '#fff';
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  const jpeg = await new Promise<Blob | null>((done) => canvas.toBlob(done, 'image/jpeg', 0.9));
  if (!jpeg) throw new Error('The picture could not be written');
  return new File([pdfOf(jpeg, canvas.width, canvas.height)], named(file, '.pdf'), {
    type: 'application/pdf',
  });
}

/** A PDF of one page that is filled by a JPEG. */
export function pdfOf(jpeg: Blob, width: number, height: number): Blob {
  const points = PAGE / Math.max(width, height);
  const [w, h] = [width, height].map((side) => (side * points).toFixed(2));
  const drawing = `q ${w} 0 0 ${h} 0 0 cm /I Do Q`;
  const parts: (string | Blob)[] = ['%PDF-1.4\n'];
  const places: number[] = [];
  let length = 9;
  const add = (...more: (string | Blob)[]) => {
    parts.push(...more);
    // The text is ASCII: a character is a byte.
    length += more.reduce((sum, one) => sum + (typeof one === 'string' ? one.length : one.size), 0);
  };
  const object = (...content: (string | Blob)[]) => {
    places.push(length);
    add(`${places.length} 0 obj\n`, ...content, '\nendobj\n');
  };
  object('<</Type/Catalog/Pages 2 0 R>>');
  object('<</Type/Pages/Kids[3 0 R]/Count 1>>');
  object(
    `<</Type/Page/Parent 2 0 R/MediaBox[0 0 ${w} ${h}]/Contents 4 0 R`,
    '/Resources<</XObject<</I 5 0 R>>>>>>',
  );
  object(`<</Length ${drawing.length}>>stream\n${drawing}\nendstream`);
  object(
    `<</Type/XObject/Subtype/Image/Width ${width}/Height ${height}/ColorSpace/DeviceRGB`,
    `/BitsPerComponent 8/Filter/DCTDecode/Length ${jpeg.size}>>stream\n`,
    jpeg,
    '\nendstream',
  );
  const table = length;
  const lines = places.map((place) => `${String(place).padStart(10, '0')} 00000 n \n`).join('');
  add(
    `xref\n0 ${places.length + 1}\n0000000000 65535 f \n${lines}`,
    `trailer<</Size ${places.length + 1}/Root 1 0 R>>\nstartxref\n${table}\n%%EOF`,
  );
  return new Blob(parts);
}

/** The sound of a video and its length. Rejects when the browser finds no sound in the file. */
export async function soundOf(video: File): Promise<{ sound: File; seconds: number }> {
  // The context gives the sound in its own rate.
  const context = new OfflineAudioContext(1, 1, RATE);
  const heard = await context.decodeAudioData(await video.arrayBuffer());
  const channels = Array.from({ length: heard.numberOfChannels }, (_, at) =>
    heard.getChannelData(at),
  );
  const sound = new File([wavOf(channels)], named(video, '.wav'), { type: 'audio/wav' });
  return { sound, seconds: heard.duration };
}

/**
 * The channels as one, in a WAV file of 16,000 samples a second and one byte a sample (µ-law): an
 * hour has 55 MB, and 16-bit samples would go over the limit of a recording after 31 minutes.
 */
export function wavOf(channels: Float32Array[]): ArrayBuffer {
  const count = channels[0].length;
  const file = new DataView(new ArrayBuffer(58 + count + (count % 2)));
  const word = (at: number, letters: string) =>
    [...letters].forEach((letter, i) => file.setUint8(at + i, letter.charCodeAt(0)));
  word(0, 'RIFF');
  file.setUint32(4, file.byteLength - 8, true);
  word(8, 'WAVEfmt ');
  file.setUint32(16, 18, true);
  file.setUint16(20, 7, true); // µ-law
  file.setUint16(22, 1, true); // one channel
  file.setUint32(24, RATE, true);
  file.setUint32(28, RATE, true); // bytes a second
  file.setUint16(32, 1, true); // bytes a sample
  file.setUint16(34, 8, true); // bits a sample
  word(38, 'fact');
  file.setUint32(42, 4, true);
  file.setUint32(46, count, true);
  word(50, 'data');
  file.setUint32(54, count, true);
  for (let at = 0; at < count; at++) {
    let sum = 0;
    for (const channel of channels) sum += channel[at];
    file.setUint8(58 + at, muLaw(sum / channels.length));
  }
  return file.buffer as ArrayBuffer;
}

/** One sample between -1 and 1 as a byte of G.711 µ-law. */
function muLaw(sample: number): number {
  const size = Math.min(32_635, Math.round(Math.abs(sample) * 32_767)) + 132;
  const exponent = 31 - Math.clz32(size) - 7;
  const mantissa = (size >> (exponent + 3)) & 15;
  return ~((sample < 0 ? 128 : 0) | (exponent << 4) | mantissa) & 255;
}

const TIMES = /^(?:\d+:)?\d+:\d+[.,]\d+\s+-->/;

/**
 * The words of a transcript. Of a file with subtitles (.vtt, .srt) the numbers, the times and the
 * marks go, and the words that one speaker says in a row stand in one paragraph.
 */
export function transcriptText(name: string, content: string): string {
  const text = content.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  if (!/\.(vtt|srt)$/i.test(name)) return text.trim();
  const said: { speaker: string; words: string }[] = [];
  for (const block of text.split(/\n{2,}/)) {
    const lines = block.split('\n');
    const at = lines.findIndex((line) => TIMES.test(line));
    if (at < 0) continue; // the head of the file, a style or a comment
    const spoken = lines.slice(at + 1).join(' ');
    const speaker = /<v(?:\.\S+)?\s+([^>]+)>/.exec(spoken)?.[1].trim() ?? '';
    const words = plain(spoken);
    if (!words) continue;
    const last = said.at(-1);
    if (speaker && last?.speaker === speaker) last.words += ` ${words}`;
    else said.push({ speaker, words });
  }
  return said.map(({ speaker, words }) => (speaker ? `${speaker}: ${words}` : words)).join('\n');
}

/** Text with no tags, and with its signs: `&amp;` is `&`. */
function plain(text: string): string {
  const signs: Record<string, string> = { amp: '&', lt: '<', gt: '>', nbsp: ' ' };
  return text
    .replace(/<[^>]*>/g, '')
    .replace(/&(amp|lt|gt|nbsp);/g, (_, sign: string) => signs[sign])
    .replace(/\s+/g, ' ')
    .trim();
}
