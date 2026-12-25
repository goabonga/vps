// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** The words of the page, and its dates. */

const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

export const t = {
  tagline: "What becomes of the versions you shipped",
  skip: "Skip to the content",
  back: "Back",
  loading: "Loading",
  problem: "This page cannot be shown",
  retry: "Try again",
  copy: "Copy",
  copied: "Copied",
  cancel: "Cancel",
  example: "Example",
  exampleNote:
    "An invented product, to try things out. Its components are real public packages, and the vulnerabilities shown are the ones OSV publishes.",
  sourcesLink: "Sources and limits",

  homeTitle: "Not all of your customers run the latest version.",
  homeText:
    "A version you shipped never changes, but what is known about it changes every week. Sillage keeps the list of components of each shipped version, compares it every night with the published vulnerabilities, and tells you what changed.",
  homeSteps: [
    ["Send", "the list of components (SBOM, in CycloneDX or SPDX) of each version you shipped."],
    ["See", "which versions at your customers became vulnerable, and since when."],
    ["Decide", "and keep a dated record: “not affected, because…”, “fixed in 2.4”."],
  ],
  createTitle: "Open a space",
  createName: "Name of the space",
  createHint: "Your company or your team. No account, no e-mail address.",
  create: "Open the space",
  tryTitle: "Just looking?",
  tryText: "An example space opens with three versions of an invented product.",
  tryButton: "Open the example",
  openTitle: "You already have a link",
  openLabel: "Paste it here",
  open: "Open",
  openBad: "There is no Sillage link in this text.",
  illustration: "Illustration: three shipped versions, and their wake until today.",

  keyTitle: "Keep this link, it is the only key",
  keyText:
    "There is no account and no password: whoever has the link opens the space, and a lost link cannot be recovered. Store it in a password manager.",
  keyDone: "I have kept it",
  keyLabel: "Link of the space",

  send: "Send a version",
  since: (days: number): string =>
    days === 1 ? "Since yesterday" : days === 7 ? "In the last week" : "In the last month",
  period: "Period",
  days: (days: number) => (days === 1 ? "1 day" : `${days} days`),
  nothingNew: "nothing new in your versions",
  newCount: (count: number) => plural(count, "new vulnerability", "new vulnerabilities"),
  otherCount: (count: number) => plural(count, "other change", "other changes"),
  kind: { new: "New", severity: "Severity changed", withdrawn: "Withdrawn by its source" },
  from: "was",
  fixedIn: (versions: string) => `fixed in ${versions}`,
  noFix: "no known fix",
  andMore: (count: number) => `and ${plural(count, "more", "more")}`,
  showAll: "Show all",

  answered: (when: string) => `Last answer from OSV: ${when}.`,
  neverAnswered: "OSV has not been asked yet.",
  outage: (when: string) =>
    `OSV did not answer the last check (${when}). What is shown is its last known answer; another attempt will be made.`,

  products: "Your products",
  noProduct: "No version yet",
  noProductText: "Start with the version that most customers run, not with the latest one.",
  addExample: "Add the example",
  settings: "Settings and CI",
  noVersion: "This product has no version yet.",
  shipped: (date: string) => `shipped on ${date}`,
  supported: (date: string) => `supported until ${date}`,
  unsupported: (date: string) => `not supported since ${date}`,
  customers: (count: number) => plural(count, "customer", "customers"),
  customersOpen: (count: number) =>
    `${plural(count, "customer runs", "customers run")} a version with an open vulnerability`,
  waiting: "Waiting for the first check",
  asked: "Check in progress",
  check: "Check now",
  allClear: "No known open vulnerability",
  openCount: (count: number) => `${count} open`,
  notChecked: (count: number) => `${count} not checked`,
  today: "today",
  chartOf: (name: string, date: string, later: number) =>
    `Version ${name}, shipped on ${date}: ${plural(later, "vulnerability", "vulnerabilities")} published since.`,
  monthMark: (month: string, count: number, open: number) =>
    `${month}: ${count} published, ${open} open`,
  legend: {
    line: "supported version",
    dashed: "support ended",
    open: "open vulnerabilities",
    settled: "answered",
  },

  level: {
    critical: "critical",
    high: "high",
    medium: "medium",
    low: "low",
    none: "none",
    unknown: "not rated",
  },
  levels: {
    critical: "critical",
    high: "high",
    medium: "medium",
    low: "low",
    none: "none",
    unknown: "not rated",
  },
  origin: {
    malicious: "malicious package, according to",
    source: "according to",
    cvss: "computed from the CVSS vector published by",
    "": "no severity published by",
  },

  versionTitle: (name: string) => `Version ${name}`,
  state: (known: number, later: number) =>
    `${plural(known, "vulnerability was", "vulnerabilities were")} already published on the day it shipped, ${plural(later, "has", "have")} been published since.`,
  stateNone: "No published vulnerability for the components that were checked.",
  stateWaiting:
    "The server is about to ask OSV. It takes from a few seconds to a few minutes, and the page updates by itself.",
  filter: "Show",
  filters: { open: "Open", undecided: "To decide", settled: "Answered", all: "All" },
  noneHere: "Nothing in this list.",
  byPackage: (count: number) => plural(count, "vulnerability", "vulnerabilities"),
  decideAll: (count: number) => `Decide for all ${count}`,
  decide: "Decide",
  published: (date: string) => `published on ${date}`,
  afterShipping: "after it shipped",
  beforeShipping: "before it shipped",
  namesTitle: "Names",
  sourceTitle: "Source",
  severityTitle: "Severity",
  fixTitle: "Fix",
  journal: "Decision log",
  journalEmpty: "No decision.",
  report: "Report",
  vex: "Export as VEX",
  deleteVersion: "Delete the version",
  deleteVersionSure: (name: string) =>
    `Delete version ${name} and its decision log? This is final.`,
  skippedTitle: "Components that were not checked",
  skippedText: "That they are absent from the vulnerabilities says nothing about them.",
  reason: {
    no_purl: "without a package identifier (purl)",
    no_version: "without a version",
    not_covered: "type of package that is not covered (system, container…)",
    private: "marked as private, never sent",
    refused: "identifier refused by OSV",
  },
  meta: {
    format: "Format",
    components: "Components checked",
    digest: "SHA-256 of the file",
    uploaded: "Received on",
    checked: "Checked on",
  },

  status: {
    undecided: "to decide",
    investigating: "under investigation",
    affected: "affected",
    not_affected: "not affected",
    fixed: "fixed later",
  },
  statusChoice: {
    investigating: "We are looking into it",
    affected: "This version is affected",
    not_affected: "This version is not affected, because…",
    fixed: "It is fixed in a later version",
  },
  justification: "Reason",
  justifications: {
    code_not_present: "the vulnerable code is not shipped",
    code_not_reachable: "the vulnerable code is never called",
    requires_configuration: "it needs a configuration that we do not have",
    requires_dependency: "it needs a dependency that we do not have",
    requires_environment: "it needs an environment that we do not have",
    protected_by_compiler: "a compiler option protects",
    protected_at_runtime: "a protection at run time blocks it",
    protected_at_perimeter: "a protection upstream blocks it",
    protected_by_mitigating_control: "another measure protects",
  } as Record<string, string>,
  detail: "Explanation",
  detailHint: "It is in the report and in the export: your customers may read it.",
  fixedInLabel: "Version that fixes it",
  author: "Signature (optional)",
  authorHint: "A team or initials are enough.",
  alsoFor: "Applies to the versions",
  alsoForHint: "A version that does not have the vulnerability is ignored.",
  record: "Write in the log",
  recorded: (count: number) => `${plural(count, "decision", "decisions")} written in the log.`,
  in: (version: string) => `in ${version}`,

  sendTitle: "Send a shipped version",
  sendProduct: "Product",
  sendNew: "New product",
  sendProductName: "Name of the product",
  sendPrivate: "Private packages",
  sendPrivateHint:
    "Starts of names, separated by commas, such as @acme/, com.acme. These packages never leave this server.",
  sendVersion: "Version",
  sendVersionHint: "Letters, digits, dots, dashes. A version already sent is replaced.",
  sendShipped: "Shipped on",
  sendSupported: "Supported until (optional)",
  sendCustomers: "Customers running it (optional)",
  sendFile: "SBOM file",
  sendFileHint: "CycloneDX or SPDX 2, in JSON, at most 5 MB and 5,000 components.",
  sendButton: "Send",
  sending: "Sending…",
  sendLeaves:
    "OSV, a service of Google, will be asked about the name and the version of the public packages. Nothing else leaves: not your name, not the one of the product, nor the file, which is not kept.",
  howTitle: "How to get this file?",
  howText: "From the exact code of the version you shipped (its tag), for instance:",
  how: [
    ["Node.js", "npx @cyclonedx/cyclonedx-npm --omit dev --output-file sbom.json"],
    ["Directory or image", "syft . -o cyclonedx-json=sbom.json"],
  ],

  productTitle: (name: string) => `Settings of ${name}`,
  save: "Save",
  saved: "Saved.",
  prefixNote: "For a version already sent, send its file again.",
  ciTitle: "Send from your CI",
  ciText: "A token can do one thing only: send a version of this product. It reads nothing.",
  tokenName: "Name of the token",
  tokenCreate: "Create a token",
  tokenOnce: "Copy it now, it will not be shown again.",
  tokenLabel: "Token",
  tokenNone: "No token.",
  tokenUsed: (date: string) => `used on ${date}`,
  tokenNever: "never used",
  tokenDelete: "Revoke",
  tokenDeleteLabel: (name: string) => `Revoke ${name}`,
  ciExample: "Example for GitHub Actions",
  ciExampleText: "Store the token in a secret SILLAGE_TOKEN of the repository.",
  dangerTitle: "Delete",
  deleteProduct: "Delete the product",
  deleteProductSure: (name: string) =>
    `Delete ${name}, its versions and their decisions? This is final.`,

  spaceTitle: "This space",
  spaceEnd: (date: string) =>
    `Without a visit or an upload, it will be deleted with all its content on ${date}.`,
  showKey: "Show the link",
  renew: "Change the link",
  renewSure: "The old link will stop working at once, for everybody. Continue?",
  deleteSpace: "Delete the space",
  deleteSpaceSure: "Delete the space, its products and all the decisions? This is final.",

  print: "Print or save as PDF",
  reportTitle: "Status of the known vulnerabilities",
  reportOn: (date: string) => `Written on ${date}`,
  reportText: (name: string, version: string, components: number, when: string) =>
    `This document is about the components of ${name}, version ${version}. ${plural(components, "component was", "components were")} compared with the vulnerabilities published in OSV, the last time on ${when}.`,
  reportCount: (found: number, open: number) =>
    `${plural(found, "published vulnerability touches", "published vulnerabilities touch")} these components, ${open} without a final position of the vendor${open ? ":" : "."}`,
  reportNone: "No published vulnerability is known for these components at this date.",
  reportSkipped: (count: number) =>
    `${plural(count, "component", "components")} could not be compared:`,
  reportColumns: ["Vulnerability", "Components", "Position of the vendor"],
  reportNoPosition: "No position yet.",
  reportLimits:
    "This document describes what is known at its date, from public sources. It does not guarantee that there is no other vulnerability, does not tell whether a vulnerability is exploited, and is neither an audit nor a statement of compliance.",
  reportSources: "Sources of the texts and of the severities:",
  reportExample: "Example: the product is invented.",

  sourcesTitle: "Sources and limits",
  sources: [
    [
      "What Sillage does",
      "It compares the packages of a list of components with the published vulnerabilities, and keeps the date of each change and the log of your decisions.",
    ],
    [
      "What it does not do",
      "It does not read your code, does not know whether a vulnerability is exploited, and does not check that your list is complete. It helps to keep the kind of follow-up that, for instance, the European Cyber Resilience Act asks for; it does not make you compliant and notifies no authority.",
    ],
    [
      "What is covered",
      "The packages of npm, PyPI, Maven, Go, crates.io, NuGet, RubyGems, Packagist, Hex, Pub, CRAN, Hackage and Swift. The packages of systems (Debian, Alpine…) and copied code are not, and are listed as not checked.",
    ],
    [
      "Your data",
      "The file you send is not kept, only the names and versions of the components. OSV receives the name and the version of the public packages, with nothing that points to you. No cookie, no analytics. A space unused for a year is deleted.",
    ],
  ],
  creditsTitle: "Where the vulnerabilities come from",
  creditsText:
    "From OSV.dev, which gathers databases that each have their licence. The texts are shown as they are, or shortened. A vulnerability from another source is shown by its identifier only.",
  creditsColumns: ["Database", "Licence"],

  errors: {
    unreachable: "The server does not answer. Check your connection.",
    unavailable: "The service is not available for now. Try again in a moment.",
    unknown_link:
      "This link opens nothing: it is incomplete, it was changed, or the space was deleted.",
    not_found: "This page is not, or no longer, in this space.",
    too_many_requests: "Too many requests. Wait a few minutes.",
    invalid: "The server refuses these values. Check the fields.",
    name_taken: "Another product already has this name.",
    full: "A limit of the space is reached: delete old versions, products or tokens.",
    service_full: "The service is full for now.",
    busy: "Too many files arrive at the same time. Try again in a few seconds.",
    too_slow: "The file did not arrive in time. Try again.",
    too_large: "The file is larger than 5 MB.",
    invalid_json: "This file is not valid JSON. An SBOM in XML must be converted.",
    unknown_format: "This JSON file is neither CycloneDX nor SPDX 2.",
    too_many: "This file has more than 5,000 components.",
    empty: "This file lists no component.",
    unknown_vulnerability: "None of the chosen versions has this vulnerability.",
  } as Record<string, string>,
};

const DAY = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium" });
const MONTH = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });
const MOMENT = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

/** A date without an hour is the same day everywhere. */
const local = (value: string) => new Date(value.length === 10 ? `${value}T12:00` : value);

export const day = (value: string) => DAY.format(local(value));
export const month = (value: string) => MONTH.format(local(`${value}-15`));
export const moment = (value: string) => MOMENT.format(local(value));

export const errorText = (code: string): string =>
  t.errors[code] ?? "The service is not available for now. Try again in a moment.";
