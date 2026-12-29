# MediaPilot Design Constitution (`DESIGN.md`)

> Aesthetic Direction: **A24 Independent Film Studio x Frame.io Screening Room x Read.cv Editorial Minimalism**
> Scope: Every web interface, 9:16 cinema preview frame, typographic slate, and motion blueprint across MediaPilot.

---

## 1. Visual Philosophy

MediaPilot is a director's screening room and editorial desk, never a generic SaaS dashboard. Every surface should feel like matte darkroom slate and archival paper stock under controlled tungsten studio light. Secondary controls stay quiet until approached; the script, the timecode, and the 9:16 frame own the room.

---

## 2. Color System (`oklch()` + Exact Hex Tokens)

All surfaces are built on warm cinema obsidian—never cool blue-black (`#0b0d13` is prohibited).

| Token | Hex | `oklch()` | Usage |
| :--- | :--- | :--- | :--- |
| `--mp-canvas` | `#0A0A09` | `oklch(0.145 0.004 85)` | Primary cinema obsidian canvas |
| `--mp-surface` | `#121210` | `oklch(0.182 0.005 85)` | Matte film slate panels, monitor housing |
| `--mp-surface-elevated` | `#181715` | `oklch(0.208 0.006 80)` | Interactive hover surface, active beat row |
| `--mp-hairline` | `rgba(244, 241, 234, 0.10)` | `oklch(0.955 0.011 85 / 0.10)` | 1px architectural dividers |
| `--mp-hairline-strong` | `rgba(244, 241, 234, 0.22)` | `oklch(0.955 0.011 85 / 0.22)` | Hover borders, active framing lines |
| `--mp-ink-primary` | `#F4F1EA` | `oklch(0.955 0.011 85)` | Archival paper ivory primary copy & titles |
| `--mp-ink-secondary` | `#8C887E` | `oklch(0.625 0.014 82)` | Editorial gray captions & secondary prose |
| `--mp-ink-telemetry` | `#56534C` | `oklch(0.440 0.011 80)` | Dim telemetry, inactive step indices |
| `--mp-signal-rec` | `#D9381E` | `oklch(0.568 0.198 31)` | **Single signal accent**: REC dot, active flight segment, primary confirmation dot |

### Accent Discipline
- `#D9381E` (REC Vermilion) is strictly a **camera indicator signal**, never a background flood or gradient.
- Maximum area budget for `#D9381E` on any viewport: **< 2% of pixels**.

---

## 3. Typography System

| Role | Font Stack | Characteristics |
| :--- | :--- | :--- |
| **Display / Title** | `'Instrument Serif', 'Noto Serif SC', Georgia, serif` | High-contrast editorial serif, tight tracking (`-0.02em`), cinema title-card authority |
| **Body / UI** | `'Plus Jakarta Sans', 'Noto Sans SC', -apple-system, sans-serif` | Clean, quiet geometric humanist sans for dialogue & interactive controls |
| **Telemetry / Timecode** | `'JetBrains Mono', ui-monospace, monospace` | Uppercase, tabular numerals (`tabular-nums`), tracked out (`+0.08em`), e.g. `SCENE 01 / 06 · 00:04:12 · 30FPS · -14.0 LUFS` |

---

## 4. Spatial Composition & Grid

- **Breathing Whitespace**: Generous margins and unhurried vertical rhythm; resist cramming metrics into boxed grids.
- **Asymmetric Magazine Columns**: Use numbered editorial rows (`01`, `02`, `03`) separated by 1px architectural hairlines instead of rounded SaaS cards.
- **9:16 Cinema Monitor**:
  - True vertical aspect ratio container framed in matte slate (`#121210`) with 1px hairline bezel.
  - Four ultra-thin corner viewfinder crosshairs (`+`).
  - Top-left monochrome timecode telemetry (`00:12:04 · 30FPS`).
  - Subtle bottom REC indicator dot (`#D9381E`) and frame metadata.
- **Quiet Secondary Controls**: Action buttons remain low-contrast (`--mp-ink-secondary`) at rest and elevate cleanly via `--mp-hairline-strong` on hover or focus.

---

## 5. Anti-AI-Slop Prohibition List (Hard Rejection Rules)

Any PR violating these rules is rejected on sight:

1. **Zero Emojis**: Not a single emoji character anywhere in the UI, labels, buttons, or placeholders. Use custom `1.5px` geometric SVG strokes or ultra-thin `lucide-react` icons exclusively.
2. **Zero Neon Gradients**: No blue-purple, purple-orange, cyan-magenta, or iridescent gradient fills, borders, or text clips.
3. **Zero Glowing Dark-SaaS Cards**: No heavy `box-shadow` halos, frosted glass neon cards, or generic centered 3-column `Inter` pricing/feature boxes.
4. **Zero Blue-Tinted Dark Mode**: Background canvas must stay warm obsidian (`#0A0A09`).
5. **Zero Unreadable Jargon in Sample Scripts**: Spoken video scripts must read like real, candid human speech—never robotic marketing boilerplate.
