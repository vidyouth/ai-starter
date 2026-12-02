# DESIGN: AI Ops Copilot (HackForge starter)

Status: APPROVED 2026-12-02. Inputs: `docs/PROBLEM.md`, `docs/ARCHITECTURE.md` (screens, §3 demo flow, §7 agent), `docs/API.md` (event and payload shapes), `frontend/design/` (Stitch export + screenshot). Preview: `frontend/design/preview.html`.

## 1. Direction

**A control-room screen, not a SaaS dashboard.** The look follows the high-performance HMI practice plant engineers already work with (ISA-101): painted-enclosure greys, quiet when the line is normal, and colour only when something is abnormal, so an alarm is the brightest thing on the screen. The one other source of light is the copilot: its lime accent marks everything the agent did, cited or checked, and nothing else. Type is a single grotesque with a width axis (narrow, nameplate-like numerals for readings, normal width for prose) plus a mono face used only for literal identifiers you could type into a query.

**The one memorable element: the agent run drawn as a Sequential Function Chart.** SFC (IEC 61131-3 / Grafcet) is the notation PLC engineers use to program this exact line. The agent graph already is one: steps, transition conditions, a parallel branch (search and query run concurrently), and a jump back when the critic rejects a draft. The timeline draws it that way, lit step by step as SSE events arrive, with a logic-analyzer trace column on the right that shows each step's timing on one shared axis. The critic catching a wrong number and the rail jumping back to Plan is the demo's wow moment, and here it is visible as a shape, not a log line.

## 2. Tokens

### 2.1 Colour (dark only; the spec has no light theme)

| Token | Hex | Use |
|---|---|---|
| `base` | `#1C2023` | App background (anthracite enclosure) |
| `panel` | `#24292D` | Sidebar, panels, copilot column |
| `raised` | `#2D3337` | Hover rows, popovers, menus, user message |
| `well` | `#16191B` | Recessed displays: agent timeline, inputs, code/SQL |
| `border` | `#363C41` | Panel edges, dividers, grid lines (decorative, not the only cue) |
| `control` | `#6A747B` | Input/checkbox/button outlines (≥3:1 non-text on panel) |
| `text` | `#E9ECEE` | Primary text, values |
| `text-2` | `#B6BEC4` | Secondary text, labels |
| `muted` | `#98A2A8` | Timestamps, axis labels, resolved rows (≥4.9:1 on every surface) |
| `accent` | `#B4E34E` | **Agent only**: lit timeline steps, cited-evidence rings, ref letters, focus ring, primary button. Comes from `branding.accent` |
| `on-accent` | `#16191B` | Text on accent fill (11.8:1) |
| `accent-wash` | `#B4E34E` at 12% | Background of agent-lit areas |
| `danger` | `#F7786E` | Critical alarm, critic fail, errors |
| `warn` | `#F2A33A` | High alarm, KPI moving the wrong way, medium confidence |
| `info` | `#6AAEE8` | Medium alarm, neutral notices ("replaying recorded run") |
| `success` | `#4CC790` | Completed operations and connection state only: upload ready, eval case passed, Realtime "Live" dot |

WCAG contrast, measured (text on base / panel / raised / well):

| Ink | base | panel | raised | well |
|---|---|---|---|---|
| text | 13.8 | 12.4 | 10.8 | 14.9 |
| text-2 | 8.7 | 7.8 | 6.8 | 9.4 |
| muted | 6.3 | 5.6 | 4.9 | 6.8 |
| accent | 11.0 | 9.8 | 8.6 | 11.8 |
| danger | 6.1 | 5.5 | 4.8 | 6.6 |
| warn | 7.9 | 7.1 | 6.1 | 8.5 |
| info | 6.9 | 6.2 | 5.4 | 7.4 |
| success | 7.7 | 6.9 | 6.0 | 8.3 |

Rules:
- **Normal is grey.** Running machines, resolved incidents and KPIs moving the right way get no colour. No green "Healthy" badges.
- **Status colours never appear without a shape and a word** (see alarm glyphs, §4.4).
- **Accent is never a status.** "Verified" is lime because the agent verified it; an eval case "passed" is `success` because a test passed.
- **Swappable accent.** `--primary` is set at runtime from `/api/domain` `branding.accent`; `on-accent` is chosen by luminance. The manufacturing pack's `domain.yaml` should set `accent: "#B4E34E"` (ARCHITECTURE §6 shows `#22d3ee` as an example; that is pack content, so changing it is not an architecture change). `SWAP_DOMAIN.md` gets one rule: a new accent must clear 4.5:1 on `panel` and must not be within 15 ΔE of a chart slot.

### 2.2 Chart palette (categorical, fixed order, never cycled)

| Slot | Hex | Name |
|---|---|---|
| c1 | `#4A94DB` | Steel blue (default single series) |
| c2 | `#B39A37` | Ochre |
| c3 | `#BA5DB3` | Orchid |
| c4 | `#32B08D` | Teal |
| c5 | `#7C63D6` | Violet |
| c6 | `#42ABC2` | Cyan |

Validated with the dataviz validator against `panel #24292D`, dark mode: lightness band PASS (all in L 0.48-0.70), chroma floor PASS, adjacent CVD separation PASS (worst ΔE 10.2 deutan), normal-vision floor PASS (worst ΔE 20.5), contrast vs surface PASS (all ≥3:1). Hues deliberately skip red, amber and lime so a series never reads as an alarm or as agent output. Alarm threshold lines use `danger` dashed with a text label; a 7th series folds into "Other".

### 2.3 Typography

| Role | Family | Notes |
|---|---|---|
| UI, prose, numerals | **Archivo** (variable: `wght` 100-900, `wdth` 62-125) | Google Fonts / `@fontsource-variable/archivo`. Body at `wdth 100`; readings and KPI values at `wdth 78`, narrow like an equipment nameplate. Always `font-variant-numeric: tabular-nums` on data. |
| Identifiers only | **IBM Plex Mono** 400/500 | Machine ids (`CAP-301`), record ids (`INC-1057`), refs (`S2`, `K1`), query names, tool args. Never for labels, axes or timestamps. |

Type scale (px / line-height / weight). Sentence case everywhere, no all-caps, no tracked-out eyebrows.

| Token | Size | LH | Weight | Use |
|---|---|---|---|---|
| `kpi` | 34 | 36 | 600, wdth 78, tracking -0.01em | KPI values |
| `title-lg` | 20 | 26 | 600 | Page title |
| `title` | 15 | 20 | 600 | Panel titles |
| `body` | 14 | 21 | 400 | Answer prose, descriptions (max 68ch) |
| `data` | 13 | 18 | 400/500 | Table rows, feed rows, timeline step names |
| `caption` | 12 | 16 | 400 | Axis labels, timestamps, helper text |
| `mono` | 12.5 | 16 | 400/500 | Identifiers |

### 2.4 Spacing, radius, elevation

- **Spacing** (4 px base): 4, 8, 12, 16, 24, 32, 48. Panel padding 16 (20 on the KPI strip); gap between panels 16; page gutter 24 at ≥1280, 16 below.
- **Radius by hierarchy:** chips and badges 2; buttons, inputs, menu items 4; panels and the timeline well 6; sheets and dialogs 8; status dots only are round.
- **Elevation:** panels are flat (surface step + 1 px `border`). Only floating things cast a shadow: popover/menu/toast `0 8px 24px rgb(0 0 0 / .45)` + 1 px `border`. Wells are recessed: `inset 0 1px 0 rgb(0 0 0 / .35)`.

### 2.5 Motion

| Token | Value | Use |
|---|---|---|
| `state` | 120 ms ease-out | Hover, press, toggles |
| `panel` | 180 ms `cubic-bezier(.2,0,0,1)` | Sheet/drawer/popover enter |
| `tween` | 400 ms ease-out | KPI value change on a Realtime update |
| `rail` | 220 ms `cubic-bezier(.3,0,.2,1)` | Timeline rail lighting into the next step |

- **The single orchestrated moment:** as SSE events arrive, the lit segment of the timeline rail travels down to the next step, the step box lights, and its trace bar grows in real time. On a critic fail the jump arrow draws back up to Plan. Nothing else on screen animates by itself.
- **Motion that answers an action or a data change:** KPI number tween plus a 1.2 s highlight on the changed cell (a `raised` background fading out, never accent); a new feed row slides in 8 px. Toasts slide in from the bottom-right.
- **No** entrance animations on load, no hover lift on cards, no pulsing dots. The "Live" dot is static.
- **`prefers-reduced-motion: reduce`:** no rail travel (steps switch state instantly), no tweens (values swap), no slides (opacity only, 80 ms). The changed KPI cell shows "Updated 14:32:08" text instead of a flash.

### 2.6 Icons

lucide-react, 16 px (20 in the sidebar), 1.5 stroke, `text-2` by default. Nav: `LayoutDashboard`, `FileText`, `FlaskConical`, `History`. Copilot: `Square` (step), `ArrowUp` (send), `CornerLeftUp` (critic jump), `BookOpen` (source chip), `Database` (record chip), `Sigma` (stat chip), `CircleCheck` / `CircleX` (verified / mismatch). Domain icon comes from `branding.icon`.

## 3. Screens

Routes from ARCHITECTURE §5: Dashboard (with copilot panel), Documents, Evals, Run (detail). Every screen has skeleton, empty and error states. Skeletons are `raised` blocks shaped like the final content, with no shimmer animation (reduced-motion safe by default).

### 3.0 Build rules (from approval, 2026-12-02)

- **Independent scroll regions.** The app shell is `h-dvh` with `overflow-hidden`. The main column and the copilot panel each scroll on their own (`min-h-0 overflow-y-auto` on each). The sidebar, top bar and copilot header and input stay fixed. The preview's page-level scroll at 390 px is the only exception: below 1024 px the copilot becomes a `Sheet` with its own scroll.
- **One pattern set for every page.** Documents, Evals and Run history use the same tokens and layout as the dashboard: the same shell and top bar (title + subtitle, status on the right), `panel` surfaces with a 1 px `border`, `ph` panel headers (title left, caption right), the §4.3 table rules, sentence-case labels, and the same skeleton, empty and error treatments. No page introduces its own colours, radii or type sizes. Page content scrolls in the main column with the copilot panel still available (as a `Sheet` on pages where the column is hidden).

### 3.1 Dashboard + copilot (1440 px)

```
┌─────────────┬────────────────────────────────────────────────┬────────────────────────────────┐
│ ◧ LineSight │ Overview                  ● Live  as of 14:32:08 │ Copilot        claude-sonnet-5-5│
│   Copilot   │ Ops copilot for plant engineers                │────────────────────────────────│
│─────────────│────────────────────────────────────────────────│           ┌──────────────────┐ │
│ ▌Dashboard  │ Open incidents │ MTTR (30d)    │ Top failing     │           │ Why does line 3… │ │
│  Documents  │ 3      ▲ +1    │ 38.4 min ▼2.1 │ CAP-301 14 inc. │           └──────────────────┘ │
│  Evals      │ ╱╲__╱‾         │ ‾‾╲__         │ __╱‾╱           │ ╭ well ───────────────────────╮│
│  Run history│────────────────────────────────┬───────────────│ │ Agent run 9.1 s    0s ··· 9s ││
│             │ Downtime by machine (7d)       │ Incidents     │ │ ■ Plan             ▬         ││
│             │ CAP-301 ██████████████ 412 ◌   │ 14:31 ◆ INC-… │ │ ┿ plan ready                 ││
│             │ CNV-301 ██████ 188             │ 14:12 ○ INC-… │ │ ═╤════════                   ││
│             │ FIL-301 █████ 141              │ 13:58 ▲ INC-… │ │  ■ Search manuals   ▬        ││
│             │ …                              │ …             │ │  │■ Query records   ▬        ││
│             │────────────────────────────────│               │ │ ═╧════════                   ││
│             │ Capper vibration, CAP-301 (24h)│               │ │ ■ Compute stats     ·        ││
│             │ ‿‿‿‿‿‿‿‿‿‿‿‿__/‾╱  - - alarm 7.1│               │ │ ┿ evidence ok                ││
│             │                                │               │ │ ■ Draft v1          ▬▬▬      ││
│─────────────│                                │               │ │ ■ Check numbers  4/5 ✕       ││
│ Gemini   ok │                                │               │ │ ┿ 62.6% unsupported ↰ Plan   ││
│ DB 12 ms    │                                │               │ │ …iteration 2…                ││
│ Demo replay │                                │               │ ╰─────────────────────────────╯│
│             │                                │               │ Answer (markdown + S/R/K chips) │
│             │                                │               │ Confidence ▕░░░░░▒▒▒▓▓│▓▏High 0.78│
│             │                                │               │ Sources: S2 S3 · Records: …    │
│             │                                │               │ [Ask about the line…      ][↑] │
└─────────────┴────────────────────────────────┴───────────────┴────────────────────────────────┘
  216 px          main (flex)                                      400 px
```

- Grid: sidebar 216 · main flex · copilot 400 (at 1280-1439 the copilot is 360; below 1024 it becomes a right `Sheet` opened by an "Ask copilot" button in the top bar).
- Main: KPI strip (one panel, cells divided by 1 px rules, not separate cards) → 7/5 grid: two charts stacked left, live incident feed right.
- Top bar: page title + `branding.tagline`; right side: Realtime status ("Live" / "Reconnecting…" / "Offline, showing last data") and "as of" time of the last update. No plant picker, bell or avatar (no auth, single site).
- Sidebar footer replaces the reference's user card with system status from `/health`: provider and model, DB latency, domain id, demo-replay badge when `demo_mode`.
- **shadcn/ui:** `Sidebar`, `Button`, `Badge`, `Card` (panels only), `Separator`, `Tooltip`, `Popover` (confidence, chips), `HoverCard` (S/R/K chips), `Sheet` (source/record drawer, mobile copilot), `ScrollArea` (feed, copilot), `Textarea`, `Skeleton`, `Collapsible` (archived draft, iteration 1 after run), `Sonner` (toasts), `Chart` (Recharts wrapper).
- **Loading:** KPI cells and charts show shaped skeletons; feed shows 5 skeleton rows; copilot shows suggested questions immediately (from `/api/domain`).
- **Empty:** KPIs "No data yet. Run the seed script: `uv run python -m app.cli seed`." Feed "No incidents in the last 24 h." Copilot (no run yet): one line "Ask about incidents, machines or manuals." plus the 3 suggested questions as buttons.
- **Error:** KPI/chart panel shows inline "Couldn't load KPIs: database unavailable." + `Retry`, keeping the last good values greyed if present. Realtime drop: top-bar status turns `warn` "Reconnecting…", data stays. Stream error: inline under the timeline in `danger`, with the step that failed marked and `Retry` when `retryable`.

### 3.2 Dashboard at 390 px

```
┌──────────────────────────────┐
│ ☰  Overview      ● Live  [Ask]│
│──────────────────────────────│
│ Open incidents      3   ▲ +1 │
│ MTTR (30d)    38.4 min  ▼2.1 │
│ Top failing   CAP-301  14    │
│──────────────────────────────│
│ Downtime by machine (7d)     │
│ ██████████ CAP-301 412       │
│ …                            │
│──────────────────────────────│
│ Capper vibration (24h)       │
│──────────────────────────────│
│ Incidents (live)             │
│ 14:31 ◆ INC-1057  CAP-301    │
│ …                            │
└──────────────────────────────┘
 [Ask] opens the copilot as a full-height Sheet;
 the timeline drops the trace column, rails stay.
```

KPI strip becomes rows (label left, value right), sparklines hidden. Sidebar becomes a `Sheet` from ☰.

### 3.3 Documents

```
┌ Documents ──────────────────────────────────────── [Upload manuals] ┐
│ ┌ drop zone (dashed control border, well) ────────────────────────┐ │
│ │ Drop PDF, Markdown or text files here, up to 5 files, 10 MB each │ │
│ └──────────────────────────────────────────────────────────────────┘ │
│ Title                     Source  Pages  Chunks  Status      Added   │
│ CT-200 Capper Manual      Seed    6      48      Ready       Dec 2  ⋯│
│ Line 3 Troubleshooting    Upload  4      —       ◐ Processing  now  ⋯│
│ scan_0042.pdf             Upload  —      —       ✕ No text found  ⋯ │
└──────────────────────────────────────────────────────────────────────┘
  Row click → Sheet with chunk viewer (heading path, page, content).
```
- **shadcn/ui:** `Table`, `Button`, `Badge`, `DropdownMenu` (row actions), `AlertDialog` (delete), `Sheet` (chunks), `Progress` (upload).
- **Loading:** 4 skeleton rows. **Empty:** drop zone fills the panel: "No manuals yet. Upload one and the copilot can answer from it right away." **Error:** per-file rejections listed under the drop zone with the reason in plain words ("scan_0042.pdf has no extractable text. Scanned PDFs need OCR first."); list fetch error shows inline retry.
- Status uses shape + word: Ready (no colour, it's normal), Processing (spinner glyph, `info`), Failed (`danger` ✕ + reason).

### 3.4 Evals

```
┌ Evals ───────────────────────────────── 24 cases · golden v3f2a  [Run evals] ┐
│ Pass rate            Critic on  ████████████████████░░ 92%                   │
│                      Critic off ███████████████░░░░░░░ 71%                   │
│ ┌ Metric ─────────── on ── off ┐  ┌ Run progress ───────────────────────────┐│
│ │ Numeric accuracy   0.94  0.71│  │ ▮▮▮▮▮▮▮▮▮▮▮▮▮▮▯▯▯▯▯▯▯▯▯▯ 14/24 running     ││
│ │ Groundedness       0.97  0.78│  └─────────────────────────────────────────┘│
│ │ Citation hit       0.92  0.92│                                             │
│ │ Tool choice        1.00  1.00│                                             │
│ │ Refusal correct    1.00  1.00│                                             │
│ └──────────────────────────────┘                                             │
│ Case               Tags        On   Off  Confidence  Latency                 │
│ line3-stoppages    multi-tool  ✓    ✕    0.78        9.1 s   → opens Run     │
└──────────────────────────────────────────────────────────────────────────────┘
```
- Headline is the critic on vs off comparison: two horizontal bars (c1 and c2), direct-labelled, shared 0-100 axis.
- **shadcn/ui:** `Button`, `Table`, `Progress`, `Badge`, `Tabs` (variant), `Chart`.
- **Loading:** skeleton bars and rows. **Empty:** "No eval runs yet. Run the 24 golden cases to score the agent." + `Run evals`. **Error:** run `failed` shows its `error` inline; 409 shows "An eval batch is already running." as a toast and focuses the progress panel.

### 3.5 Run detail (`/runs/:id`)

Full-width replay of one `RunDetail`: the same SFC timeline at full width (trace column widens to 40%), each step expandable to its args, result preview (rows table, chunks with similarity), and the final answer with confidence. Run history list: `Table` of `RunSummary` with question, band, verdict, iterations, latency. **Empty:** "No runs yet. Ask the copilot a question on the dashboard." **Error/404:** "This run doesn't exist or was deleted." + link to history.

## 4. Component rules

### 4.1 KPI strip
- One panel, N cells (N from `domain.kpis`, 3-5), divided by 1 px `border` rules.
- Cell: label (`data`, `text-2`) → value (`kpi`, `text`, narrow width) + unit (`body`, `muted`) → delta and sparkline row.
- Delta: `▲ +1 vs 24 h`. Colour only when it moves the worse way per `better` (`warn` + up/down triangle). The better way or flat: `muted`. Never green.
- `display: label` KPIs (top failing machine) show the label in Plex Mono at `kpi` size × 0.8, value as a caption ("14 incidents, 30 d").
- Sparkline: 48 points, 1.5 px `muted` line, last point a 4 px dot; no axes. Hidden below 640 px.
- Realtime update: number tween + changed-cell highlight (§2.5).

### 4.2 Charts (Recharts via shadcn `Chart`)
- Form: downtime by machine → horizontal bars sorted descending (ids are long labels). Signal trend → line, 2 px, with the alarm limit as a `danger` dashed reference line labelled "Alarm 7.1 mm/s".
- Single series uses c1 and needs no legend (the title names it). ≥2 series: legend always, ≤4 also direct-labelled.
- Bars: 4 px rounded data end, square at the baseline, 2 px surface gap between bars. Grid: horizontal only, `border` colour; axes `caption` `muted`.
- Values in text inks, never in the series colour.
- Hover: per-bar tooltip; crosshair + tooltip on lines. Tooltip is a `raised` popover with the full value and unit. Every chart has a "View as table" toggle.
- **Evidence ring:** when the latest copilot answer cites an entity shown in a chart (via `data_refs` / `stats.groups`), that mark gets a 2 px `accent` ring and a caption "Cited in answer". This is how the agent's light reaches the dashboard.

### 4.3 Tables
- Row height 36 (dense 32), `data` size, tabular numerals right-aligned, identifiers in mono left-aligned.
- Header: `caption`, `text-2`, sentence case, sticky. Row hover `raised`. No zebra striping.

### 4.4 Live event feed
- Row, two lines: time (`caption`, tabular) and alarm glyph on the left; line 1 incident id + machine id (mono) with status right-aligned ("Open" / "Resolved"); line 2 failure description, with downtime right-aligned for resolved rows ("18 min down").
- **Alarm glyphs (shape + colour + word):** Critical ◆ `danger`, High ▲ `warn`, Medium ● `info`, Low ○ `muted`. Severity word is visible text (or `sr-only` below 640 px).
- Resolved rows are fully `muted` and show downtime ("18 min"). Open rows are `text`.
- New row: slides in 8 px + toast "New incident INC-1058 on CAP-301" with a "Ask copilot" action that pre-fills the question.
- Max 50 rows in a `ScrollArea`; "Paused while you scroll" pill when the user scrolls away from the top.

### 4.5 Chat + agent timeline (the memorable element)
Lives in a `well` (recessed, radius 6) inside the copilot run block. Two columns: the SFC (flex) and a trace column (88 px, hidden below a 640 px viewport, where the copilot is a full-width sheet).

**SFC grammar → SSE events**

| SFC element | Drawn as | Driven by |
|---|---|---|
| Step | 10 px square on the rail + step name (`data`) + detail line (`caption`) | `node_start` / `node_end`, `tool_call` / `tool_result` |
| Initial step (Plan, iteration 1) | Double-bordered square, per SFC convention | first `node_start(plan)` |
| Transition | 12 px horizontal bar across the rail + condition text (`caption`) | gate pass, critic verdict |
| Parallel branch | Double horizontal line opening and closing a second rail; concurrent steps sit on separate rails | steps with no `depends_on` between them in `plan` |
| Jump | `CornerLeftUp` arrow + "back to Plan" in `danger`, the rail segment above drawn dashed | `critic.action = replan`, `draft_reset` |
| Iteration | Thin divider "Iteration 2" (`caption`, `muted`) | `node_start(plan, iteration>1)` |

**Step states:** pending = hollow square, `control` outline, rail dashed `border`. Active = solid `accent` square with a 3 px `accent-wash` ring; rail above it lit `accent`. Done = solid `accent` at 60% opacity, rail lit. Failed (critic fail or tool error) = `danger` square with a 1 px cut, detail line in `danger`. Step names are plain language: "Plan", "Search manuals", "Query records", "Compute stats", "Draft answer", "Check numbers", "Respond" (labels come from tool/node names via a core map; domain-neutral).

**Detail line** = `tool_result.summary` with refs as chips: "6 chunks, best match 0.83 → S1-S6". Query steps show the query name in mono (`incidents_by_line`); a search query is prose, so it is shown in quotes in the sans face. The critic step lists mismatches inline: `62.6%` ✕ closest `K1 41.7%`.

**Trace column:** shared time axis 0 → run duration (label at top: `0 s` … `9.1 s`). Each step's bar spans start → end, 4 px tall, `accent` at 60% (active step 100%, failed `danger`). Parallel steps show overlapping bars, which is the visual proof they ran concurrently. Steps under 40 ms render as a 2 px tick.

**After the run:** the latest run stays fully expanded, so the critic's catch stays visible. When a newer run starts, older runs collapse to one line ("Iteration 1: draft rejected, 62.6% not in evidence", expandable). The archived draft v1 is reachable from the "Draft v1" step via `Collapsible`, shown struck through in `muted`.

**Messages:** user message right-aligned in a `raised` block (radius 6), max 85% width. Assistant answer is not in a bubble: full-width prose (`body`, 68ch max) under the timeline. Streaming caret is a 2 px `accent` bar.

**Input:** `Textarea` in `well`, 1 px `control` border, `accent` focus ring 2 px with 2 px offset. Send button is the one `accent`-filled button in the app (icon `ArrowUp`, `aria-label="Send"`); while running it becomes `Stop` (outline). Enter sends, Shift+Enter newline. Suggested questions are plain outline buttons, no arrows.

### 4.6 Citations, data refs, stats
- Inline markers become chips: 2 px radius, `raised` background, mono text. Ref letter in `accent`: `S2` (BookOpen), `R:INC-1042` → shown as `INC-1042` (Database), `K1` (Sigma). Shape and icon distinguish the kind, not colour alone.
- Hover/focus: `HoverCard` with excerpt + heading path + page + similarity (S), record fields (R), stat op/column/value/n (K). Click: `Sheet` with the full chunk or record.
- Below the answer, "Sources" lists cited chunks: doc title, heading path (`4 Troubleshooting › 4.2 Torque drift`), similarity as a number. "Records" lists data refs by id + label.
- An unknown or invalid ref renders as plain text with a `danger` underline and tooltip "Ref not found in evidence".

### 4.7 Confidence indicator
- A linear gauge, like an analogue meter's zone scale: 120 × 6 px track split at the band thresholds (0-0.50 / 0.50-0.75 / 0.75-1), zones in three greys, plus a 2 × 12 px marker at `score`. Marker and band word take the band colour: High `accent`, Medium `warn`, Low `danger`. Text: "High confidence 0.78".
- Click → `Popover` listing the components as rows (not a dot-joined string): Sources (avg similarity 0.81), Data (rows cited), Numbers (5 of 5 verified), Revisions (1, ×0.9). `unverified_cap` adds a `danger` row "Capped: answer failed the number check".
- Refused answers show no gauge, only "Not enough evidence" in `muted` + nearest sources.

### 4.8 Toasts (Sonner)
- Bottom-right, `raised`, 1 px `border`, shadow. Title states what happened ("New incident INC-1058 on CAP-301", "Manual ready: CT-200 Capper Manual, 48 chunks", "Live LLM unavailable, replaying recorded run"). Severity via leading glyph + colour; auto-dismiss 6 s except errors (persist). Max 3 visible.
- Action names match the action: button "Upload" → toast "Uploaded…"; "Run evals" → "Eval run started".

### 4.9 Focus, keyboard, accessibility floor
- Visible focus everywhere: 2 px `accent` ring + 2 px offset (`base` gap). Never removed.
- Timeline is an `<ol>` with `aria-live="polite"` announcing step names (not tokens); answer region `aria-busy` while streaming.
- Charts: `role="img"` + `aria-label` summary, plus table view. Colour is never the only cue (glyphs, words, patterns).
- Hit targets ≥ 32 px (≥ 44 px on touch widths).

## 5. From the references

Source: `frontend/design/dashboard-reference.png` and `stitch-export/stitch_forgeops_industrial_ai_dashboard/code.html` ("ForgeOps").

**Keep**
- The overall layout: left nav, top bar, KPI row, charts-left / live-feed-right grid, copilot column on the right with conversation, step list, answer, sources and input.
- The mood: dark, dense, technical, calm. The colour direction: graphite surfaces with a lime accent, red/amber/blue for alarms.
- Timestamps + machine id in each feed row; numbered inline citations with a sources list; a step list with durations; the input pinned to the bottom of the copilot.

**Change, and why**
| Reference | Ours | Why |
|---|---|---|
| Near-black blue-tinted base `#111318` | Anthracite `#1C2023`, panels `#24292D`, recessed `well` | Reads as painted equipment rather than generic dark mode, and gives three real depth levels (base, panel, well) so hierarchy comes from surfaces, not borders. |
| Lime used for brand, nav, "Healthy" badges, chart lines and positive deltas | Lime only for the agent | One meaning per colour. With lime everywhere, nothing the agent does stands out; with ISA-101 grey-for-normal, both alarms and agent output pop. |
| "Healthy" green badges on normal events | Normal rows are quiet, resolved rows muted | ISA-101: operators should scan for abnormal, not read every row. |
| Four separate KPI cards, each with icon + coloured delta pill | One instrument strip, colour only on a worse-way delta, sparkline per KPI | Removes the SaaS-card-kit look, adds trend context the reference lacked, and the KPIs come from `domain.kpis` (3-5), not a fixed four. |
| Same 6-10 px radius on every element | Radius by hierarchy 2 / 4 / 6 / 8 | Chips, controls and panels read as different kinds of object. |
| Inter + Spline Sans Mono; mono for every small label, delta, axis and badge | Archivo (width axis) + Plex Mono for identifiers only | Inter is the default choice; Archivo's narrow width gives readings a nameplate feel without a second display face. Mono-for-labels was template chrome; mono now means "literal id". |
| `LIVE` caps badge, "M-204 · Thermal" dot-joined chips, "↗" on suggested queries | Sentence case, structured rows, plain buttons | Template tells; each piece of text now does one job. |
| A flat 4-item checklist ("Searching maintenance manuals… 0.4s") | SFC timeline with parallel branch, transitions, critic jump-back and a shared-axis trace | The reference's list can't show concurrency, the critic loop or why a step failed, which are exactly the parts that prove the agent is real. |
| Plant selector, bell, avatar "EV", user card | Realtime status + "as of" time; sidebar footer shows provider, DB, demo mode | No auth and one site in scope; system status is what a judge and an engineer actually need to trust the screen. |
| Single uptime line, severity distribution bar | Charts from `domain.charts`: downtime by machine (bars), capper vibration with alarm line | Matches the domain pack and the demo story (line 3, CAP-301 torque drift). |
| Brand "ForgeOps", fictional company names | `branding.app_name` ("LineSight Copilot") from `/api/domain` | Domain must stay swappable; no hard-coded brand in core. |

## 6. Preview check (2026-12-02)

`frontend/design/preview.html`, rendered with Playwright at 1440 × 900 and 390 × 844:
- Fonts load (Archivo, IBM Plex Mono). Archivo `tnum` verified: "1111" and "8888" both measure 66 px with `tabular-nums` (60.5 / 64.1 px without).
- 390 px: no horizontal overflow (`scrollWidth` = viewport width).
- Replay checked at t = 4.3 s: critic step failed (`danger`), jump drawn, draft v1 struck through, iteration 2 Plan active.
- Fixed after the first critique: x-axis labels colliding, the signal line dropping to 0 while stopped (now a gap + "Stopped" band), feed IDs wrapping apart, Replay button crowding the trace axis, the search query set in mono, and the trace column breakpoint.
