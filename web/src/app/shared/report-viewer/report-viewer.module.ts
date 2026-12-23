import { NgModule } from '@angular/core';
import { NgxExtendedPdfViewerModule } from 'ngx-extended-pdf-viewer';

import { ReportViewerComponent } from './report-viewer.component';

/** The PDF viewer of a report. Only the report screen imports it, so the library loads with it. */
@NgModule({
  declarations: [ReportViewerComponent],
  imports: [NgxExtendedPdfViewerModule],
  exports: [ReportViewerComponent],
})
export class ReportViewerModule {}
