# Pattern vocabulary

Name every region of a screen with its standard pattern before judging it, then
check the region against that pattern's spec: what it is for, where it sits, how
it behaves. A region you cannot name is usually a region that was improvised.

Sources, in order of authority for behaviour: WAI-ARIA Authoring Practices (APG)
for keyboard and screen-reader contracts; Material 3 and Apple HIG for mobile;
GitHub Primer, Atlassian, Carbon and Polaris for dense web apps.

## Frame and navigation

| Pattern | Use it for | Where | Behaviour contract |
|---|---|---|---|
| Sidebar (persistent side navigation) | 5+ top-level destinations on desktop | left edge | current item marked `aria-current`; groups have headings |
| Navigation rail (collapsed / expanded) | the same on tablet and wide phone; Material 3 Expressive replaces the navigation drawer with the expanded rail | left edge | icons always with labels when expanded |
| Navigation bar / tab bar | 3-5 destinations on a phone | bottom | always visible, labels under icons |
| Navigation drawer | many destinations on a phone, opened by a menu button | slides from the edge | modal: scrim, Esc and outside tap close it, focus returns to the button. Deprecated in Material 3 Expressive in favour of the expanded rail |
| Top app bar | title and 1-3 actions on a phone | top | stays small (56-64px) |
| Disclosure navigation | a "Menu" button that shows a list of links | under the button | `aria-expanded`; not `role=menu` (APG: menus are for actions, not links) |
| Breadcrumbs | deep hierarchies | above the title | last item is the current page, not a link |

## Account and context

| Pattern | Use it for | Where | Behaviour contract |
|---|---|---|---|
| Account menu (avatar / profile dropdown) | profile, settings, theme, help, sign out | avatar: top right (Google, GitHub) or sidebar footer (Vercel, Linear, Slack) | APG menu button: `aria-haspopup`, `aria-expanded`, Esc closes, arrow keys move, focus returns |
| Account / workspace switcher | changing who or where you are acting as | top of sidebar or next to the logo | current context shown with name and role; "create" and "manage" at the end |
| Bottom sheet | a menu or short form on a phone, within thumb reach | slides up from the bottom | drag handle, scrim, swipe down or outside tap dismisses |
| Action sheet (iOS) | choices about an action the user just started | bottom on iPhone | title, at most ~3 choices plus Cancel, never scrolls |

## Page

| Pattern | Use it for | Where | Behaviour contract |
|---|---|---|---|
| Page header | title, one-line description, page-level actions | top | primary action at the right end; at most one primary |
| Toolbar / filter bar | filters and view options for the content below | between header and content | applies on change; shows the result count; "clear filters" when any is set |
| Stat strip (KPI row) | 2-5 headline numbers | under the header | one container, dividers, label above value |
| Data table | records compared across columns | main area | column alignment by type (numbers right), row action at the end, sticky header if long |
| Empty state | nothing to show yet | where the content would be | says why and gives the one next action |
| Settings card / form section | one group of settings saved together | stacked | title, description, fields, footer with the save action at the right |

## Overlays and feedback

| Pattern | Use it for | Behaviour contract |
|---|---|---|
| Popover | small non-modal content anchored to a trigger (form, details) | closes on Esc and outside click; does not trap focus |
| Dropdown menu | a list of actions from a button | APG menu button pattern |
| Dialog (modal) | a decision that blocks the page | traps focus, Esc closes, focus returns, scrim |
| Confirmation | destructive or irreversible actions | names the object and the consequence; destructive button styled as such |
| Toast / snackbar | brief confirmation after an action | auto-dismiss, `role=status`, never the only record of an error |
| Inline alert | a problem tied to the page or a form | `role=alert`, shown once, next to what it is about |
| Tooltip | a label for an icon or a truncated value | hover and focus; never holds the only copy of needed text |
