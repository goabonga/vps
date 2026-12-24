// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Who a fault stops, and from doing what. The words are ours: no text of a standard is copied. */

import type { Fault } from "./client";

export interface Told {
  title: string;
  who: string;
}

const noName = "With a screen reader, one hears “button” and nothing else; ";
const RULES: Record<string, Told> = {
  "area-alt": {
    title: "Image map area without a name",
    who: "A blind person does not know where this area of the image leads.",
  },
  "aria-command-name": {
    title: "Command without a name",
    who: `${noName}by voice, nobody can name it to press it.`,
  },
  "aria-hidden-focus": {
    title: "Hidden element that the keyboard reaches",
    who: "A blind person lands on an element of which the screen reader says nothing.",
  },
  "aria-input-field-name": {
    title: "Field without a label",
    who: "A blind person does not know what to enter.",
  },
  "aria-toggle-field-name": {
    title: "Checkbox or switch without a label",
    who: "A blind person hears “checkbox” without knowing what it agrees to.",
  },
  "button-name": {
    title: "Button without a name",
    who: `${noName}by voice, nobody can name it to press it.`,
  },
  bypass: {
    title: "No way to skip the menu",
    who: "With the keyboard, the whole menu has to be crossed on every page before the content.",
  },
  "color-contrast": {
    title: "Text too pale",
    who: "A person with low vision, or a screen in bright sun: the text cannot be read.",
  },
  "document-title": {
    title: "Page without a title",
    who: "A blind person does not know which tab this is.",
  },
  "empty-heading": {
    title: "Empty heading",
    who: "A blind person who jumps from heading to heading stops on nothing.",
  },
  "frame-title": {
    title: "Frame without a title",
    who: "A blind person does not know whether to enter this frame or to skip it.",
  },
  "frame-tested": {
    title: "Frame that the tool could not read",
    who: "Nobody knows yet: the content of this frame has not been looked at.",
  },
  "heading-order": {
    title: "Skipped heading level",
    who: "A blind person, who finds the way by the headings, thinks that a part was missed.",
  },
  "html-has-lang": {
    title: "Language of the page not declared",
    who: "A speech synthesiser may read the page with the accent of another language, impossible to understand.",
  },
  "html-lang-valid": {
    title: "Language of the page wrongly declared",
    who: "A speech synthesiser picks the wrong pronunciation.",
  },
  "image-alt": {
    title: "Image without a text alternative",
    who: "A blind person hears the name of the file, or nothing: what the image says is lost.",
  },
  "input-button-name": {
    title: "Form button without a name",
    who: `${noName}there is no way to know what it sends.`,
  },
  "input-image-alt": {
    title: "Image button without a text",
    who: `${noName}there is no way to know what it sends.`,
  },
  label: {
    title: "Field without a label",
    who: "A blind person does not know what to enter; by voice, nobody can aim at this field.",
  },
  "label-content-name-mismatch": {
    title: "Name read out differs from the text shown",
    who: "By voice, saying the text on the screen does nothing.",
  },
  "landmark-one-main": {
    title: "Main content not marked",
    who: "A blind person cannot jump straight to the content.",
  },
  "link-in-text-block": {
    title: "Link told apart by its colour only",
    who: "A colour-blind person does not see that there is a link in the sentence.",
  },
  "link-name": {
    title: "Link without a name",
    who: "A blind person hears “link” without knowing where it leads.",
  },
  list: {
    title: "Badly built list",
    who: "A blind person does not hear how many items there are, nor where they end.",
  },
  listitem: {
    title: "List item outside a list",
    who: "A blind person does not hear that this is a list.",
  },
  "meta-refresh": {
    title: "Page that reloads by itself",
    who: "Whoever reads slowly or uses the keyboard loses their place before the end.",
  },
  "meta-viewport": {
    title: "Zoom blocked",
    who: "A person with low vision cannot enlarge the page on a phone.",
  },
  "nested-interactive": {
    title: "Control inside another control",
    who: "With the keyboard or a screen reader, the inner control may be impossible to reach.",
  },
  region: {
    title: "Content outside the areas of the page",
    who: "A blind person who jumps from area to area never comes across this content.",
  },
  "scrollable-region-focusable": {
    title: "Area that only scrolls with a mouse",
    who: "With the keyboard, a part of the content stays out of reach.",
  },
  "select-name": {
    title: "Drop-down list without a label",
    who: "A blind person hears the choices without knowing which question they answer.",
  },
  "svg-img-alt": {
    title: "Drawing without a text alternative",
    who: "A blind person does not know what this drawing shows.",
  },
  tabindex: {
    title: "Forced keyboard order",
    who: "With the keyboard, one jumps from one end of the page to the other without understanding where.",
  },
  "target-size": {
    title: "Target too small",
    who: "A person whose hands shake, or a thumb on a phone, hits the control next to it.",
  },
  "valid-lang": {
    title: "Change of language wrongly marked",
    who: "A speech synthesiser reads this passage with the wrong pronunciation.",
  },
  "video-caption": {
    title: "Video without captions",
    who: "A deaf or hard of hearing person does not know what is said.",
  },
};

/** By success criterion of WCAG, for the rules that have no sentence of their own. */
const CRITERIA: Record<string, string> = {
  "1.1.1": "A blind person loses what the image or the icon means.",
  "1.2.1": "A deaf or blind person has no access to this content.",
  "1.2.2": "A deaf or hard of hearing person does not know what is said.",
  "1.3.1": "With a screen reader, the structure that is seen is not announced.",
  "1.3.4": "A person whose device is fixed to a wheelchair cannot turn it.",
  "1.3.5": "A person who finds it hard to type gets no help from automatic filling.",
  "1.4.1": "A colour-blind person loses what only the colour says.",
  "1.4.2": "The sound covers the voice of the screen reader.",
  "1.4.3": "A person with low vision, or a screen in bright sun: the text cannot be read.",
  "1.4.4": "A person with low vision cannot enlarge the text.",
  "1.4.10": "Once the page is enlarged, it has to be scrolled both ways to be read.",
  "1.4.11": "A person with low vision cannot make out the edges of this control.",
  "1.4.12": "A dyslexic person who spaces out the text sees it cut.",
  "2.1.1": "A person who only uses the keyboard cannot use this.",
  "2.2.1": "A person who reads slowly has no time to finish.",
  "2.2.2": "What moves stops a person who finds it hard to concentrate from reading.",
  "2.4.1": "With the keyboard, everything has to be crossed again on every page.",
  "2.4.2": "A blind person does not know which page this is.",
  "2.4.4": "A blind person does not know where this link leads.",
  "2.4.7": "With the keyboard, one cannot see where one is in the page.",
  "2.5.3": "By voice, saying the text on the screen does nothing.",
  "2.5.8": "A person whose hands shake hits the control next to it.",
  "3.1.1": "A speech synthesiser may read the page with the wrong accent.",
  "3.1.2": "A speech synthesiser reads this passage with the wrong accent.",
  "3.3.2": "There is no way to know what the form expects.",
  "4.1.2": "A screen reader does not announce what this control is, or what it does.",
  "4.1.3": "A blind person is not told what has just changed.",
};

export interface Words extends Told {
  /** The title is the one of a tool that speaks French, as it can be asked to. */
  french: boolean;
}

/** Words that a French sentence nearly always has, and an English one never. */
const FRENCH = /\b(les?|une?|des|du|est|sont|doit|doivent|avec|dans|pour)\b/i;

export function wordsOf(fault: Pick<Fault, "rule" | "title" | "who" | "wcag">): Words {
  const known = fault.rule?.startsWith("axe:") ? RULES[fault.rule.slice(4)] : undefined;
  if (known) {
    return { ...known, french: false };
  }
  const criterion = fault.wcag.find((one) => one in CRITERIA);
  return {
    title: fault.title,
    who: fault.who || (criterion ? CRITERIA[criterion]! : ""),
    french: fault.rule !== null && FRENCH.test(fault.title),
  };
}

export const IMPACTS = {
  critical: "Blocking",
  serious: "Serious",
  moderate: "Moderate",
  minor: "Minor",
} as const;

export const PROOFS = {
  passed: "The element is still there, and the rule accepts it now.",
  absent:
    "The rule was checked again on the page, and the element is no longer among those that it refuses.",
  gone: "The page has nothing left for this rule to check: the element may have been removed rather than corrected.",
  human: "A person checked it.",
} as const;

export const REASONS: Record<string, string> = {
  name: "the same name in the code",
  text: "the same text",
  label: "the same label",
  link: "the same address or the same image",
  class: "the same style",
  around: "the same surroundings",
  page: "the same pages",
};
