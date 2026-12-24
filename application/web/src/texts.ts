// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type Fault, Problem } from "./client";

const TEXTS: Record<string, string> = {
  unknown_file: "This file is neither a PDF nor an XML. Drop the invoice as the tool made it.",
  pdf_broken: "This PDF is damaged: it cannot be opened. Download it again.",
  pdf_locked: "This PDF asks for a password. An electronic invoice must not have one.",
  pdf_without_xml:
    "This PDF has one face only: no XML is attached. So it is not a Factur-X invoice. " +
    "Export it from the invoicing tool in the Factur-X format. A print, a scan or a PDF " +
    "saved again loses the XML.",
  xml_broken: "The XML is not well formed: no software can read it. This is a fault of the tool.",
  xml_doctype:
    "The XML has a DOCTYPE declaration. It is refused for security, and an invoice does not need one.",
  xml_too_large: "The XML is too large to be read here.",
  not_an_invoice:
    "This XML is not a CII or UBL invoice, the two languages accepted for electronic invoices.",
  too_heavy: "This file asks for too much work or makes the reader fall: it was not checked.",
  too_large: "This file is larger than 5 MB.",
  too_slow: "The file came too slowly. Try again.",
  empty: "This file is empty.",
  busy: "Many files are coming at the same time. Try again in a few seconds.",
  too_many_requests: "You made many checks. Try again in an hour.",
  full: "There are too many logbooks for now. Try again later.",
  unknown_link: "This link opens no logbook: it is incomplete, or the logbook was deleted.",
  unavailable: "The logbooks do not answer. Try again in a moment.",
  away: "The service does not answer. Check your connection, then try again.",
};

/** Tells what happened, and what to do. */
export function explain(error: unknown): string {
  const problem = error instanceof Problem ? error : new Problem("unknown");
  const text = TEXTS[problem.code] ?? "Something went wrong. Try again.";
  return problem.line ? `${text} (line ${problem.line} of the XML)` : text;
}

/** What to send to the maker of the tool: every fault, with its place in the XML. */
export function messageFor(faults: Fault[], fileName: string): string {
  const parts = faults.map((fault, index) => {
    const places = fault.spots
      .slice(0, 3)
      .map((spot) => `   ${spot.path}${spot.line ? ` (line ${spot.line})` : ""}`);
    const level = fault.level === "error" ? "to correct" : "to check";
    return [
      `${index + 1}. [${fault.code}, ${level}] ${fault.title}`,
      `   ${fault.what}`,
      ...places,
    ].join("\n");
  });
  return [
    "Hello,",
    "",
    `The invoice “${fileName}”, made by your tool, has something to review:`,
    "",
    parts.join("\n\n"),
    "",
    "The BR- codes are the ones of the European standard EN 16931.",
  ].join("\n");
}
