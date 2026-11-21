---
name: Deadline Greg
description: The agent that is never late. A native-feeling macOS app where time is the interface.
colors:
  system-blue: "#0071E3"
  capsule-black: "#1D1D1F"
  capsule-black-hover: "#3A3A3F"
  capsule-ink: "#FFFFFF"
  ember: "#F2601E"
  state-green: "#2DBE55"
  state-green-text: "#1D7A37"
  state-red: "#FF3B30"
  state-red-text: "#C4170C"
  state-orange: "#FF9500"
  state-orange-text: "#A84B00"
  glow-blue: "#0A84FF"
  glow-purple: "#9B5CF6"
  glow-pink: "#FF375F"
  glow-orange: "#FF9F0A"
  haze-ground: "#E9EDF3"
  haze-light: "#F8FAFD"
  haze-shade: "#CDD6E4"
  paper: "#FFFFFF"
  material: "rgba(255,255,255,.62)"
  material-strong: "rgba(255,255,255,.84)"
  ink: "#1D1D1F"
  ink-secondary: "#48484D"
  ink-tertiary: "#626268"
  hairline: "rgba(20,24,36,.08)"
  hairline-strong: "rgba(20,24,36,.16)"
  fill: "rgba(118,118,128,.12)"
  fill-hover: "rgba(118,118,128,.2)"
typography:
  display:
    fontFamily: "-apple-system, BlinkMacSystemFont, Inter, system-ui, sans-serif"
    fontSize: "clamp(6rem, 15.5vw, 16rem)"
    fontWeight: 300
    lineHeight: 0.92
    letterSpacing: "-0.04em"
    fontFeature: "tnum"
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, Inter, system-ui, sans-serif"
    fontSize: "clamp(2.6rem, 4.8vw, 4.6rem)"
    fontWeight: 330
    lineHeight: 1.02
    letterSpacing: "-0.04em"
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, Inter, system-ui, sans-serif"
    fontSize: "clamp(1.7rem, 2.6vw, 2.3rem)"
    fontWeight: 400
    lineHeight: 1.1
    letterSpacing: "-0.035em"
  figure:
    fontFamily: "-apple-system, BlinkMacSystemFont, Inter, system-ui, sans-serif"
    fontSize: "2.1rem"
    fontWeight: 330
    lineHeight: 1
    letterSpacing: "-0.04em"
    fontFeature: "tnum"
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, Inter, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.45
  document:
    fontFamily: "-apple-system, BlinkMacSystemFont, Inter, system-ui, sans-serif"
    fontSize: "1.02rem"
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "Geist Mono, SF Mono, ui-monospace, Menlo, monospace"
    fontSize: "0.82rem"
    fontWeight: 500
    lineHeight: 1
    letterSpacing: "0.02em"
rounded:
  cell: "4px"
  control: "10px"
  row: "12px"
  inset: "14px"
  group: "16px"
  option: "18px"
  panel: "24px"
  capsule-card: "26px"
  activity: "32px"
  full: "999px"
spacing:
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "22px"
  xxl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.capsule-black}"
    textColor: "{colors.capsule-ink}"
    rounded: "{rounded.full}"
    padding: "0 20px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.capsule-black-hover}"
  button-primary-large:
    backgroundColor: "{colors.capsule-black}"
    textColor: "{colors.capsule-ink}"
    rounded: "{rounded.full}"
    padding: "0 26px"
    height: "52px"
  button-secondary:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.ink}"
    rounded: "{rounded.full}"
    padding: "0 20px"
    height: "44px"
  button-secondary-hover:
    backgroundColor: "{colors.fill-hover}"
  button-ghost:
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.full}"
    padding: "0 14px"
    height: "44px"
  icon-button:
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.control}"
    size: "34px"
  field:
    backgroundColor: "{colors.material-strong}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "40px"
  row-button:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.ink}"
    rounded: "{rounded.row}"
    padding: "0 12px"
    height: "42px"
  pill-simulated:
    textColor: "{colors.state-orange-text}"
    rounded: "{rounded.full}"
    padding: "0 12px"
    height: "28px"
  chip-fact:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.ink-secondary}"
    rounded: "{rounded.full}"
    padding: "0 12px"
    height: "30px"
  option:
    backgroundColor: "{colors.fill}"
    textColor: "{colors.ink}"
    rounded: "{rounded.option}"
    padding: "14px 16px 14px 22px"
  option-recommended:
    backgroundColor: "{colors.capsule-black}"
    textColor: "{colors.capsule-ink}"
    rounded: "{rounded.option}"
    padding: "14px 16px 14px 22px"
  panel:
    backgroundColor: "{colors.material-strong}"
    rounded: "{rounded.panel}"
    padding: "18px 20px 20px"
  panel-document:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.panel}"
    padding: "18px 20px 20px"
  live-activity:
    backgroundColor: "{colors.paper}"
    rounded: "{rounded.activity}"
    padding: "20px 30px 24px"
---

# Design System: Deadline Greg

## Overview

**Creative North Star: "The Live Activity"**

Deadline Greg reads as a native macOS Tahoe app, not a web dashboard. One screen, one object: a task capsule that becomes a Live Activity card whose countdown is the largest thing on screen. Everything else (stage track, agent swarm, the brief writing itself) hangs off that clock. Time is the interface; the rest is supporting evidence.

The ground is a grainy blue-grey haze with a soft diagonal light band, layered under translucent macOS materials (30px blur, 1.6 saturation) and a few opaque paper cards for the things that matter most: the Live Activity and the brief. Display type is light-weight and tight-tracked; data and section tags speak in mono. System blue is the only UI accent, and the four-color Intelligence gradient appears only while the agent is actually working. Light only: it projects well and is the Apple look the user chose (2026-11-14). No dark scheme.

The system is built to be read from 5 to 15 m on a washed-out projector, so state is always carried by shape and fill as well as hue, figures are tabular, and stage mode scales the whole interface up.

**Key Characteristics:**
- One dominant tabular countdown, 15.5vw, weight 300.
- Translucent sidebar and panels over a grainy haze; opaque paper for the Live Activity and brief.
- Black capsule primary buttons, gray-fill secondary, everything fully rounded or continuously curved (10-32px).
- Intelligence gradient glow only while live: screen edge, Live Activity ring, active stage marker, live track segment, orb.
- Agent and stage state readable in grayscale: circle, square, diamond, dashed, struck through.

## Colors

A cool, near-neutral Apple palette: haze and graphite with one blue accent, system state colors, and a four-hue gradient reserved for work in progress.

### Primary
- **System Blue** (`system-blue`): links, caret, focus rings, selection, and calendar row icons. Never a fill for buttons.
- **Capsule Black** (`capsule-black`, hover `capsule-black-hover`): primary buttons and the recommended quote option. The one heavy mass on the input screen.

### Secondary
- **Ember** (`ember`): working agents only. A breathing circle in the swarm grid.

### Tertiary
- **Intelligence Gradient** (`glow-blue`, `glow-purple`, `glow-pink`, `glow-orange`): conic gradient in that order for the orb, the screen-edge glow, the Live Activity ring, the active stage marker; linear blue-purple-pink for the live track segment. Purple alone tints the Replay pill and the spark icon in the task capsule.

### Neutral
- **Haze Ground** (`haze-ground`, with `haze-light` top-left and `haze-shade` bottom-right): page background under a fractal-noise grain at 0.32 opacity in overlay blend.
- **Paper** (`paper`): the Live Activity card, brief panel, option arrows.
- **Material / Material Strong** (`material`, `material-strong`): translucent sidebar (the lighter one) and panels, capsule, quote, record card, fields, notification (the stronger one). Always paired with backdrop blur.
- **Ink, Secondary, Tertiary** (`ink`, `ink-secondary`, `ink-tertiary`): headings and values; supporting copy; metadata, placeholders, idle stages.
- **Hairline / Hairline Strong** (`hairline`, `hairline-strong`): every border and divider; strong for scrollbars.
- **Fill / Fill Hover** (`fill`, `fill-hover`): Apple's tertiary system fill for secondary buttons, rows, chips, the minutes well, the track trough.

### State
- **Green / Red / Orange** (`state-green`, `state-red`, `state-orange` for fills; the `-text` variants for type): done/on time, failed/late, simulated/unverified/warning. Text always uses the `-text` variant so it holds contrast on light ground.

### Named Rules
**The One Accent Rule.** System blue is the only UI accent. Green, red and orange mean state, never decoration.

**The Live-Only Glow Rule.** The Intelligence gradient appears only while the agent is working (or as the orb, the agent's avatar). Idle and done screens are calm graphite.

**The Tinted-Wash Rule.** Status pills and icon tiles are a 16-18% `color-mix` of the state color over transparent, with the `-text` variant as ink. No solid colored pills.

## Typography

**Display Font:** -apple-system / SF Pro on Apple devices, Inter (optical sizing 14-32) elsewhere
**Body Font:** same stack
**Label/Mono Font:** Geist Mono (with SF Mono, ui-monospace, Menlo)

**Character:** SF Pro's light, tight display cuts carry the clock and headlines; mono gives section tags and per-round labels a console-like precision. Variable weights are used finely (300, 330, 400, 520-560, 600-620).

### Hierarchy
- **Display** (300, clamp(6rem, 15.5vw, 16rem), 0.92, -0.04em, tabular): the countdown. Turns `state-orange-text` in the amber window and `state-red-text` when late.
- **Headline** (330, clamp(2.6rem, 4.8vw, 4.6rem), 1.02, -0.04em, balanced): the single input-state question.
- **Title** (400, clamp(1.7rem, 2.6vw, 2.3rem), 1.1, -0.035em): the quote verdict.
- **Figure** (300-330, 2.1-2.6rem, 1, -0.04em, tabular): durations in quote options and the on-time record number.
- **Body** (400, 1rem, 1.45): interface copy. Lede at 1.15rem in ink-secondary, max 44ch.
- **Document** (400, 1.02rem, 1.6, max 72ch): the brief; h1 1.65rem/600, h2 1.15rem/620, h3 1rem/620.
- **Label** (Geist Mono 500, 0.82rem, 0.02em, sentence case): section tags, swarm round labels (0.85rem), SIM keys (0.66rem).
- **UI weight** (520-620, 0.76-1.05rem): buttons 560, rows 540, stage names 1.05rem (600 when active), track ends 600 1rem.

### Named Rules
**The Tracking Floor Rule.** Negative tracking scales with size and stops at -0.04em: -0.04em only at 2rem and up, -0.02 to -0.035em on 1.15-2rem headings, at most -0.01em at UI sizes. Body is untracked.

**The Tabular Figures Rule.** Every time, count, or estimate uses `font-variant-numeric: tabular-nums`, so the countdown never jitters.

**The Mono-For-Data Rule.** Mono is for section tags, round labels and short codes only. Never for headlines or running copy.

## Layout

A macOS window: a 288px translucent sidebar on the left (sticky, full height, 18/14px padding, 26px between sections) and a main column with a 56px toolbar. The toolbar's sidebar toggle collapses the sidebar to zero for stage mode, which raises the root font size from 16px to 18px so every rem-based size scales up for the big screen.

Content sits in a centered stage up to 1240px with 32px gutters (16px under 860px). Input state centers a single column at 9vh from the top: headline, lede, the 820px task capsule, then the quote card at the same width. Running state stacks the full-width Live Activity above two columns (5fr agents, min 300px; 7fr brief; 16px gap), collapsing to one column under 1000px. Under 860px the sidebar moves below the main content and the task capsule wraps.

Spacing runs on 6 / 8 / 12 / 16 / 22 / 32px, with 10px used for tight inline gaps. Density is relaxed for the projector: controls are 40-52px tall.

## Elevation & Depth

A hybrid: translucent material plus soft, diffuse two-layer shadows. Depth reads first through blur and tone (haze ground, material sidebar, stronger material panels, opaque paper cards), then through shadow. No hard or offset shadows.

### Shadow Vocabulary
- **Rim** (`--rim: inset 0 1px 0 rgba(255,255,255,.95), inset 0 0 0 1px rgba(255,255,255,.45)`): Liquid Glass specular edge, part of both shadows below, so every raised surface catches light on its top edge.
- **Resting** (`box-shadow: 0 1px 2px rgba(20,24,36,.05), 0 10px 30px -6px rgba(31,41,64,.14), var(--rim)`): panels and the quote card.
- **Raised** (`box-shadow: 0 2px 4px rgba(20,24,36,.05), 0 24px 60px -12px rgba(31,41,64,.22), var(--rim)`): the task capsule, the Live Activity, the notification banner.
- **Primary button**: `inset 0 1px 0 rgba(255,255,255,.2), 0 6px 16px -6px rgba(0,0,0,.45)`: the black capsule gets a glass top edge and a short drop.
- **Idle aurora**: the Intelligence conic gradient, blur(56px), 0.32 opacity, an ellipse behind the task capsule rotating every 12s; 0.7 and 2.5s while a quote is being checked. The only gradient on screen when nothing is running.
- **Dot grid**: 1px dots on a 24px grid at 16% ink, radially masked so it fades out from the stage centre.
- **Live ring**: a conic Intelligence gradient 2px outside the Live Activity, plus a 26px blurred copy at 0.6 opacity, rotating once per 4s.
- **Screen-edge glow**: the same gradient masked to a 22px frame around the viewport at 0.5 opacity, breathing every 3.2s.

### Named Rules
**The Material Rule.** Anything translucent gets `backdrop-filter: blur(30px) saturate(1.6)` (1.8 on the notification). Translucency without blur is not allowed.

**The Paper-For-What-Matters Rule.** The Live Activity and the brief sit on opaque paper; everything else is material.

## Shapes

Continuous, generous Apple curves. Radius grows with the object: 4px swarm cells, 10px fields and icon buttons, 12px rows, 14-16px inset groups, 18px quote options, 20px notification, 24px panels, 26px capsule and quote card, 32px Live Activity (26px on mobile). Buttons, pills, chips and track segments are fully round. Borders are 1px hairlines; dashes mean "planned or not yet": idle stage markers, cancelled agents, and the ghost segment for each stage's planned budget on the time track.

## Components

### Buttons
Quiet and tactile, like macOS capsule buttons.
- **Shape:** full capsule (999px), 44px tall; large 52px.
- **Primary:** capsule black with white ink, weight 560. Used for Check time, Start, New task.
- **Hover / Focus:** background shifts one step lighter over 0.2s; press scales to 0.97; focus is a 3px 55% system-blue outline at 2px offset.
- **Secondary:** gray fill, hover to fill-hover. **Ghost:** transparent, ink-secondary, fills on hover.
- **Icon button:** 34px square, 10px radius, transparent until hover.

### Chips
- **Fact chips:** 30px full-round gray fill, ink-secondary, tabular; summary facts on the done state.
- **Status pills:** 28px, weight 600, tinted wash (Simulated in orange, Replay in purple, plain in gray). Honesty labels always render as pills.
- **SIM key:** 0.66rem mono on a 4px-radius tinted wash inside history meta.

### Cards / Containers
- **Corner Style:** 24px panels, 26px quote, 32px Live Activity, 16px record.
- **Background:** material-strong with blur; paper for the brief and Live Activity.
- **Shadow Strategy:** resting for panels, raised for the capsule and Live Activity.
- **Border:** 1px hairline on material surfaces; none on paper cards.
- **Internal Padding:** 18-20px panels, 26-28px quote, 20-30px Live Activity.

### Inputs / Fields
- **Style:** 40px, 10px radius, hairline border, material-strong fill.
- **Focus:** border goes 60% system blue plus a 3px 22% blue halo. The task capsule's focus-within adds a 4px 16% halo on top of its raised shadow.
- **Task capsule:** Spotlight-like 820px bar, 26px radius, purple spark icon, borderless 1.22rem input, a 16px-radius gray minutes well with tabular digits, and the primary button inline.
- **Error:** red text in `state-red-text`, weight 520.

### Navigation
The sidebar is the navigation: brand row (26px orb, 620-weight name, tertiary tagline), then mono-tagged sections. History rows are 12px-radius, fill on hover, with a 22px state disc (green check / red x), an ellipsized title and a single-line tabular meta row separated by middots.

### Live Activity (signature)
Opaque paper card, 32px radius, raised shadow. Head row: orb, task name in ink-secondary, optional Replay pill. Then the display countdown, a centered info line, and the time track: a 10px full-round trough, a light elapsed fill, one rounded segment per stage (graphite when done, blue-purple-pink gradient when live, dashed outline for the planned budget), "Start" and the deadline as 600-weight ends, and the stage list below. While live, the gradient ring rotates and the screen edge breathes.

### Stage Markers
18px circles: dashed outline idle, spinning conic gradient active, solid green with a check done, solid outline with a diagonal strike and struck-through label when skipped. Skipped stages stay visible.

### Agent Swarm
16px cells in rows labelled by mono round names. Queued: hollow 4px-radius square. Working: ember circle, breathing. Done: green square. Failed: red square rotated 45° into a diamond. Cut: dashed at 40% opacity. Unverified: orange outline with a center dot. A legend repeats every shape at 13px.

### Quote Options
18px-radius rows: a large light tabular figure, a label stack, and a 40px round arrow on paper. The recommended option inverts to capsule black.

## Do's and Don'ts

### Do:
- **Do** make the countdown the largest element whenever a run is on screen (clamp(6rem, 15.5vw, 16rem), tabular, weight 300).
- **Do** encode every agent and stage state by shape and fill as well as color: circle for working, square for done, diamond for failed, dashed for cut or planned.
- **Do** keep honesty labels (Simulated, Replay, unverified, late) visible as tinted-wash pills or mono keys.
- **Do** use `-text` state variants for any colored type.
- **Do** pair every translucent surface with blur(30px) saturate(1.6).
- **Do** use mono section tags (0.82rem, 7px square marker) as the section's own heading.
- **Do** test in stage mode (18px root) and from across the room.

### Don't:
- **Don't** show the Intelligence gradient on idle or done screens, except as the orb.
- **Don't** add a second UI accent; blue is the only one.
- **Don't** track tighter than -0.04em, or tighter than -0.01em at body and UI sizes.
- **Don't** hide skipped stages or cancelled agents; they cancel, they don't disappear.
- **Don't** use hard or offset shadows; the only colored light is the Intelligence glow.
- **Don't** set a mono tag above a headline as a kicker; a tag is the section heading, not decoration.
