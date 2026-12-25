// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { useCallback, useEffect, useState } from "react";

import { type Account, type Api, codeOf, explain } from "./api";

const KNOWN = "inference:signed-in";

/**
 * The account of the visitor: undefined while it is not known, null without a session. The
 * session itself is in a cookie that no script reads: a mark says that asking for it is worth it.
 */
export function useAccount(api: Api) {
  const [known, setKnown] = useState(() => localStorage.getItem(KNOWN) !== null);
  const [account, setAccount] = useState<Account | null>();
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      setAccount(await api.get<Account>("/chevetre/account"));
      setError("");
    } catch (failure) {
      if (codeOf(failure) === "signed-out") {
        localStorage.removeItem(KNOWN);
        setKnown(false);
        setAccount(null);
      } else {
        setError(explain(failure));
      }
    }
  }, [api]);

  useEffect(() => {
    if (known) {
      // The answer comes later: nothing is set during the effect itself.
      void Promise.resolve().then(refresh);
    }
  }, [known, refresh]);

  return {
    account: known ? account : null,
    error,
    refresh,
    signedIn: () => {
      localStorage.setItem(KNOWN, "1");
      setAccount(undefined);
      setKnown(true);
    },
    signedOut: () => {
      localStorage.removeItem(KNOWN);
      setKnown(false);
      setAccount(null);
    },
  };
}
