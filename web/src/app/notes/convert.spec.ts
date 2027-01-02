import { pictureAsPdf, transcriptText, wavOf } from './convert';

describe('the files that the browser converts', () => {
  it('takes the words and the speakers of a subtitle file, and joins what one speaker says', () => {
    const vtt =
      '\uFEFFWEBVTT\r\n\r\nNOTE made by a tool\r\n\r\n1\r\n00:00:01.000 --> 00:00:02.000\r\n' +
      '<v CFO>Costs &amp; output</v>\r\n\r\n00:02.000 --> 00:03.000\r\n<v CFO>are <i>flat</i>.</v>' +
      '\r\n\r\n00:03.000 --> 00:04.000\r\n<v Analyst>In 2028?</v>';
    expect(transcriptText('call.vtt', vtt)).toBe('CFO: Costs & output are flat.\nAnalyst: In 2028?');
    const srt = '1\n00:00:01,000 --> 00:00:02,000\nFirst.\n\n2\n00:00:02,000 --> 00:00:03,000\nSecond.';
    expect(transcriptText('call.SRT', srt)).toBe('First.\nSecond.');
    expect(transcriptText('call.txt', ' CFO: as it is\r\n12:30 lunch ')).toBe(
      'CFO: as it is\n12:30 lunch',
    );
  });

  it('writes a WAV file that plays back the mean of the channels', async () => {
    const one = Float32Array.from({ length: 16_000 }, (_, at) => Math.sin(at / 20));
    const file = wavOf([one, new Float32Array(16_000)]);
    const context = new OfflineAudioContext(1, 1, 16_000);
    const back = (await context.decodeAudioData(file)).getChannelData(0);
    expect(back.length).toBe(16_000);
    const worst = back.reduce((most, value, at) => Math.max(most, Math.abs(value - one[at] / 2)), 0);
    expect(worst).toBeLessThan(0.03);
  });

  it('writes a picture as a PDF whose table names the place of each object', async () => {
    const canvas = document.createElement('canvas');
    canvas.width = 4000;
    canvas.height = 1000;
    canvas.getContext('2d')!.fillRect(0, 0, 10, 10);
    const png = await new Promise<Blob>((done) => canvas.toBlob((blob) => done(blob!)));
    const pdf = await pictureAsPdf(new File([png], 'board.PNG'));
    expect(pdf.name).toBe('board.pdf');
    const text = new TextDecoder('latin1').decode(await pdf.arrayBuffer());
    expect(text).toContain('/Width 2500/Height 625');
    const places = [...text.matchAll(/^(\d{10}) 00000 n/gm)].map(([, place]) => Number(place));
    expect(places.length).toBe(5);
    places.forEach((place, at) => expect(text.slice(place)).toMatch(new RegExp(`^${at + 1} 0 obj`)));
  });
});
