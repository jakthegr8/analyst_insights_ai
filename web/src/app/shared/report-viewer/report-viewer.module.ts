import { NgModule } from '@angular/core';
import { getVersionSuffix, NgxExtendedPdfViewerModule } from 'ngx-extended-pdf-viewer';

import { ReportViewerComponent } from './report-viewer.component';

/** The PDF viewer of a report. Only the report screen imports it, so the library loads with it. */
@NgModule({
  declarations: [ReportViewerComponent],
  imports: [NgxExtendedPdfViewerModule],
  exports: [ReportViewerComponent],
})
export class ReportViewerModule {
  constructor() {
    // The library asks for its files one after the other when the first report opens. The browser
    // fetches them ahead, when it has nothing else to do.
    const version = getVersionSuffix('assets');
    for (const file of [
      `op-chaining-support.js?v=${version}`,
      `viewer-${version}.min.mjs`,
      `pdf.worker-${version}.min.mjs`,
      'locale/locale.json',
      'locale/en-US/viewer.ftl',
    ]) {
      const link = document.createElement('link');
      link.rel = 'prefetch';
      link.href = `assets/${file}`;
      document.head.append(link);
    }
  }
}
