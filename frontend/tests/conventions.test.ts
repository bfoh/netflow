import { describe, expect, it } from 'vitest';

/**
 * UI conventions (D-119, D-123), checked on the source. Each count may only go down: the
 * budget is what remains to be cleaned, and it is lowered as pages are reworked.
 */
const sources = import.meta.glob('../src/**/*.{ts,tsx}', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const files = Object.keys(sources);
const count = (re: RegExp, skip: string[] = []) => files
  .filter((f) => !skip.some((s) => f.endsWith(s)))
  .reduce((n, f) => n + (sources[f].match(re) ?? []).length, 0);

/** What is left to clean, per rule: all cleaned in v94 (D-123). Keep them at 0. */
const BUDGET = {
  colouredText: 0,
  badgeColor: 0,
  titleSize: 0,
  tableWithoutLabel: 0,
  routeStrings: 0,
  synonyms: 0,
  dismissBack: 0,
  stalePlaces: 0,
  silentDisabled: 0,
} as const;

/** Plain buttons and menu items that can be disabled without saying why (D-141). A button
 *  that is only busy (another action is running, or it is stopping) needs no reason. */
function silentDisabled(): number {
  let n = 0;
  for (const f of files) {
    if (f.endsWith('components/ReasonButton.tsx') || f.endsWith('components/ReasonMenuItem.tsx')) continue;
    const s = sources[f];
    for (const m of s.matchAll(/<(Button|Menu\.Item|ActionIcon)\b/g)) {
      let i = m.index! + m[0].length;
      let depth = 0;
      for (; i < s.length; i++) {
        const c = s[i];
        if (c === '{') depth++;
        else if (c === '}') depth--;
        else if (c === '>' && depth === 0 && s[i - 1] !== '=') break;
      }
      const tag = s.slice(m.index!, i);
      const d = tag.match(/\bdisabled(?:=\{([^}]*)\})?/);
      if (!d) continue;
      if (d[1] && /^[\s\w.!|]*$/.test(d[1]) && /^(\s*!?[\w.]+\.(isPending|isSuccess)\s*\|*)+$/.test(d[1])) continue;
      n++;
    }
  }
  return n;
}

const RULES: Record<keyof typeof BUDGET, () => number> = {
  // Warnings and errors are InlineStatus or Notice, not coloured text.
  colouredText: () => count(/<Text\b[^>]*\bc="(orange|red|yellow|teal|green)"/g),
  // Badge colours come from Tag/StateBadge/EnvironmentBadge tones.
  badgeColor: () => count(/<Badge\b[^>]*\bcolor=/g, ['components/Badges.tsx']),
  // Heading sizes come from the theme's scale, by level.
  titleSize: () => count(/<Title\b[^>]*\bsize=/g),
  // Every table is named for screen readers (DataTable does it).
  tableWithoutLabel: () => count(/<Table(?=[\s>])(?![^>]*aria-label)/g, ['components/DataTable.tsx']),
  // Routes are built in src/paths.ts (D-120); none is written out anywhere else.
  routeStrings: () => count(/(to|href)=\{?[`'"]\/(?!api)/g, ['paths.ts', 'components/nav.ts', 'routes.tsx'])
    + count(/navigate\(\s*[`'"]\//g),
  // One word for each thing (services/labels.ts).
  synonyms: () => count(/Preflight|Validate &|Retrieve information|Check information|[Cc]onsole bootstrap|secondary flash|Temporary address|credential store|[Tt]he credential\b|a credential\b|\bDeploy\b|Retrieve|Save intent|[Mm]anagement address|Look up a system|System of this file|Approve all steps|Run plan\b/g,
    ['services/labels.ts', 'types/api.ts']),
  // Dialogs close with Cancel (forms) or Close (read-only), not Back.
  dismissBack: () => count(/>Back<\/Button>/g),
  // No text sends a person to a place that does not exist (D-139).
  stalePlaces: () => count(/Files page|Drivers page|Project settings|For all systems →|Logins tab first|from its settings|Logins tab of the system|Settings → Your name\)/g,
    ['routes.tsx']),
  // Every disabled button or menu item says why (ReasonButton, ReasonMenuItem; D-141).
  silentDisabled,
};

describe('UI conventions (D-119, D-123)', () => {
  for (const [rule, measure] of Object.entries(RULES) as [keyof typeof BUDGET, () => number][]) {
    it(`${rule} stays within its budget (${BUDGET[rule]})`, () => {
      expect(measure()).toBeLessThanOrEqual(BUDGET[rule]);
    });
  }

  it('no "experimental" label is lost: unverified procedures stay marked (CLAUDE.md rule 7)', () => {
    expect(count(/xperimental/g)).toBeGreaterThanOrEqual(13);
  });
});
