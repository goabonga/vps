// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

import { type FormEvent, useMemo, useState } from "react";

import { ApiError, Client } from "./client";
import { eventHash } from "./route";
import { problemText } from "./texts";
import { ErrorNote } from "./ui";
import { useAction } from "./useAction";

function model(): { people: string; shifts: string } {
  const day = new Date(Date.now() + 30 * 86_400_000).toLocaleDateString("en-GB");
  return {
    people: [
      "Name;Contact;Skills;With;Wishes;Refuses;Stands in;Away",
      "Alice R.;06 39 98 00 01;adult;;Bar;;yes;",
      "Marius T.;06 39 98 00 02;adult, driver;;;Welcome;;",
      "Nour B.;nour@example.org;;Sacha B.;Welcome;;;",
      "Sacha B.;;;;;;;",
      `Tom L.;06 39 98 00 03;adult;;;;yes;${day} 8:00-13:00`,
    ].join("\n"),
    shifts: [
      "Post;Place;Day;Start;End;Needed;Minimum;Skill;Team",
      `Bar;Hall;${day};18:00;22:00;1;1;adult;Alice R.`,
      `Welcome;Gate;${day};17:00;21:00;2;1;;Nour B., Sacha B.`,
      `Parking;Field;${day};17:30;21:00;1;1;;Marius T.`,
    ].join("\n"),
  };
}

export function Home({ apiUrl }: { apiUrl: string }) {
  const client = useMemo(() => new Client(apiUrl), [apiUrl]);
  const example = useAction();
  const create = useAction();
  const [people, setPeople] = useState("");
  const [shifts, setShifts] = useState("");

  const open = (secret: string) => {
    location.hash = eventHash(secret);
    window.scrollTo(0, 0);
  };
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "");
    const hours = (name: string) => Math.round(Number(text(name).replace(",", ".")) * 60);
    void create.run(async () => {
      const { secret } = await client.createEvent({
        name: text("name"),
        contact: text("contact"),
        pause: Math.round(Number(text("pause"))),
        rest: hours("rest"),
        day_limit: hours("day_limit"),
        people,
        shifts,
      });
      open(secret);
    });
  };
  const problems = create.error instanceof ApiError ? create.error.problems : [];

  return (
    <main className="home">
      <section className="pitch">
        <h1>
          Somebody is not coming.
          <br />
          Who takes the post?
        </h1>
        <p>
          Pied levé searches for the smallest change of your volunteer plan that covers the post
          again. It says why the change is possible, and whom to tell. The name is French for “at a
          moment’s notice”.
        </p>
        <button
          type="button"
          className="main"
          disabled={example.busy}
          onClick={() => example.run(async () => open((await client.createExample()).secret))}
        >
          {example.busy ? "Opening…" : "Open the example"}
        </button>
        <p className="aside">
          An invented festival: 60 volunteers, 12 posts, and three absent on Saturday. It deletes
          itself after two days.
        </p>
        <ErrorNote error={example.error} />
      </section>

      <section aria-labelledby="own">
        <h2 id="own">With your own event</h2>
        <p>
          Paste your two tables from a spreadsheet. The first line names the columns, in any order.{" "}
          <button
            type="button"
            className="link"
            onClick={() => {
              const { people, shifts } = model();
              setPeople(people);
              setShifts(shifts);
            }}
          >
            Fill in a sample
          </button>
        </p>
        <form onSubmit={submit} className="new-event">
          <label>
            Name of the event
            <input name="name" required maxLength={80} />
          </label>
          <label>
            Your number, for the volunteers
            <input name="contact" maxLength={100} />
          </label>
          <label className="wide">
            Volunteers
            <small>
              Name, then if needed: Contact, Skills, With (their friends), Wishes, Refuses, Stands
              in, Away
            </small>
            <textarea
              rows={7}
              required
              spellCheck={false}
              value={people}
              onChange={(event) => setPeople(event.target.value)}
            />
          </label>
          <label className="wide">
            Shifts
            <small>
              Post, Day (day first: 13/06/2027), Start, End, then if needed: Place, Needed, Minimum,
              Skill, Team (the names already placed)
            </small>
            <textarea
              rows={7}
              required
              spellCheck={false}
              value={shifts}
              onChange={(event) => setShifts(event.target.value)}
            />
          </label>
          <fieldset className="wide">
            <legend>Rules that no proposal breaks</legend>
            <label>
              Break between two shifts, in minutes
              <input name="pause" type="number" min={0} max={240} defaultValue={30} required />
            </label>
            <label>
              Rest between two days, in hours
              <input
                name="rest"
                type="number"
                min={0}
                max={24}
                step={0.5}
                defaultValue={9}
                required
              />
            </label>
            <label>
              Work a day, in hours at most
              <input
                name="day_limit"
                type="number"
                min={1}
                max={24}
                step={0.5}
                defaultValue={8}
                required
              />
            </label>
          </fieldset>
          <div className="wide">
            <ErrorNote error={create.error} />
            {problems.length > 0 && (
              <ul className="problems">
                {problems.map((problem, index) => (
                  <li key={index}>{problemText(problem)}</li>
                ))}
              </ul>
            )}
            <button className="main" disabled={create.busy}>
              {create.busy ? "Reading…" : "Open my plan"}
            </button>
          </div>
        </form>
      </section>

      <section className="limits" aria-labelledby="limits">
        <h2 id="limits">What you should know</h2>
        <ul>
          <li>
            No account. The link of your plan is the only key: keep it, nobody can find it again.
          </li>
          <li>
            Each volunteer has their own link, which only shows their shifts, and never the contacts
            of the others.
          </li>
          <li>
            The data is deleted 14 days after the end, or as soon as you ask. A first name and an
            initial are enough. The reason of an absence is not asked: do not note it.
          </li>
          <li>
            Pied levé sends no message: it prepares the text, you send it. It does not check the
            labour law, and does not replace your own judgement on safety.
          </li>
        </ul>
      </section>
    </main>
  );
}
