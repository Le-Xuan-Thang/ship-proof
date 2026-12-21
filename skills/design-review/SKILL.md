---
name: design-review
description: Critique and fix the design of every screen you build or change - space, placement of actions, presentation, convenience, a named reference, and AI slop - with measured layout rules U-1..U-6 from real Chrome. Use whenever a UI page, form, table, dashboard or settings screen is added or changed, before calling it done, and when someone says the UI looks cluttered, inconsistent or generic.
---

# design-review

Tests passing says the page works. It does not say the page is good. Every UI
change gets this pass before it is done; the human should never be the first
one to notice clutter.

## 0. Name the patterns (before judging anything)

You cannot compare what you cannot name. List every region of the screen and
give it its standard name from [`references/patterns.md`](references/patterns.md):
sidebar, account menu, workspace switcher, page header, toolbar, stat strip,
data table, empty state, popover, dialog... For each region write:

- **Pattern**: the standard name, and the design system that defines it
  (APG, Material 3, Apple HIG, Primer, Atlassian, Carbon, Polaris).
- **Placement**: where that pattern normally sits; where ours sits; why they differ.
- **Behaviour contract**: what the spec requires (Esc closes, outside click closes,
  focus returns, `aria-expanded`, keyboard). Check ours against it.
- **Platform form**: the same job on a phone often needs a different pattern
  (dropdown on desktop, bottom sheet on a phone).

A region with no name is an improvisation: replace it with the named pattern or
write down why not.

## 1. Measure (automatic, blocks staging)

`verify-staging --browser` runs `layout_rules.js` on every page, desktop
1280x800 and phone 390x844, and reports one row per rule (U-6 also clicks and presses keys):

| Code | Rule | Default |
|---|---|---|
| U-1 | The page is never wider than the window | - |
| U-2 | Nothing is clipped on desktop: no table needs a sideways scrollbar at 1280px | - |
| U-3 | Content first on a phone: the page title starts in the top third of the screen | `title_max = 0.333` |
| U-4 | Few primary buttons per screen: the reader is never asked to choose between many | `max_primary = 2` |
| U-5 | Tap targets on a phone are at least fingertip size | `min_tap = 40` px |
| U-6 | Menus and popovers (`<details data-overlay>`) close on Escape and on an outside click; Escape returns focus to the trigger | `overlays` selector |

Tune per project in the profile, never by deleting the rule:

```toml
[browser.layout]
primary = ".btn:not(.ghost):not(.danger)"   # what counts as a primary button
```

## 2. Look (you, with the screenshots)

Open the desktop and phone screenshot of every changed page
(`.ship-proof/runs/shots/<sha>/`). Answer each question in writing, one line
each; "fine" is not an answer, say why.

1. **Is it beautiful?** Alignment on one grid, consistent spacing, one type scale, calm colour.
2. **Is space used well?** No dead areas, no half-empty cards, no cramped tables. What would you remove?
3. **Is every action where it belongs?** Page-level actions top right of the title; row actions at the
   row end; form actions under the form, aligned with its fields. No orphan buttons, no button in its own box.
4. **Is there a better presentation?** Table vs list vs cards; one strip of numbers vs four boxes;
   inline filters vs a filter panel; disclosure for rarely used forms.
5. **Is it convenient?** Fewest clicks for the common task; filters apply without an extra button;
   defaults sensible; empty states say what to do next.
6. **Could it be better?** Name one concrete improvement even when it looks done. Do it or record why not.
7. **Which reference?** Name the pattern (step 0) and a product whose equivalent region you compared against
   (GitHub settings and members, Linear, Stripe dashboard, Vercel, Cloudflare, the OpenAI/Anthropic
   consoles). Borrow the pattern, not the look.
8. **Is it AI slop?** Check the list below. Any hit is a defect.

### AI slop, as defects

- Every section boxed in a card; cards inside cards; a card holding one sentence.
- A filter bar, a single input or a single number given its own card.
- Helper text that repeats the label, or a paragraph where a short line would do.
- Gradients, glows, emoji and badges as decoration rather than meaning.
- Four identical stat tiles when two numbers matter; KPI tiles that repeat the chart under them.
- Centered hero blocks inside an app; "Welcome back!" copy; generic verbs ("Manage", "Explore").
- Mixed languages, mixed capitalisation, the same thing named two ways on two pages.
- Icons without labels as the only navigation.

## 3. Fix, re-shoot, record

Fix what the answers found, rerun `verify-staging --browser`, and look again.
Put the critique (the eight answers and the reference) in the commit message
body or in `.ship-proof/design/<page>.md` when it is long, so the next change
starts from it.

Done when: U-1..U-6 pass on the commit, every region of every changed page is
named with its pattern and checked against that pattern's behaviour contract,
and every changed page has written answers with a named reference and no slop
hits left.
