// Generated from contracts/openapi.yaml by `npm run api:types`. Do not edit.

export interface paths {
    "/healthz": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getHealth"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/session": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getSession"];
        put?: never;
        post: operations["signIn"];
        delete: operations["signOut"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/session/password": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["changePassword"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/turns": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["createTurn"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/turns/{turn_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getTurn"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/turns/{turn_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["streamTurn"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/turns/{turn_id}/feedback": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["sendFeedback"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/turns/{turn_id}/suggestions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["suggestLater"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/turns/{turn_id}/copy": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["recordCopy"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/conversations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listConversations"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/conversations/{conversation_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getConversation"];
        put?: never;
        post?: never;
        delete: operations["deleteConversation"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/starters": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listStarters"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/speech": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["readAloud"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/speech/transcription": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["transcribe"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/companies": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["searchCompanies"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listReports"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/reports/facets": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getReportFacets"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/reports/{document_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getReport"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/reports/{document_id}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getReportFile"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/coverage": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getCoverage"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/brief": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getBrief"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/results": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listResults"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/results/{document_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getResults"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/my-list": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getMyList"];
        put: operations["putMyList"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/dev/login": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["devLogin"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/notes": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listNotes"];
        put?: never;
        post: operations["createNote"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/notes/{note_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getNote"];
        put: operations["updateNote"];
        post?: never;
        delete: operations["deleteNote"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/notes/{note_id}/restore": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["restoreNote"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/notes/{note_id}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getNoteFile"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/models": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listModels"];
        put?: never;
        post: operations["createModel"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/models/{model_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getModel"];
        put: operations["updateModel"];
        post?: never;
        delete: operations["deleteModel"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/models/{model_id}/proposals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        post: operations["proposeInputs"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/models/{model_id}/workbook": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getModelWorkbook"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/drafts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["listDrafts"];
        put?: never;
        post: operations["createDraft"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/drafts/{draft_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getDraft"];
        put?: never;
        post?: never;
        delete: operations["deleteDraft"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/drafts/{draft_id}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get: operations["getDraftFile"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        Error: {
            error: {
                code: "sign_in_failed" | "not_signed_in" | "password_change_required" | "xsrf_failed" | "list_not_editable" | "not_found" | "restricted" | "rate_limited" | "invalid_request" | "service_problem" | "notes_read_only" | "company_restricted" | "changed_meanwhile" | "inputs_wait" | "day_limit" | "text_too_long" | "file_too_large" | "too_many_pages" | "encrypted" | "not_a_pdf" | "not_a_recording" | "not_agreed";
                message: string;
                inputs?: components["schemas"]["input_name"][];
            };
        };
        SignInRequest: {
            sign_in_name: string;
            password: string;
        };
        PasswordChangeRequest: {
            current_password: string;
            new_password: string;
        };
        User: {
            user_key: string;
            display_name: string;
            role: "analyst" | "editorial" | "compliance_officer" | "sales" | "marketing" | "trading" | "administrator";
            side: "buy" | "sell" | "none";
            analyst_key: string | null;
            notes?: "own" | "samples" | "off";
        };
        SessionState: {
            user: components["schemas"]["User"];
            must_change_password: boolean;
            expires_at: string;
            report_count: number;
            speech: boolean;
        };
        SpeechRequest: {
            text: string;
        };
        Transcription: {
            text: string;
        };
        TurnRequest: {
            origin: "ask" | "report" | "search" | "coverage";
            conversation_id?: string | null;
            question?: string | null;
            action?: "summary_short" | "summary_long" | "topic_search" | null;
            scope?: null | {
                document_id: string;
            };
            company_key?: null | components["schemas"]["company_key"];
            suggestion_id?: string | null;
            suggestions?: boolean;
            sources?: "reports" | "notes" | "both";
        };
        NoteSummary: {
            note_id: string;
            version: number;
            source: "typed" | "pdf" | "recording";
            title: string;
            kind: "meeting" | "call" | "document" | "other";
            event_date: string;
            company: null | components["schemas"]["company"];
            people: string;
            page_count: number | null;
            seconds: number | null;
            status: "reading" | "ready" | "failed";
            reason: "no_text" | "too_long" | "not_readable" | null;
            left_out: number;
            restricted: boolean;
            erased_on: string | null;
        };
        NoteItem: {
            note_id: string;
            version: number;
            source: "typed" | "pdf" | "recording";
            title: string;
            kind: "meeting" | "call" | "document" | "other";
            event_date: string;
            company: null | components["schemas"]["company"];
            people: string;
            page_count: number | null;
            seconds: number | null;
            status: "reading" | "ready" | "failed";
            reason: "no_text" | "too_long" | "not_readable" | null;
            left_out: number;
            restricted: boolean;
            erased_on: string | null;
            excerpt: string;
        };
        NoteLimits: {
            typed_chars: number;
            typed_a_day: number;
            typed_today: number;
            pdf_pages: number;
            pdf_mb: number;
            pdf_a_day: number;
            pdf_today: number;
            recording_minutes: number;
            recording_mb: number;
            recordings_a_day: number;
            recordings_today: number;
        };
        NoteList: {
            items: components["schemas"]["NoteItem"][];
            deleted: components["schemas"]["NoteSummary"][];
            total: number;
            limits: components["schemas"]["NoteLimits"];
        };
        NoteUse: {
            kind: "model" | "draft";
            id: string;
            name: string;
            created_at: string;
        };
        NoteDetail: {
            note_id: string;
            version: number;
            source: "typed" | "pdf" | "recording";
            title: string;
            kind: "meeting" | "call" | "document" | "other";
            event_date: string;
            company: null | components["schemas"]["company"];
            people: string;
            page_count: number | null;
            seconds: number | null;
            status: "reading" | "ready" | "failed";
            reason: "no_text" | "too_long" | "not_readable" | null;
            left_out: number;
            restricted: boolean;
            erased_on: string | null;
            text: string | null;
            parts: components["schemas"]["part"][] | null;
            speakers: string[];
            changed_at: string;
            used_by: components["schemas"]["NoteUse"][];
        };
        NoteChange: {
            version: number;
            title: string;
            kind: "meeting" | "call" | "document" | "other";
            event_date: string;
            company_key: string | null;
            people: string;
            text?: string | null;
            part_texts?: string[] | null;
            speakers?: string[] | null;
        };
        ModelSummary: {
            model_id: string;
            name: string;
            company: components["schemas"]["company"];
            currency: string;
            changed_at: string;
            waiting: number;
            nav_per_share: number | null;
            restricted: boolean;
        };
        ModelList: {
            items: components["schemas"]["ModelSummary"][];
        };
        ModelRequest: {
            name: string;
            company_key: string;
            currency: "USD" | "CAD" | "AUD" | "GBP" | "EUR";
            metal: string;
            unit: "lb" | "oz" | "t" | "kg";
            first_year: number;
            years: number;
        };
        InputChange: {
            name: components["schemas"]["input_name"];
            values?: (number | null)[] | null;
            proposal?: number | null;
        };
        ModelChange: {
            version: number;
            name?: string | null;
            inputs?: components["schemas"]["InputChange"][];
        };
        ModelDetail: {
            model: components["schemas"]["nav_model"];
            waiting: components["schemas"]["input_name"][];
            result: null | components["schemas"]["nav_result"];
        };
        DraftRequest: {
            model_id: string;
        };
        DraftSummary: {
            draft_id: string;
            model_id: string;
            model_name: string;
            company: components["schemas"]["company"];
            created_at: string;
            status: "writing" | "ready" | "failed";
            model_changed: boolean;
            restricted: boolean;
        };
        DraftList: {
            items: components["schemas"]["DraftSummary"][];
        };
        DraftDetail: {
            draft: components["schemas"]["draft"];
            model_changed: boolean;
        };
        TurnAccepted: {
            turn_id: string;
            conversation_id: string;
        };
        FeedbackRequest: {
            rating: "up" | "down" | "none";
            reason?: "wrong_fact" | "wrong_source" | "missing" | "not_useful" | "other" | null;
            comment?: string | null;
        };
        ConversationSummary: {
            conversation_id: string;
            title: string;
            started_at: string;
            turn_count: number;
            document_id: string | null;
        };
        CompanyOption: {
            company_key: string;
            name: string;
            ticker: string;
        };
        ReportListItem: {
            document_id: string;
            title: string;
            doc_kind: string;
            published_at: string;
            company_names: string[];
            tickers: string[];
            sector: string | null;
            region: string | null;
            report_reason: string | null;
            industry: string | null;
            subject: string | null;
            frequency: string | null;
            series: string | null;
            page_count: number;
            has_summary: boolean;
        };
        ReportList: {
            total: number;
            page: number;
            page_size: number;
            items: components["schemas"]["ReportListItem"][];
        };
        ReportFacets: {
            research_areas: components["schemas"]["research_area"][];
            doc_kinds: string[];
            report_reasons: string[];
            sectors: string[];
            industries: string[];
            subjects: string[];
            frequencies: string[];
            series: string[];
            regions: string[];
            analysts: components["schemas"]["AnalystOption"][];
        };
        AnalystOption: {
            analyst_key: string;
            name: string;
        };
        KeyFact: {
            name: "rating" | "previous_rating" | "price_target" | "previous_price_target" | "price" | "horizon";
            value: string;
            page: number;
        };
        ReportDetail: {
            document_id: string;
            version: number;
            title: string;
            headline: string | null;
            doc_kind: string;
            published_at: string;
            report_date: string;
            company: null | components["schemas"]["CompanyOption"];
            stated_company: string | null;
            mentioned_companies: components["schemas"]["CompanyOption"][];
            sector: string | null;
            region: string | null;
            report_reason: string | null;
            industry: string | null;
            subject: string | null;
            frequency: string | null;
            series: string | null;
            analysts: components["schemas"]["AnalystOption"][];
            page_count: number;
            has_summary: boolean;
            summary: null | {
                source: "analyst" | "generated";
                text: string;
                page_from: number | null;
                page_to: number | null;
            };
            key_facts: components["schemas"]["KeyFact"][];
            newer_report: null | {
                document_id: string;
                title: string;
                published_at: string;
            };
        };
        BriefItem: {
            kind: "new_report" | "rating_change" | "target_change" | "estimate_change" | "score_change";
            company_key: string;
            company_name: string;
            ticker: string;
            text: string;
            as_of: string;
            document_id: string | null;
            question: string | null;
        };
        Brief: {
            has_names: boolean;
            items: components["schemas"]["BriefItem"][];
            restricted: string[];
        };
        CoverageRow: {
            company_key: string;
            company_name: string;
            ticker: string;
            sector: string | null;
            restricted: boolean;
            rating_code: string | null;
            rating_name: string | null;
            price_target: number | null;
            previous_price_target: number | null;
            currency: string | null;
            last_report_at: string | null;
            last_report_id: string | null;
            analyst_key: string | null;
            analyst_name: string | null;
            model_score: number | null;
        };
        CoverageList: {
            as_of: string;
            model_scores_as_of: string | null;
            rows: components["schemas"]["CoverageRow"][];
            rating_mix: {
                rating_code: string;
                rating_name: string;
                count: number;
            }[];
            restricted_count: number;
            facets: {
                sectors: string[];
                ratings: {
                    rating_code: string;
                    rating_name: string;
                }[];
                analysts: components["schemas"]["AnalystOption"][];
            };
        };
        MyList: {
            editable: boolean;
            companies: components["schemas"]["CompanyOption"][];
        };
        ResultsSource: {
            no: number;
            document_id: string;
            title: string;
            published_at: string;
            page: number;
            quote: string | null;
            url: string | null;
        };
        ResultsQuarter: {
            value: string;
            label: string;
        };
        ResultsComparison: {
            text: string;
            difference: string;
            direction: "above" | "below" | "level";
            good: boolean | null;
        };
        ResultsFigure: {
            name: string;
            actual: string;
            source: number | null;
            estimate: components["schemas"]["ResultsComparison"] | null;
            consensus: components["schemas"]["ResultsComparison"] | null;
            year_ago: components["schemas"]["ResultsComparison"] | null;
        };
        ResultsDriver: {
            driver: string;
            effect: "helped" | "hurt";
            text: string;
        };
        ResultsRow: {
            company_key: string | null;
            company_name: string;
            ticker: string | null;
            sector: string | null;
            document_id: string | null;
            published_at: string | null;
            release: boolean;
            eps: components["schemas"]["ResultsFigure"] | null;
            eps_gap_percent: number | null;
            revenue: components["schemas"]["ResultsFigure"] | null;
            guidance: "raised" | "lowered" | "mixed" | "held" | "given" | null;
            price_target: string | null;
            previous_price_target: string | null;
            target_change: "raised" | "lowered" | "held" | "changed" | "new" | null;
            reasons: components["schemas"]["ResultsDriver"][];
            disagrees: boolean;
        };
        ResultsSeason: {
            quarters: components["schemas"]["ResultsQuarter"][];
            quarter: string | null;
            rows: components["schemas"]["ResultsRow"][];
            not_read: number;
            restricted: string[];
        };
        ResultsReport: {
            document_id: string;
            label: string;
        };
        ResultsReason: {
            text: string;
            effect: "helped" | "hurt";
            management: boolean;
            source: number;
        };
        ResultsChange: {
            name: string;
            before: string | null;
            now: string;
            change: "raised" | "lowered" | "held" | "changed" | "new" | null;
            sources: number[];
        };
        ResultsOneOff: {
            text: string;
            without: string | null;
            source: number;
        };
        ResultsConflict: {
            text: string;
            source: number;
        };
        ResultsSegmentRow: {
            name: string;
            actual: string;
            year_ago: components["schemas"]["ResultsComparison"] | null;
            share: string | null;
        };
        ResultsSegments: {
            title: string;
            measure: string;
            rows: components["schemas"]["ResultsSegmentRow"][];
            source: number;
        };
        ResultsWatch: {
            text: string;
            kind: "event" | "management" | "risk";
            source: number;
        };
        ResultsGuidance: {
            name: string;
            estimate: string;
            guidance: string;
            position: string;
            sources: number[];
        };
        ResultsPoint: {
            quarter: string;
            value: number;
            text: string;
        };
        ResultsHistory: {
            name: string;
            points: components["schemas"]["ResultsPoint"][];
            source: number;
        };
        ResultsDetail: {
            document_id: string;
            title: string;
            published_at: string;
            url: string | null;
            release_id: string | null;
            company_name: string;
            ticker: string | null;
            quarter: string;
            quarter_label: string;
            reports: components["schemas"]["ResultsReport"][];
            summary: string;
            figures: components["schemas"]["ResultsFigure"][];
            reasons: components["schemas"]["ResultsReason"][];
            changes: components["schemas"]["ResultsChange"][];
            one_offs: components["schemas"]["ResultsOneOff"][];
            conflicts: components["schemas"]["ResultsConflict"][];
            segments: components["schemas"]["ResultsSegments"] | null;
            watch: components["schemas"]["ResultsWatch"][];
            general_risks: string[];
            guidance: components["schemas"]["ResultsGuidance"][];
            history: components["schemas"]["ResultsHistory"][];
            sources: components["schemas"]["ResultsSource"][];
        };
        StreamEvent: {
            event: "status";
            data: {
                step: "checks" | "routing" | "lookup" | "searching" | "reading" | "writing" | "checking";
            };
        } | {
            event: "source_line";
            data: {
                text: string;
            };
        } | {
            event: "source";
            data: components["schemas"]["source"];
        } | {
            event: "block";
            data: components["schemas"]["block"];
        } | {
            event: "decline";
            data: components["schemas"]["decline"];
        } | {
            event: "suggestions";
            data: {
                items: components["schemas"]["suggestion"][];
            };
        } | {
            event: "done";
            data: components["schemas"]["turn"];
        } | {
            event: "failed";
            data: components["schemas"]["Error"];
        };
        input_name: "output" | "price" | "unit_cost" | "capital_spending" | "tax_rate" | "discount_rate" | "net_debt" | "shares";
        company_key: string;
        date_time: string;
        block: {
            seq: number;
            kind: "sentence" | "passage" | "report_hit" | "notice";
            text: string;
            citations: number[];
            view: "firm" | "management" | "third_party" | null;
            labels: ("stale_number" | "older_evidence" | "calculated" | "partial" | "mixed_attribution")[];
            notice_kind: "sentence_removed" | "older_evidence" | "partial_summary" | "passage_only" | "answer_stopped" | null;
            report_hit: null | {
                document_id: string;
                title: string;
                doc_kind: string;
                published_at: string;
                company_names: string[];
                page_count: number;
                page: number | null;
                snippet: null | {
                    pre: string;
                    hit: string;
                    post: string;
                };
                ranker_score: number | null;
            };
        };
        source: {
            no: number;
            kind: "passage" | "fact" | "note";
            passage_id: string | null;
            fact_id: string | null;
            document_id: string | null;
            version: number | null;
            title: string | null;
            doc_kind: string | null;
            published_at: string | null;
            page_from: number | null;
            page_to: number | null;
            quote: string | null;
            analyst_name: string | null;
            stated: null | {
                rating_name: string | null;
                price_target: number | null;
                currency: string | null;
                as_of: string;
            };
            current: null | {
                rating_name: string | null;
                price_target: number | null;
                currency: string | null;
                as_of: string;
            };
            can_open?: boolean;
            note_id?: string | null;
            place?: string | null;
            seconds?: number | null;
            note_state?: "changed" | "deleted" | null;
            whole_report?: boolean;
            newer_report: null | {
                document_id: string;
                published_at: string;
            };
            label: string | null;
        };
        date: string;
        fact: {
            fact_id: string;
            type: "rating" | "previous_rating" | "price_target" | "previous_price_target" | "price" | "upside" | "horizon" | "count" | "total_rated" | "report_count" | "estimate" | "previous_estimate" | "model_score" | "model_factor" | "model_change" | "definition";
            rating_code?: string | null;
            metric?: string | null;
            company_key: string | null;
            value: number | string;
            unit: "per_share" | "millions" | "percent" | "count" | null;
            currency: string | null;
            period: string | null;
            as_of: components["schemas"]["date"];
            label: string;
            source: {
                kind: "coverage_list" | "report_box" | "catalogue" | "calculation" | "estimates_list" | "model_scores" | "glossary";
                document_id: string | null;
                page: number | null;
                input_fact_ids: string[];
            };
        };
        decline: {
            reason: "no_evidence" | "restricted" | "out_of_scope" | "needs_clarification" | "service_problem";
            text: string;
            offer: null | {
                kind: "ask_all_reports" | "ask_reports" | "clarify";
                options: {
                    label: string;
                    company_key: components["schemas"]["company_key"];
                }[];
            };
        };
        checks: {
            prompt_attack: "passed" | "blocked" | "unavailable";
            personal_data: "passed" | "blocked" | "unavailable";
            restricted_list: "clear" | "blocked";
            evidence_gate: null | {
                passed: boolean;
                top_score: number | null;
                kept: number;
                dropped: number;
            };
            sentences: {
                released: number;
                removed: number;
            };
        };
        suggestion: {
            suggestion_id: string;
            text: string;
            kind: "deepen" | "compare" | "quantify" | "challenge" | "starter";
        };
        turn: {
            turn_id: string;
            conversation_id: string;
            created_at: components["schemas"]["date_time"];
            origin: "ask" | "report" | "search" | "coverage";
            question: string | null;
            action: "summary_short" | "summary_long" | "topic_search" | null;
            scope: null | {
                document_id: string;
            };
            status: "running" | "answered" | "declined" | "failed";
            path: "A" | "B" | "C1" | "C2" | "D" | "E" | "F" | "G" | "H" | "I" | "J" | null;
            label: "AI-generated summary, not a research report. Verify against the source.";
            source_line: string | null;
            blocks: components["schemas"]["block"][];
            sources: components["schemas"]["source"][];
            facts: components["schemas"]["fact"][];
            decline: null | components["schemas"]["decline"];
            checks: null | components["schemas"]["checks"];
            suggestions: components["schemas"]["suggestion"][];
            record_saved_at: string | null;
            evidence_from?: "reports" | "notes" | "both";
            company_key?: null | components["schemas"]["company_key"];
        };
        research_area: "equity" | "economics" | "ficc";
        company: {
            company_key: components["schemas"]["company_key"];
            name: string;
            ticker: string;
        };
        part: {
            start: number;
            end: number;
            speaker: number;
            text: string;
        };
        note_quote: {
            note_id: string;
            title: string;
            event_date: components["schemas"]["date"];
            place: string;
            quote: string;
        };
        proposal: {
            values: (number | null)[];
            source: components["schemas"]["note_quote"];
        };
        model_input: {
            name: components["schemas"]["input_name"];
            values: (number | null)[];
            state: "blank" | "proposed" | "approved" | "typed";
            source: null | components["schemas"]["note_quote"];
            proposals: components["schemas"]["proposal"][];
        };
        refused_value: {
            name: components["schemas"]["input_name"];
            reason: "unit" | "currency";
            source: components["schemas"]["note_quote"];
        };
        nav_model: {
            model_id: string;
            version: number;
            name: string;
            company: components["schemas"]["company"];
            currency: "USD" | "CAD" | "AUD" | "GBP" | "EUR";
            metal: string;
            unit: "lb" | "oz" | "t" | "kg";
            first_year: number;
            years: number;
            inputs: components["schemas"]["model_input"][];
            refused: components["schemas"]["refused_value"][];
            created_at: components["schemas"]["date_time"];
            changed_at: components["schemas"]["date_time"];
        };
        nav_result: {
            revenue: number[];
            operating_cost: number[];
            capital_spending: number[];
            before_tax: number[];
            tax: number[];
            cash_flow: number[];
            nav_mine: number;
            net_debt: number;
            nav_company: number;
            shares: number;
            nav_per_share: number;
            price_changes: number[];
            rates: number[];
            sensitivity: (number | null)[][];
        };
        draft_sentence: {
            text: string;
            citations: number[];
        };
        draft_section: {
            key: "summary" | "rating_and_target" | "company" | "industry" | "management" | "mine" | "financial_position" | "valuation" | "risks" | "missing" | "sources";
            state: "written" | "no_source" | "blank";
            sentences: components["schemas"]["draft_sentence"][];
        };
        draft_source: {
            no: number;
            note_id: string;
            title: string;
            event_date: components["schemas"]["date"];
            places: string[];
        };
        draft: {
            draft_id: string;
            created_at: components["schemas"]["date_time"];
            status: "writing" | "ready" | "failed";
            model: components["schemas"]["nav_model"];
            result: components["schemas"]["nav_result"];
            sections: components["schemas"]["draft_section"][];
            sources: components["schemas"]["draft_source"][];
        };
    };
    responses: {
        NotesClosed: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        Conflict: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        NotSignedIn: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        Forbidden: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        NotFound: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        Invalid: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        Unavailable: {
            headers: {
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
        RateLimited: {
            headers: {
                "Retry-After"?: number;
                [name: string]: unknown;
            };
            content: {
                "application/json": components["schemas"]["Error"];
            };
        };
    };
    parameters: {
        TurnId: string;
        DocumentId: string;
        NoteId: string;
        ModelId: string;
        DraftId: string;
    };
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    getHealth: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        status: "ok" | "degraded";
                    };
                };
            };
        };
    };
    getSession: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SessionState"];
                };
            };
            401: components["responses"]["NotSignedIn"];
        };
    };
    signIn: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SignInRequest"];
            };
        };
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SessionState"];
                };
            };
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
        };
    };
    signOut: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
        };
    };
    changePassword: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PasswordChangeRequest"];
            };
        };
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    createTurn: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["TurnRequest"];
            };
        };
        responses: {
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TurnAccepted"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
        };
    };
    getTurn: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                turn_id: components["parameters"]["TurnId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["turn"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    streamTurn: {
        parameters: {
            query?: never;
            header?: {
                "Last-Event-ID"?: number;
            };
            path: {
                turn_id: components["parameters"]["TurnId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "text/event-stream": components["schemas"]["StreamEvent"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    sendFeedback: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                turn_id: components["parameters"]["TurnId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FeedbackRequest"];
            };
        };
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
        };
    };
    suggestLater: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                turn_id: components["parameters"]["TurnId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        items: components["schemas"]["suggestion"][];
                    };
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            429: components["responses"]["RateLimited"];
        };
    };
    recordCopy: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                turn_id: components["parameters"]["TurnId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            429: components["responses"]["RateLimited"];
        };
    };
    listConversations: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        items: components["schemas"]["ConversationSummary"][];
                    };
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
        };
    };
    getConversation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        conversation_id: string;
                        turns: components["schemas"]["turn"][];
                        ratings: {
                            [key: string]: "up" | "down";
                        };
                    };
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    deleteConversation: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                conversation_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    listStarters: {
        parameters: {
            query: {
                screen: "ask" | "report" | "coverage";
                document_id?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        items: components["schemas"]["suggestion"][];
                    };
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    readAloud: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["SpeechRequest"];
            };
        };
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "audio/mpeg": string;
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
            503: components["responses"]["Unavailable"];
        };
    };
    transcribe: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "audio/*": string;
            };
        };
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Transcription"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
            503: components["responses"]["Unavailable"];
        };
    };
    searchCompanies: {
        parameters: {
            query: {
                q: string;
                with_reports?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": {
                        items: components["schemas"]["CompanyOption"][];
                    };
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    listReports: {
        parameters: {
            query?: {
                company?: string;
                research_area?: components["schemas"]["research_area"];
                doc_kind?: string;
                report_reason?: string;
                sector?: string;
                industry?: string;
                subject?: string;
                frequency?: string;
                series?: string;
                region?: string;
                analyst?: string;
                name?: string;
                published_from?: string;
                published_to?: string;
                page?: number;
                page_size?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    getReportFacets: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportFacets"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
        };
    };
    getReport: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                document_id: components["parameters"]["DocumentId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            404: components["responses"]["NotFound"];
        };
    };
    getReportFile: {
        parameters: {
            query?: never;
            header?: {
                "If-None-Match"?: string;
            };
            path: {
                document_id: components["parameters"]["DocumentId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    ETag?: string;
                    [name: string]: unknown;
                };
                content: {
                    "application/pdf": string;
                };
            };
            304: {
                headers: {
                    ETag?: string;
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            404: components["responses"]["NotFound"];
        };
    };
    getCoverage: {
        parameters: {
            query?: {
                sector?: string;
                rating?: string;
                analyst?: string;
                mine?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CoverageList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    getBrief: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Brief"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
        };
    };
    listResults: {
        parameters: {
            query?: {
                quarter?: string;
                mine?: boolean;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ResultsSeason"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    getResults: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                document_id: components["parameters"]["DocumentId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ResultsDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Error"];
                };
            };
            404: components["responses"]["NotFound"];
        };
    };
    getMyList: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
        };
    };
    putMyList: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": {
                    company_keys: string[];
                };
            };
        };
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MyList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            422: components["responses"]["Invalid"];
        };
    };
    devLogin: {
        parameters: {
            query: {
                as: string;
                next?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            303: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            404: components["responses"]["NotFound"];
        };
    };
    listNotes: {
        parameters: {
            query?: {
                words?: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NoteList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createNote: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": {
                    title: string;
                    kind: "meeting" | "call" | "document" | "other";
                    event_date?: string | null;
                    company_key?: string | null;
                    people?: string;
                    text?: string | null;
                    file?: string | null;
                    agreed?: boolean;
                };
            };
        };
        responses: {
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NoteDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
        };
    };
    getNote: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                note_id: components["parameters"]["NoteId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NoteDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    updateNote: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                note_id: components["parameters"]["NoteId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["NoteChange"];
            };
        };
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NoteDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["Conflict"];
            422: components["responses"]["Invalid"];
        };
    };
    deleteNote: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                note_id: components["parameters"]["NoteId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
    restoreNote: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                note_id: components["parameters"]["NoteId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["NoteDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
    getNoteFile: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                note_id: components["parameters"]["NoteId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/pdf": string;
                    "audio/*": string;
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    listModels: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createModel: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ModelRequest"];
            };
        };
        responses: {
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            422: components["responses"]["Invalid"];
        };
    };
    getModel: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: components["parameters"]["ModelId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
    updateModel: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: components["parameters"]["ModelId"];
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ModelChange"];
            };
        };
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["Conflict"];
            422: components["responses"]["Invalid"];
        };
    };
    deleteModel: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: components["parameters"]["ModelId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
    proposeInputs: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: components["parameters"]["ModelId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ModelDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            429: components["responses"]["RateLimited"];
            503: components["responses"]["Unavailable"];
        };
    };
    getModelWorkbook: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                model_id: components["parameters"]["ModelId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": string;
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["Conflict"];
        };
    };
    listDrafts: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DraftList"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["Forbidden"];
            404: components["responses"]["NotFound"];
        };
    };
    createDraft: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["DraftRequest"];
            };
        };
        responses: {
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DraftSummary"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
            409: components["responses"]["Conflict"];
            422: components["responses"]["Invalid"];
            429: components["responses"]["RateLimited"];
        };
    };
    getDraft: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                draft_id: components["parameters"]["DraftId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DraftDetail"];
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
    deleteDraft: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                draft_id: components["parameters"]["DraftId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
    getDraftFile: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                draft_id: components["parameters"]["DraftId"];
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": string;
                };
            };
            401: components["responses"]["NotSignedIn"];
            403: components["responses"]["NotesClosed"];
            404: components["responses"]["NotFound"];
        };
    };
}
