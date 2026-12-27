// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useState } from "react";

import type { Plan } from "./plan";
import { ownLink } from "./route";
import { count } from "./texts";
import { duration, minutes } from "./time";
import { CopyButton } from "./ui";

/** Without the accents, to search. */
function plain(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
}

export function People({
  plan,
  busy,
  onPerson,
  onAdd,
}: {
  plan: Plan;
  busy: boolean;
  onPerson: (id: string) => void;
  onAdd: (name: string, contact: string, skills: string[]) => void;
}) {
  const [search, setSearch] = useState("");
  const { volunteers } = plan.state;
  const found = volunteers.filter((one) =>
    plain(`${one.name} ${one.skills.join(" ")}`).includes(plain(search.trim())),
  );
  const add = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "");
    const skills = text("skills")
      .split(",")
      .filter((skill) => skill.trim());
    onAdd(text("name"), text("contact"), skills);
    event.currentTarget.reset();
  };
  const worked = (shifts: string[]) =>
    shifts.reduce((sum, id) => {
      const shift = plan.shifts.get(id);
      return shift ? sum + minutes(shift.ends_at) - minutes(shift.starts_at) : sum;
    }, 0);

  return (
    <section className="people">
      <form className="add" onSubmit={add}>
        <h2>Somebody offers to help</h2>
        <label>
          First name and initial
          <input name="name" required maxLength={60} autoComplete="off" />
        </label>
        <label>
          Contact
          <input name="contact" maxLength={100} autoComplete="off" />
        </label>
        <label>
          Skills, separated by commas
          <input name="skills" maxLength={200} autoComplete="off" />
        </label>
        <button className="main" disabled={busy}>
          Add
        </button>
      </form>
      <h2>{count(volunteers.length, "volunteer")}</h2>
      <label className="search">
        Search for a name or a skill
        <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} />
      </label>
      <ul className="crew">
        {found.map((person) => (
          <li key={person.id}>
            <button type="button" className="name" onClick={() => onPerson(person.id)}>
              {person.name}
            </button>
            <span>{person.shifts.length ? duration(worked(person.shifts)) : "no shift"}</span>
            <span className="skills">{person.skills.join(", ")}</span>
            <CopyButton text={ownLink(person.secret)}>
              Copy their link<span className="hidden"> ({person.name})</span>
            </CopyButton>
          </li>
        ))}
      </ul>
    </section>
  );
}
