// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Chris <goabonga@pm.me>

/** Where the values come from, and what they are worth. */
export function SourcesPage() {
  return (
    <article className="text">
      <p>
        <a href="#/">← Home</a>
      </p>
      <h1>Where the numbers come from</h1>
      <p>
        Rebours needs a starting point for each vegetable. We only kept sources that allow their
        reuse, and we say what they are worth. None describes a farm that sells baskets.
      </p>
      <h2>The yields</h2>
      <p>
        <a href="https://ec.europa.eu/eurostat/databrowser/view/apro_cpsh1/default/table">
          Eurostat, dataset apro_cpsh1
        </a>
        , France, 2020 to 2024: the harvest of the five years divided by the area. Eurostat allows
        the reuse when the source is named. These are averages of whole fields, often mechanised,
        for fresh sale and industry together. For the tomatoes and the cucumbers, the share under
        glass was taken away.
      </p>
      <p>Chard, kale and turnips are not in it. Their yield comes from the handbook below.</p>
      <h2>The days in the bed</h2>
      <p>
        <a href="https://www.govinfo.gov/content/pkg/GOVPUB-A-PURL-gpo23086/pdf/GOVPUB-A-PURL-gpo23086.pdf">
          USDA, Agriculture Handbook 323
        </a>{" "}
        (1967), table 6, public domain. It describes the Caribbean, where everything grows faster.
        It gives an interval, often wide: we take its middle, and we show both ends.
      </p>
      <h2>The dates and the nursery</h2>
      <p>
        <a href="https://webarchive.library.unt.edu/eot2008/20081204200745/http://agnic.msu.edu/hgpubs/modus/morefile/hg202_85.pdf">
          USDA, Home and Garden Bulletin 202
        </a>{" "}
        (1972, revised in 1985), tables 4 and 5, public domain. The dates follow the frosts that you
        give. The document itself warns that its autumn dates are less safe.
      </p>
      <h2>What has no source</h2>
      <p>
        The number of weeks when a crop can be harvested, how long it keeps, the weight in a basket
        and the weeks gained in a tunnel are our guesses. They are the first numbers to correct.
      </p>
      <h2>What the calculation does, and does not do</h2>
      <p>
        It starts from each basket, takes away the days in the bed, and proposes a planting. When
        the date is out of season, it takes the nearest one and says which baskets stay empty. The
        areas are rounded up to a quarter of a bed. It does not know the slower growth of autumn,
        the frost that ends the summer harvests, the rotations, the varieties, the weather, nor your
        time of work.
      </p>
    </article>
  );
}
