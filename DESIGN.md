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
  headline:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "20px"
    fontWeight: 400
    lineHeight: 1.5
  title:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "17px"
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
  label:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 500
    letterSpacing: "1px"
  meta:
    fontFamily: "'Source Sans 3', 'Segoe UI', sans-serif"
    fontSize: "14px"
    fontWeight: 400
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
    typography: "{typography.label}"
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
  chip:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.button}"
    padding: "8px 16px"
    height: "44px"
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
    padding: "0 8px"
    height: "30px"
  citation-active:
    backgroundColor: "{colors.claret}"
    textColor: "{colors.paper}"
  tag:
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.none}"
    padding: "2px 8px"
  answer-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "22px 28px 24px"
  source-card:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.none}"
    padding: "14px 18px"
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
- Flat: no shadow, except under a control that floats over the page.
- Uppercase, letter-spaced labels for navigation, headings and buttons.
- Citations as numbered circles, with the source beside the answer.

## Colors

One deep red on white paper, held in place by greys.

### Primary
- **Claret** (#8b1d41): the one accent. Links, the navigation bar, the fill of a primary button, the border and text of an outline button, the 3-pixel top rule of a panel, panel headings, the citation number, and the focus ring.
- **Deep Claret** (#6a1532): a link under the pointer. Nothing else.
- **Claret Wash** (#f6ecef): the background of the chosen source and of the sentences it supports. It shows a selection, never a surface.

### Neutral
- **Ink** (#383b3e): body text. Also the full-width band behind a page title, the footer, and the left rule of a notice.
- **Ink Black** (#000000): text that a person types into a field.
- **Muted Ink** (#555555): metadata, counters, placeholders, tags.
- **Rule** (#bbbcbc): the hairline around a quiet box and beside a quoted passage.
- **Strong Rule** (#707070): the border of a field, a chip and an open list. It is darker than Rule so that a control is seen as a control.
- **Band Grey** (#f5f5f5): the header band, the side bar, a notice, a decline.
- **Card Grey** (#e4e4e4): a filled tile, the hairline of an answer card and of a source card, a row divider, a disabled button, a search hit mark.
- **Paper** (#ffffff): the page, every field, every card.

### Status
- **Check Green** (#1e6b45): the value of a check that passed, in "Checks on this turn". It has no other use.

### Named Rules
**The One Ink Rule.** Claret is the only accent. A second accent colour is never added; a new state uses a grey, a rule or a weight.

**The Wash Is a Selection Rule.** Claret Wash appears only where the user chose something. It is never the resting background of a card, a band or a page.

## Typography

**Body Font:** Source Sans 3 (with Segoe UI, sans-serif). One family in three weights: regular (400), medium (500) and bold (700). It is self-hosted and has an open licence; the page loads no font from another host.

**Character:** a plain, open sans in the manner of a printed research page. Hierarchy comes from size, capitals and letter spacing, not from a second family.

### Hierarchy
- **Display** (400, 40px, line height 1.15, 1px spacing, uppercase): the page title on the dark band. One per screen.
- **Headline** (400, 20px, line height 1.5): the lead sentence under a title, and the reason of a decline.
- **Title** (500, 17px, line height 1.35): the title of a source or of a report in a list (18px in a search hit). The title of a chat thread is the same weight at 20px.
- **Answer** (400, 18px, line height 1.6): the sentences of an answer. Larger than body, because the answer is what the person came for.
- **Body** (400, 16px on 26px): everything else that is read.
- **Label** (500, 14px, 1px spacing, uppercase): navigation tabs, buttons, small headings. A panel heading is the same style in Claret: 16px for the head of the chat panel, 14px for a section of it.
- **Meta** (400, 14px, Muted Ink): dates, pages, counters, the source line.

### Named Rules
**The Medium Is the Emphasis Rule.** Emphasis is medium (500). Bold (700) is for a field label only. Semibold (600) is not loaded and is never used.

**The Capitals Carry Spacing Rule.** Uppercase text always has letter spacing (1px). Text in sentence case never has any.

## Layout

One centred column, at most 1420px wide, with 32px of padding at each side. The classic view stacks three full-width bands above the page: an account line (36px), a brand band on Band Grey (93px) and a Claret navigation bar (60px). The chat view replaces them with a side bar on Band Grey (296px, or a 76px rail of icons) and lets the screen scroll beside it.

An answer and its sources sit side by side; the panels beside an answer are separated by 28px. Spacing is on an even rhythm, with 8px and 12px the common small gaps, 14–20px inside a box, and 32px between regions. Boxes of one list keep 12px between them.

The target screen is a laptop. Two rules handle a narrow space: the chat view changes at a window width of 900px, and the ask box changes its own grid when its container is narrower than 460px. A text button is 48px high, an icon button and a side-bar row 44px, and a field 40px.

## Elevation & Depth

The system is flat. Structure comes from 1-pixel rules, 3-pixel accent rules and grey bands, never from a lifted surface. A card does not cast a shadow, and neither does a menu or an open list: each has a Strong Rule border instead.

### Shadow Vocabulary
- **Floating control** (`0 3px 5px -1px rgb(0 0 0 / 20%), 0 6px 10px rgb(0 0 0 / 14%)`): under the view switch, which floats at the edge of the window over the page. It is the only shadow.
- **Focus halo** (`0 0 0 6px #ffffff`): a ring of Paper outside the focus outline of the ask box and its buttons, so the Claret outline is visible on the dark band as well as on white. It is a contrast aid, not depth.

### Named Rules
**The One Floating Control Rule.** Only a control that floats over the page may have a shadow. If a second shadow seems needed, the element should be a bordered box in the page instead.

## Shapes

Square is the default (0px): every box, card, panel, band, tile, field, text area, select, tag and open list. A button has a small corner (4px), and that includes a chip, because a chip is a button. A circle (50%) is for three things only: the citation number, the dot of a running step, and the ring of a wait.

Borders do the work that corners do elsewhere. A quiet box has a 1-pixel hairline. A panel that leads its region (the sign-in panel, an answer card) adds a 3-pixel Claret rule on top. A notice, a decline and a quoted passage have a 3-pixel rule on the left.

### Named Rules
**The Square Box Rule.** No box and no text field has a rounded corner. Only a button does, and it is 4px. There is no pill shape anywhere.

## Components

### Buttons
Plain and certain: capitals on a block of colour.
- **Shape:** small corner (4px), 1-pixel Claret border, 48px high.
- **Primary:** Claret fill, Paper text, Label style, padding 0 30px. One per form: Ask, Sign in.
- **Outline:** Paper fill, Claret text and border, medium weight, sentence case, padding 0 20px. For an option of an answer, feedback, a second action. A pressed toggle fills with Claret, in every place: the control of a turn, a thumb, the scope.
- **Under the pointer:** Band Grey under an outline button, Deep Claret under a filled one, a Claret border on a chip.
- **Text:** no border and no fill, Claret, medium weight, underlined at rest or under the pointer. For "open the report", sign out.
- **Icon:** a 44px square with a 4px corner and no border; Card Grey under the pointer.
- **Disabled:** Card Grey fill, Strong Rule border, Muted Ink text. The Ask button looks so while there is nothing to send.
- **Busy:** a 1em ring turns before the text (0.8s, linear). On the Ask button the ring takes the place of the word, so the button keeps its width.
- **Focus:** a 2-pixel Claret outline, 2px away from the edge. On the Claret bar the outline is Paper.

### Chips
A suggested question is a button that looks like a line of text in a box.
- **Style:** Paper fill, Strong Rule border, 4px corner, Ink text in sentence case, left-aligned, padding 8px 16px, at least 48px high, at most 320px wide on the empty chat screen. The text wraps; the chip grows.
- **Use:** starter questions and up to three follow-ups. A chip is never a filter toggle and has no selected state.

### Cards
- **Answer card:** Paper, a Card Grey hairline, a 3-pixel Claret rule on top, padding 22px 28px 24px. In the chat thread the same content has no frame at all.
- **Source card:** one card for each report: Paper, a Card Grey hairline, padding 14px 18px, 12px below, with the title of the report once. Each cited passage is a row of the card, with a hairline above it and its number in a citation circle. When chosen, the row takes a Claret border and the Claret Wash.
- **Tile:** a Card Grey block with 30px of padding and no border, for a short statement with a Claret heading.
- **Notice and decline:** Band Grey, a 3-pixel Ink rule on the left, no other border.
- Cards are never nested, and no card has a shadow or a rounded corner.

### Inputs
- **Field:** square, 40px high, Paper, a Strong Rule border, padding 6px 12px, Ink Black text. Its label is above it in bold 15px.
- **Text area and select:** the same border and square corner, padding 8px 12px.
- **Focus:** the 2-pixel Claret outline. The border does not change colour.
- **Error:** a message under the form in Claret, medium weight. The field keeps its border.
- **Open list** (the company type-ahead): a square Paper box with a Strong Rule border, 4px below the field. The row under the pointer and the chosen row are Claret with Paper text.

### Navigation
- **Classic view:** a full-width Claret bar. Each tab is Label style in Paper, padding 14px 20px. The current tab and a tab under the pointer are underlined, 6px below the text. Nothing else marks them.
- **Chat view:** a Band Grey side bar. Each row is 44px high, 14px text, with a 22px line icon (1.8px stroke, round caps). It closes to a rail of icons. The open conversation has a 3-pixel Claret rule at its left edge.
- **View switch:** a narrow tab at the right edge of the window, at half height, with its text running down the edge. Two joined buttons, Paper with a Claret border; the current view is filled Claret. It takes no room in the layout.

### Ask box (signature)
The place where a question is written. In the classic view it is a square text area (17px text, Strong Rule border, padding 10px 14px) with the primary Ask button beside it and a character counter below. In the chat view it is one square box that holds the text area, the scope control, the counter and the Ask button; the text area inside has no border of its own, and the focus outline goes around the whole box. The text area grows with the text, up to 8 lines. The counter shows from 1,600 characters. The open list of companies stands above the box, so the Ask button stays free.

### Citation (signature)
A numbered circle after a sentence: 30px across, Paper with a Claret border and a Claret number in medium 14px. When its source is chosen, it fills with Claret, and the sentences it supports take a Claret Wash background that extends 8px past the text on each side. It is a button: it opens the source, and a second press takes the choice away. It stays on the line of the last word. The number of a source in the panel has the same look and does the same.

### Tag
A small square label: 12px capitals with 1px spacing, Muted Ink, a Rule hairline, padding 2px 8px. A strong tag has Ink text and border, in medium weight. A tag names a kind of content and is never a control: Claret is for what can be pressed. The firm view has no tag: one line of the answer names it.

### Switch
A square switch, for a setting that is on or off: a track of 40px by 24px with a 4px corner and a Strong Rule border, and a square 16px knob. Off: Paper track, Strong Rule knob at the left. On: Claret track and border, Paper knob at the right. Its label stands before it in medium 14px, Muted Ink. The knob moves in 0.12s, and not at all under reduced motion. One class, `aia-switch`, draws it: "Suggestions" and "Motion".

### Motion
Motion says that something is happening, and nothing else. A new block rises 6px as it fades in (0.5s, ease-out). A wait is a ring that turns (0.8s, linear). The dot of a running step pulses (1.1s). The mark of the chat view wakes when a screen opens and turns while an answer is written (1.4s). Every one of them stops when the system asks for reduced motion. One exception to "nothing else": the large mark of the empty chat screen blinks without end, because the owner of the product asked for it, and the switch "Motion" beside it stops it. The empty chat screen itself comes in one step of 0.2s, with no delay on its parts.

## Do's and Don'ts

### Do:
- **Do** keep every box, card, panel, field and text area square (0px). Give a button, and only a button, a 4px corner.
- **Do** use Claret (#8b1d41) as the only accent, and the greys for everything else.
- **Do** draw structure with a 1-pixel rule, a 3-pixel accent rule or a grey band.
- **Do** write navigation, button and heading labels in capitals with 1px of letter spacing.
- **Do** use medium (500) for emphasis and bold (700) for a field label.
- **Do** take every colour, the font, the page width and the button corner from the variables in `web/src/styles.css`.
- **Do** keep a text button 48px high, and an icon button or a side-bar row 44px.
- **Do** show focus with the 2-pixel Claret outline, 2px away, on every control.
- **Do** stop every animation under `prefers-reduced-motion: reduce`.

### Don't:
- **Don't** use a pill shape or a rounded box anywhere. The citation number, the step dot and the wait ring are the only circles.
- **Don't** add a shadow to a card, a menu, a list or a field. The floating view switch has the only one.
- **Don't** add a second accent colour, a gradient, or a tinted background at rest. Claret Wash is for a selection.
- **Don't** stack small lines of text in the side bar or its footer. The footer credit is one small line.
- **Don't** add a label, a hint or a switch to the side bar or the header without a clear need.
- **Don't** let the view switch take room in the layout. It floats at the edge of the window.
- **Don't** use semibold (600), a second font family, or a font from another host.
- **Don't** nest one card inside another.
