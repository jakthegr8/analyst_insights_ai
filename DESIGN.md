---
name: Analyst Insights AI
description: "A research assistant that reads like a printed research note: square, ruled and flat, with one ink accent."
colors:
  claret: "#8b1d41"
  claret-deep: "#6a1532"
  claret-wash: "#f6ecef"
  ink: "#383b3e"
  ink-black: "#000000"
  ink-muted: "#555555"
  rule: "#bbbcbc"
  rule-strong: "#707070"
  band-grey: "#f5f5f5"
  card-grey: "#e4e4e4"
  paper: "#ffffff"
  check-green: "#1e6b45"
typography:
  display:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "40px"
    fontWeight: 400
    lineHeight: 1.15
    letterSpacing: "1px"
  screen-title:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "32px"
    fontWeight: 300
    lineHeight: 1.25
  headline:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "20px"
    fontWeight: 400
    lineHeight: 1.5
  title:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "16px"
    fontWeight: 500
    lineHeight: 1.35
  answer:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.6
  body:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: "26px"
  button:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "16px"
    fontWeight: 500
    letterSpacing: "1px"
  label:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 500
    letterSpacing: "1px"
  meta:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 400
  small:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.4
rounded:
  none: "0px"
  button: "4px"
  circle: "50%"
spacing:
  page-padding: "32px"
components:
  button-primary:
    backgroundColor: "{colors.claret}"
    textColor: "{colors.paper}"
    typography: "{typography.button}"
    rounded: "{rounded.button}"
    padding: "0 30px"
    height: "48px"
  button-primary-disabled:
    backgroundColor: "{colors.card-grey}"
    textColor: "{colors.ink-muted}"
  button-outline:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.claret}"
    rounded: "{rounded.button}"
    padding: "0 20px"
    height: "48px"
  button-outline-pressed:
    backgroundColor: "{colors.claret}"
    textColor: "{colors.paper}"
  button-outline-disabled:
    backgroundColor: "{colors.band-grey}"
    textColor: "{colors.ink-muted}"
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.button}"
    padding: "8px 8px"
    height: "40px"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink-black}"
    rounded: "{rounded.none}"
    padding: "6px 12px"
    height: "40px"
  citation:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.claret}"
    rounded: "{rounded.circle}"
    padding: "0 6px"
    height: "24px"
  citation-active:
    backgroundColor: "{colors.claret}"
    textColor: "{colors.paper}"
  citation-whole-report:
    backgroundColor: "{colors.card-grey}"
    textColor: "{colors.ink}"
  source-number:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.claret}"
    rounded: "{rounded.circle}"
    width: "30px"
    height: "30px"
  tag:
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.none}"
    padding: "0 6px"
    height: "24px"
  edge-tab:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.claret}"
    rounded: "{rounded.button}"
    padding: "10px 4px"
    width: "25px"
  floating-note:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "4px 8px"
  answer-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "24px 28px 24px"
  source-card:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "16px 16px"
  source-card-active:
    backgroundColor: "{colors.claret-wash}"
  switch:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.button}"
    width: "40px"
    height: "24px"
  switch-on:
    backgroundColor: "{colors.claret}"
  nav-tab:
    backgroundColor: "{colors.claret}"
    textColor: "{colors.paper}"
    typography: "{typography.label}"
    padding: "14px 20px"
---

# Design System: Analyst Insights AI

## Overview

**Creative North Star: "The Printed Research Note"**

The screen reads like a page of the firm's published research. Ruled lines and grey bands divide the page, every block is square, and one ink colour marks what a person can act on. A citation is a small numbered circle beside the sentence it supports, like a footnote mark, and the source it points to sits beside the answer.

Nothing on the page is decoration. A line separates two things, a band names a region, and the accent says "this is a control" or "this is the product". The look matches the firm's reference site, so a person who knows that site already knows this one. Pill shapes, rounded boxes and small stacked lines of text in the side bar are rejected.

**Key Characteristics:**
- Square boxes, fields and panels; a small corner on buttons only.
- One accent colour on white paper, with grey bands and 1-pixel rules.
- Flat: one shadow, and only under a small part that floats over the page.
- Uppercase, letter-spaced labels for navigation, headings and buttons.
- Citations as numbered circles, with the source beside the answer.

## Colors

One deep red on white paper, held in place by greys.

### Primary
- **Claret** (#8b1d41): the one accent. Links, the navigation bar, the fill of a primary button, the border and text of an outline button, the 3-pixel top rule of a panel, panel headings, the citation number, the sparkles before a suggested question, the bars of the sound wave, the greeting on the empty chat screen, and the focus ring.
- **Deep Claret** (#6a1532): a link or a filled button under the pointer. Nothing else.
- **Claret Wash** (#f6ecef): the background of the chosen source, of the sentences it supports, and of the open conversation in the classic view. It shows a selection, never a surface. On a page of a report the cited text has a stronger mark, so that the print shows through it: Claret at 26%, with a 1-pixel Claret line under the text.

### Neutral
- **Ink** (#383b3e): body text. Also the full-width band behind a page title, the footer, and the left rule of a notice.
- **Ink Black** (#000000): text that a person types into a field.
- **Muted Ink** (#555555): metadata, counters, placeholders, tags.
- **Rule** (#bbbcbc): the hairline around a quiet box, a citation number and an outline button that is not active, and the rule beside a quoted passage.
- **Strong Rule** (#707070): the border of a field, an open list, a floating note and the number of a whole-report summary. It is darker than Rule so that a control is seen as a control.
- **Band Grey** (#f5f5f5): the header band, the side bar, a notice, a decline, a question in the chat thread, and an outline button that is not active.
- **Card Grey** (#e4e4e4): a filled tile, the hairline of an answer card, a source card and a tag, a row divider, a primary button that is not active, a search hit mark, the number of a whole-report summary.
- **Paper** (#ffffff): the page, every field, every card.

### Status
- **Check Green** (#1e6b45): the value of a check that passed, in "Checks on this turn". It has no other use.

### Named Rules
**The One Ink Rule.** Claret is the only accent. A second accent colour is never added; a new state uses a grey, a rule or a weight. A chart follows it too: the parts of the ratings bar are Claret, Strong Rule, Rule and Ink.

**The Wash Is a Selection Rule.** Claret Wash appears only where the user chose something. It is never the resting background of a card, a band or a page.

## Typography

**Body Font:** Source Sans 3 (with Segoe UI, sans-serif). One family in three weights: regular (400), medium (500) and bold (700). It is self-hosted and has an open licence; the page loads no font from another host.

**Character:** a plain, open sans in the manner of a printed research page. Hierarchy comes from size, capitals and letter spacing, not from a second family.

### Hierarchy
- **Display** (400, 40px, line height 1.15, 1px spacing, uppercase): the page title on the dark band, and the title of the empty chat screen (32px there in a narrow window). One per screen.
- **Screen title** (300, 32px, line height 1.25, Claret, uppercase): the title of every screen under the header, at the left, with the breadcrumb at the right on the same line. The heading of a part is 20px (400) in the same style. The question above an answer in the classic view is the same style at 28px.
- **Headline** (400, 20px, line height 1.5): the greeting above the title of an empty ask screen, the lead sentence under a title, and the reason of a decline.
- **Title** (500, 16px, line height 1.35): the title of a source or of a report in a list (18px in a search hit). The title of a chat thread is the same weight at 20px.
- **Answer** (400, 18px, line height 1.6): the sentences of an answer. Larger than body, because the answer is what the person came for. A line is at most 31em long, about 74 characters.
- **Body** (400, 16px on 26px): everything else that is read.
- **Button** (500, 16px, 1px spacing, uppercase): the primary button. An outline button has the same size and weight in sentence case, with no spacing.
- **Label** (500, 14px, 1px spacing, uppercase): navigation tabs, the rows of the side bar, small headings. A panel heading is the same style in Claret: 16px for the head of the chat panel, 14px for a section of it.
- **Meta** (400, 14px, Muted Ink): dates, pages, counters, the source line.
- **Small** (400, 14px, line height 1.4): a floating note, the pages of a list, the line under the question box. No sentence is smaller than this. At 12px there is only a number, a date or a few words: a citation, a tag, the head of a table, a date in the side bar, the second line of a table cell, and the two tabs at the edge of the window.

### Named Rules
**The Nine Sizes Rule.** Text has one of nine sizes: 12, 14, 16, 18, 20, 24, 28, 32 and 40px. A new part takes one of them, and nothing is under 12px.

**The Medium Is the Emphasis Rule.** Emphasis is medium (500). Bold (700) is for a field label and the head of a table only. Semibold (600) is not loaded and is never used.

**The Capitals Carry Spacing Rule.** Uppercase text always has letter spacing: 1px, and 0.6px in a tag, which is smaller. Text in sentence case has none. The one exception is the brand band of the classic view: 1.6px on the name of the product, and 0.7px on the line under it.

## Layout

One centred column, at most 1284px wide, with 32px of padding at each side. Every screen but the chat stacks full-width bands above the page: an account line (36px), a brand band on Band Grey (93px) with the search field at its right, a Claret menu bar, and a Band Grey strip. The page is one Paper sheet that starts in that strip, and every title, filter row, tab and table starts at the same left edge of it. The chat screen has a side bar instead, on Band Grey (296px, or a 76px rail of icons) and lets the screen scroll beside it. There the thread is a column of at most 720px, and the panel of sources beside it is 384px wide.

A report has its summary and questions on one side and its pages on the other. With the summary hidden, the pages take the larger part of the width. In the full window the pages stand alone on Paper, with 12px and 24px of padding and no frame.

An answer and its sources sit side by side; the panels beside an answer are separated by 28px. Spacing goes in steps of 4px, with 8px and 12px the common small gaps, 16–20px inside a box, and 32px between regions. Three things are off the steps on purpose: the fixed measures of a field and a button, a tag or a citation (6px at its sides), and a margin that lines a button up with the text above it. Boxes of one list keep 12px between them.

The target screen is a laptop. A smaller window changes the layout in steps. By width: at 1200px the chat view gives up padding at its sides; at 900px it becomes one column, with the side bar and the sources over it; and the ask box changes its own grid when its container is narrower than 460px. By height: at 640px the credit tab goes, and at 600px the bars and the question box of the chat view get lower.

A text button is 48px high, an icon button and a side-bar row 44px, and a field 40px. A small button is 32px: a page link in a table or a line of text, the page buttons of a list of conversations, and the buttons that hide the summary of a report or open its full window. A citation number and a tag are 24px, the least for a touch target.

### Named Rules
**The Clear Edge Rule.** Two tabs float at the right edge of the window, and they take no room. So no control and no text stands under them: the chat view keeps 28px free at the right end of its bars, and at the side of its text in a window of 1200px or less.

## Elevation & Depth

The system is flat. Structure comes from 1-pixel rules, 3-pixel accent rules and grey bands, never from a lifted surface. A card does not cast a shadow, and neither does a menu or an open list: each has a Strong Rule border instead.

### Shadow Vocabulary
- **Floating part** (`0 3px 5px -1px rgb(0 0 0 / 20%), 0 6px 10px rgb(0 0 0 / 14%)`, the variable `--aia-float-shadow`): under the view switch and the credit tab at the edge of the window, and under a floating note: the hint of a tag and the note of the microphone. It is the only shadow.
- **Focus halo** (`0 0 0 6px #ffffff`): a ring of Paper outside the focus outline of the ask box and its buttons, so the Claret outline is visible on the dark band as well as on white. It is a contrast aid, not depth.

### Named Rules
**The One Shadow Rule.** There is one shadow, and only a small part that floats over the page and takes no room in it may have it. If a box in the page seems to need a shadow, it needs a border instead.

## Shapes

Square is the default (0px): every box, card, panel, band, tile, field, text area, select, tag and open list. A button has a small corner (4px), and that includes a chip, because a chip is a button. A tab at the edge of the window has the same corner on its left side only, and the track of a switch has it too. A circle (50%) is for three things only: the citation number, the dot of a running step, and the ring of a wait.

Borders do the work that corners do elsewhere. A quiet box has a 1-pixel hairline. A panel that leads its region (the sign-in panel, an answer card) adds a 3-pixel Claret rule on top. A notice, a decline and a quoted passage have a 3-pixel rule on the left.

### Named Rules
**The Square Box Rule.** No box, no note and no text field has a rounded corner. Only a button, a switch and a tab at the edge of the window do, and it is 4px. There is no pill shape anywhere.

## Components

### Buttons
Plain and certain: capitals on a block of colour.
- **Shape:** small corner (4px), 1-pixel Claret border, 48px high.
- **Primary:** Claret fill, Paper text, Button style, padding 0 30px. One per form: Ask, Sign in. The main button of the search screen has the fill in sentence case. "New conversation" in the side bar is a primary button in Label style, 44px high.
- **Outline:** Paper fill, Claret text and border, medium weight, sentence case, padding 0 20px, 40px high beside the fields of a screen. For an option of an answer, to send feedback, to try again. A pressed toggle fills with Claret: a thumb, the scope. The control of a turn whose panel is open fills with Band Grey, because an open panel is no choice. On the dark band, where Claret does not stand out, the pressed scope fills with Paper.
- **Under the pointer:** Band Grey under an outline button, Deep Claret under a filled one.
- **Text:** no border and no fill, Claret, medium weight, underlined at rest or under the pointer. For "open the report", sign out.
- **Small:** a quiet button at 32px, with 14px text and padding 0 8px: a page number, "Full window", "Remove". The open one of two lengths of a summary has a 2-pixel Claret line under it.
- **Quiet:** a step beside the main one, such as Edit, Delete, or the panel of an answer: Claret text in medium weight with no frame, Band Grey under the pointer. A view has one framed main action, and the rest are quiet.
- **Tool:** under an answer, a 40px square with a 20px line icon in Muted Ink and no frame. Under the pointer it is Claret on Band Grey. Its name shows as a hint.
- **Line icons:** every line is 1.8 thick on a grid of 24.
- **Icon:** a 44px square with a 4px corner and no border. Under the pointer it is one step darker than its ground: Card Grey on the side bar, Band Grey on Paper.
- **Not active:** Muted Ink text and the pointer "not allowed". A primary button takes a Card Grey fill and a Strong Rule border, as the Ask button while there is nothing to send. An outline button takes a Band Grey fill and a Rule border. A button that can lose its use while it has the focus, as "Next" on the last page, is `aria-disabled` and not `disabled`: it keeps the focus, and its press does nothing.
- **State, told once:** a toggle whose name stays the same has a pressed state (`aria-pressed`). A toggle whose name changes, as "Read aloud" and "Stop reading", has none: the name is the state, and the fill shows it.
- **Forced palette:** a pressed button and the open screen of the side bar take the colours of the system for a chosen item.
- **Busy:** a 1em ring turns before the text (0.8s, linear). On the Ask button the ring takes the place of the word, so the button keeps its width.
- **Focus:** a 2-pixel Claret outline, 2px away from the edge. On the Claret bar the outline is Paper. A whole part of the screen, as the chat thread or the page itself, shows it only for a user who moves with Tab, not after a click, the key R or a page that just opened.

### Chips
A suggested question is a button that looks like a line of text, with no frame.
- **Style:** two small sparkles in Claret (20px, decoration with no name), then the text. No fill and no border, 4px corner, Ink text in sentence case, left-aligned, padding 8px, at least 40px high. The text wraps; the chip grows. Under the pointer: Claret on Band Grey.
- **Use:** starter questions, up to three follow-ups, and the question of an item of the brief. A chip is never a filter toggle and has no selected state. The follow-ups start off, and the switch "Suggestions" turns them on.

### Cards
- **Answer card:** Paper, a Card Grey hairline, a 3-pixel Claret rule on top, padding 24px 28px. In the chat thread the same content has no frame at all.
- **Source card:** one card for each report: Paper, a Card Grey hairline, padding 16px, 12px below, with the title of the report once. Each cited passage is a row of the card, with a hairline above it and its number in a circle of 30px. When chosen, the row takes a Claret border and the Claret Wash.
- **Tile:** a Card Grey block with 32px of padding and no border, for a short statement with a Claret heading.
- **Search hit:** the frame of a source card, padding 16px 20px, with its title at 18px.
- **Notice and decline:** Band Grey, a 3-pixel Ink rule on the left, no other border.
- **Brief** ("Latest on my names", under the starter questions): no frame. Its heading is a 14px panel heading. Each item is a row under a Card Grey hairline: the date in a column of 96px, then the sentence, and under it the question with no frame and the link to the report.
- Cards are never nested, and no card has a shadow or a rounded corner.

### Inputs
- **Field:** square, 40px high, Paper, a Strong Rule border, padding 6px 12px, Ink Black text. Its label is above it in bold, 14px.
- **Text area and select:** the same border and square corner, padding 8px 12px. The page draws the Claret arrow of a select in a cell of its own, behind a hairline at its left. The text leaves 48px for it.
- **Focus:** the 2-pixel Claret outline. The border does not change colour.
- **Error:** a message under the form in Claret, medium weight. The field keeps its border.
- **Open list** (the company type-ahead): a square Paper box with a Strong Rule border, 4px below the field. In the chat view it stands above the question box, as wide as the box and 8px from it. The row under the pointer and the chosen row are Claret with Paper text.

### Tables and pages
- **Table:** no frame. The head is 14px in sentence case over an Ink line. Every second row is Band Grey, and there is no line between rows. A link in a cell is Claret and underlined, as in the text.
- **Wide table:** it scrolls sideways in its own frame, never with the page. The frame has a name and takes the focus, so the keyboard can scroll it.
- **Page buttons:** "Previous", "Page 2 of 5", "Next" under a list: outline buttons, or small ones in the side bar. A list of one page shows none.

### Navigation
- **Menu bar:** a full-width Claret bar on every screen but the chat. Each entry is Label style in Paper, padding 14px 20px. The open screen is a Paper tab with Claret text.
- **Tabs of a list:** equal cells in one row with a hairline around them, Label style. The open one has a 3-pixel Claret line on top and no line under it. Each name has its count.
- **Breadcrumb:** "Home", a Claret arrow and the screen, 14px capitals, at the right of the title.
- **Chat screen:** a Band Grey side bar. Each row is 44px high, 14px text, with a 22px line icon (1.8px stroke, round caps). It closes to a rail of icons. The open screen is Paper with a Rule hairline and Claret text in medium. The open conversation is Paper with a Strong Rule border and a 3-pixel Claret rule at its left edge.
- **View switch:** a narrow tab at the right edge of the window, at half height, with its text running down the edge. Two joined buttons, Paper with a Claret border; the current view is filled Claret. It takes no room in the layout.
- **Credit tab:** the same narrow tab in the upper right corner, 12px from the top, in 12px capitals. It names the developer. It is no control, so a click goes to what lies under it, and it has no pressed or hover look.

### Ask box (signature)
The place where a question is written. In the classic view it is a square text area (16px text, Strong Rule border, padding 8px 16px) with the primary Ask button beside it. In the chat view it is one square box that holds the text area, the scope control, the counter, the microphone and the Ask button; the text area inside has no border of its own, and the focus outline goes around the whole box. The text area grows with the text, up to 8 lines. The counter shows from 1,600 of 2,000 characters. In a window of 760px or less in height, the box of the chat view is one line with the Ask button beside it. The open list of companies stands above the box, so the Ask button stays free.

### Voice
- **Microphone:** a 48px square outline button with a filled icon, left of the Ask button and beside the topic field. While it listens it fills with Claret and shows a square: it is then the stop button. A browser that cannot listen shows no button and no gap.
- **Sound wave:** while the microphone listens, the placeholder reads "Listening…" and a row of 3-pixel Claret bars moves on the second line of the question box. With text in the box the bars go back to 25%. They are decoration and take no room.
- **Read aloud:** an icon at the foot of an answer and under the summary of a report. It fills with Claret while it reads.

### Citation (signature)
A numbered circle after a sentence: small and pale (24px, a Rule border, a Claret number in medium 12px), because the sentence is what the person reads. Under the pointer the border is Claret and the fill Band Grey. When its source is chosen, it fills with Claret, and the sentences it supports take a Claret Wash background that extends 8px past the text on each side. It is a button: it opens the source, and a second press takes the choice away. It stays on the line of the last word. The number of a source in the panel does the same, and is larger there (30px, a Claret border, 14px), because it leads its row. The number of a source that is the summary of the whole report is grey in both places: Card Grey fill, Strong Rule border, Ink number. No passage of the file stands behind it, so nothing is marked on the page of the report.

### Tag
A small square label, as pale as the citation beside it: 12px capitals with 0.6px spacing, Muted Ink, a Card Grey hairline, padding 0 6px, 24px high. A strong tag has Ink text and border, in medium weight. A tag names a kind of content and is never a control: Claret is for what can be pressed. The firm view has no tag: one line of the answer names it. The hint of a tag says what it means, in a floating note.

### Floating note
A short text over the page, beside the part it explains: Paper, square, a Strong Rule border, the one shadow, Small in Ink, padding 4px 8px. The hint of a tag stands under its line, and the hint that shows by itself has a line of its own, so it covers no text. The note of the microphone stands 6px from its button. A floating note moves nothing on the page.

### Switch
A square switch, for a setting that is on or off: a track of 40px by 24px with a 4px corner and a Strong Rule border, and a square 16px knob. Off: Paper track, Strong Rule knob at the left. On: Claret track and border, Paper knob at the right. Its label stands before it in medium 14px, Muted Ink. The knob moves in 0.12s, and not at all under reduced motion. One class, `aia-switch`, draws it: "Suggestions", "Motion", and "Keys Space and R" in the help.

### Motion
Motion says that something is happening, and nothing else. A new block rises 6px as it fades in (0.5s, ease-out). A wait is a ring that turns (0.8s, linear). The dot of a running step pulses (1.1s). The mark in the side bar wakes once, when the application opens, and turns while an answer is written (1.4s). The bars of the sound wave move while the microphone listens (about 1.1s). A hint fades in under the pointer (0.15s). The page goes to what changed in one step and never glides.

One exception to "nothing else": the large mark of the empty chat screen blinks without end, because the owner of the product asked for it, and the switch "Motion" beside it stops it. The empty chat screen itself comes in one step of 0.2s, with no delay on its parts.

A note that explains something new shows by itself once and then dissolves: the hint under the first tag of an answer after 5s, and the note on speed after 6s, when the person turns the suggestions on.

Under reduced motion every loop stops, and a note goes away at the same time in one step, with no fade.

## Do's and Don'ts

### Do:
- **Do** keep every box, card, panel, field and text area square (0px). Give a button, a switch and a tab at the edge of the window a 4px corner, and nothing else.
- **Do** use Claret (#8b1d41) as the only accent, and the greys for everything else.
- **Do** draw structure with a 1-pixel rule, a 3-pixel accent rule or a grey band.
- **Do** write navigation, button and heading labels in capitals with 1px of letter spacing.
- **Do** use medium (500) for emphasis, and bold (700) for a field label and the head of a table.
- **Do** take every colour, the font, the page width, the button corner and the shadow from the variables in `web/src/styles.css`.
- **Do** keep a text button 48px high, an icon button or a side-bar row 44px, a small button 32px, and nothing that can be pressed under 24px.
- **Do** keep 28px free at the right edge of the chat view, for the tabs that float there.
- **Do** tell a state once: by the name of the control or by `aria-pressed`, never by both.
- **Do** use `aria-disabled` on a button that can lose its use while it has the focus.
- **Do** show focus with the 2-pixel Claret outline, 2px away, on every control.
- **Do** stop every loop and every fade under `prefers-reduced-motion: reduce`.

### Don't:
- **Don't** use a pill shape or a rounded box anywhere. The citation number, the step dot and the wait ring are the only circles.
- **Don't** add a shadow to a card, a menu, a list or a field. The one shadow is for the tabs at the edge of the window and for a floating note.
- **Don't** add a second accent colour, a gradient, or a tinted background at rest. Claret Wash is for a selection.
- **Don't** stack small lines of text in the side bar or its footer. The credit is a tab at the edge of the window, not a line there.
- **Don't** add a label, a hint or a switch to the side bar or the header without a clear need.
- **Don't** let the view switch or the credit tab take room in the layout, and put nothing under them.
- **Don't** make a citation or a tag stronger than the sentence beside it.
- **Don't** use semibold (600), a second font family, or a font from another host.
- **Don't** nest one card inside another.
