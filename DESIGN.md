---
version: alpha
colors:
  primary: "#102650"
  compassBlue: "#284f7e"
  bearingAmber: "#d67a22"
  parchment: "#f5f2e9"
  paper: "#fcfbf7"
  night: "#07111f"
  nightSurface: "#0e1b2e"
  ink: "#172238"
  muted: "#667085"
  line: "#d8d5cc"
  success: "#28735a"
  danger: "#a54436"
typography:
  display:
    fontFamily: "Georgia, Cambria, 'Times New Roman', serif"
    lineHeight: "1.02"
  body:
    fontFamily: "Aptos, 'Segoe UI', Arial, sans-serif"
    lineHeight: "1.55"
  utility:
    fontFamily: "'Cascadia Code', 'SFMono-Regular', Consolas, monospace"
    lineHeight: "1.35"
rounded:
  small: "6px"
  medium: "12px"
  large: "22px"
  pill: "999px"
spacing:
  compact: "8px"
  control: "14px"
  section: "72px"
components:
  button: {}
  card: {}
  input: {}
---

## Overview

CareerCompass is a focused career navigation workspace for people turning a CV into a practical next move. Its visual reference is a navigator's drafting desk: precise bearings, marked routes, cream paper, dark-blue ink, and a single amber orientation point. The product surface prioritizes legibility and task confidence; brand expression is strongest in the hero and pointer trail.

The interface must not resemble a neon AI dashboard, a generic green productivity app, or a glassmorphism template. Decorative gradients and motion cannot compete with job information.

## Colors

The runtime CSS variables in `frontend/src/styles.css` are the canonical implementation of these semantic colors. Compass navy owns primary actions and headings. Bearing amber highlights active direction and focus. Parchment and paper distinguish the canvas from work surfaces. Dark mode maps the same roles to night and night-surface without changing semantic hierarchy.

Success and danger colors are reserved for status. Amber is expressive and must not substitute for warnings.

## Typography

Georgia gives headlines and the CareerCompass wordmark the same literary authority as the supplied logo. Aptos or Segoe UI carries dense product text. Cascadia Code is limited to bearings, section markers, counts, and status labels.

Display type is used sparingly. Controls and results stay in the body face for fast scanning.

## Layout

The desktop layout behaves like a navigation chart: a compact route rail anchors a broad working column. Sections are sequential because profile, search, and skill direction form a real workflow. On narrow screens, the route rail becomes a horizontal index and all controls reflow into one column.

Content width is capped at 1320px. Work surfaces use generous internal space while result lists remain compact enough to compare.

## Elevation & Depth

Most separation comes from borders and tonal surfaces. Floating controls use one restrained shadow. Hover elevation is shallow and never changes layout.

## Shapes

Controls use a modest 6px radius, cards use 12px, and brand panels may use 22px. Pills are reserved for status, tags, and the theme toggle. Circular forms reference the compass only where orientation is meaningful.

## Components

Buttons retain their dimensions while busy and expose visible hover, focus, disabled, and pressed states. Inputs use a shared field shell with an accessible clear action. Global scrollbars inherit theme tokens. The CV upload surface supports both file selection and drag-and-drop.

The pointer trail is progressive enhancement: the native pointer stays visible, the ornament ignores input, and the effect is absent for coarse pointers and reduced-motion preferences.

## Do's and Don'ts

- Use amber once per visual cluster to mark direction or focus.
- Keep provider provenance, location, and constraints visible.
- Preserve honest empty and error states.
- Keep dark and light modes structurally identical.
- Do not animate content required for reading or task completion.
- Do not hide scrollbars, focus rings, or the native pointer.
- Do not place decorative elements over controls or job results.
