# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

All users are staff of one firm. There are three groups, and they have equal weight: no group
wins a design trade-off.

- Research analysts, on the buy side and on the sell side. An equity analyst values a company,
  forecasts its results and names the risks to that view.
- Editorial and compliance.
- Sales, marketing and trading.

Every role has the same screens and the same functions. The role of a person decides which
reports that person may read. Clients and other people outside the firm get no account.

Two supporting roles exist: compliance officers, who maintain the restricted list and review
conversations, and product administrators.

The first release is a pilot for about 200 people. The full product plans for about 5,000.

## Product Purpose

Analyst Insights AI (working name) is an assistant for the firm's research on equity, economics,
and fixed income, currencies and commodities (FICC). A person asks a question in plain language
and gets an answer taken from published research, with a citation for every claim.

It replaces an existing assistant that works but is not trusted enough for wide use.

Success for the first release:

- The owner's acceptance set passes.
- At least 95% of answers are grounded, and citation quality is at least 95%.
- At least 99.5% of the reports in scope are searchable.
- Time saved per report and user satisfaction are measured in the pilot. Their targets are open
  (question Q99 in `intent.md`).

## Positioning

Trusted answers come first. Each of these is true of the product, and together they set it apart
from a general chat assistant:

- Every claim cites a report and a page. With no evidence, the assistant declines.
- The assistant reports what the research says. It creates no rating, no price target and no
  recommendation of its own.
- Numbers come from typed lookups and from calculations that code runs. No model writes a query.
- A restricted list and an entitlement list by role apply to search, answers, lookups,
  suggestions and report files.
- Every conversation goes to a write-once record that is kept for 5 to 7 years.

## Operating Context

- People use it at work, on a laptop. The laptop is the target screen. A phone layout is not a
  goal.
- Typical tasks: summarise a report, ask about one report, ask across reports, look up coverage,
  ratings and price targets, find a report, follow a suggested next question.
- The source material is published research reports. Each report arrives as a PDF and as an HTML
  page. The PDF is the indexed source, so a citation opens the report at a page.
- A person reads an answer beside its sources and can open the cited report in a viewer.

## Capabilities and Constraints

Ten capabilities of the first release:

1. Report summaries, short and long.
2. Questions on one chosen report, with page citations.
3. Questions across reports, with a citation for each claim.
4. Coverage and ratings lookup. Equity research only.
5. Report search by company, analyst, date, type, research area and topic.
6. Up to three suggested follow-up questions after each answer, when the user turns them on.
7. Estimates lookup: the estimate in force and the value that it replaced.
8. Glossary definitions, in the firm's own words.
9. The rating beside the score of the firm's quantitative model, with no verdict on the two.
10. A brief on the user's own list, on the ask screen: the newest report and the newest changes.

Screens: sign-in, ask, report search, report, coverage. The ask screen has two views, the classic
view and the chat view, with a switch between them.

Constraints:

- The front end is Angular 19.2 with NgModules, hash routing, template-driven forms, and the
  libraries listed in `docs/specs/09-web-ui.md`. This matches the firm's existing application and
  does not change.
- The page makes no request to another host. The one font is self-hosted and has an open licence.
- Text from the server is shown as text, never as markup.
- Where the mockup and `docs/specs/09-web-ui.md` differ, the specification wins.
- This repository is public. It holds no name and no detail of the existing assistant, which is
  called the "reference product" here.

Terms: a *turn* is one free-text request and its answer. A *source* is a cited part of a report.
*Coverage* is which analyst covers which company. The *restricted list* names companies whose
content must not be shown. The *entitlement list* gives each role its research areas. A *research
area* is equity, economics or FICC.

Open decisions:

- One of the two views will be removed later. Which one is not decided. Until then both views get
  equal design effort, and each stays removable without a change to the other.
- The product name is a working name.

## Brand Commitments

Binding for all design work:

- The look matches the firm's reference site.
- Every box, card, panel, text field and text area is square. A button has a corner of 4 pixels.
  There are no pill shapes. The citation number stays a circle.
- The colours, the type and the measures are the CSS variables in `web/src/styles.css`.
- No clutter: no label, hint or switch is added to the side bar or the header without a clear
  need. The credit is a small tab at the edge of the window.
- The switch between the two views floats at the edge of the window and takes no room in the
  layout.

A design command refines inside this look. It does not replace it.

## Evidence on Hand

- `intent.md`: purpose, users, scope, decisions and open questions.
- `docs/specs/09-web-ui.md`: the requirements of every screen and of both views.
- `docs/nfr.md`: the quality targets.
- `fixtures/`: invented sample data. The proof of concept runs on it.
- `web/e2e/`: end-to-end tests of the screens.
- The approved mockups and the owner's acceptance set are kept outside this repository.

Not on hand, and not to be invented: testimonials, usage data, pilot measurements, client names,
and any figure from the reference product.

## Product Principles

1. Trust before reach. An answer without evidence is worse than no answer.
2. The assistant reports the research and adds no opinion of its own.
3. The access rules hold on every screen and in every state, including loading, empty and error
   states.
4. One product for every role: the same screens and the same functions.
5. A known pattern beats a new one. The people who use it know the firm's existing application.

## Accessibility & Inclusion

- Target: Web Content Accessibility Guidelines (WCAG) 2.2, level AA. This is an assumption in
  `docs/nfr.md` (NFR-111). Question Q91 in `intent.md` is not answered yet.
- Every control works with the keyboard, has a visible focus mark and an accessible name.
- Text and controls meet a contrast of 4.5 to 1.
- Motion stops when the user asks for reduced motion.
- A streamed answer is a live region, so a screen reader hears it.
