// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import type { Report } from "../src/client";

/** A report such as the api makes: an advance that the XML forgets, and a missing country. */
export const REPORT: Report = {
  kind: "factur-x",
  syntax: "CII",
  level: "EN 16931",
  page_count: 1,
  has_text: true,
  pages: [{ ratio: 0.7, image: "data:image/png;base64,AA==" }],
  faults: [
    {
      code: "RV-FACE-BT-115",
      level: "error",
      title: "Amount due: the machine ignores the advance",
      what: "The customer reads 1 324,00. The machine reads 1,824.00.",
      fix: "Enter the advance.",
      quote: "",
      spots: [
        {
          term: "BT-115",
          name: "Amount due",
          of: "",
          value: "1,824.00",
          path: "/a/payable",
          line: 115,
        },
      ],
    },
    {
      code: "RV-ADDRESS",
      level: "warning",
      title: "Missing: the electronic address of the customer",
      what: "Nothing says where the invoice goes.",
      fix: "Ask the customer.",
      quote: "",
      spots: [
        {
          term: "BT-49",
          name: "Customer electronic address",
          of: "",
          value: "",
          path: "/a/address",
          line: 89,
        },
      ],
    },
  ],
  errors: 1,
  warnings: 1,
  matches: [
    {
      term: "BT-115",
      name: "Amount due",
      state: "different",
      verso: "1,824.00",
      seen: [{ page: 0, text: "1 324,00", box: { left: 0.8, top: 0.5, width: 0.1, height: 0.02 } }],
    },
  ],
  verso: [
    {
      title: "Customer",
      fields: [
        {
          term: "BT-49",
          name: "Customer electronic address",
          of: "",
          value: "",
          path: "/a/address",
          line: 89,
        },
      ],
    },
    {
      title: "Totals",
      fields: [
        {
          term: "BT-115",
          name: "Amount due",
          of: "",
          value: "1,824.00",
          path: "/a/payable",
          line: 115,
        },
      ],
    },
  ],
  line_count: 0,
  checks: [
    { code: "BR-CO-15", title: "Total with VAT", state: "passed" },
    { code: "BR-E-10", title: "Reason of a sale without VAT", state: "skipped" },
  ],
};
