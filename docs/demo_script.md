# Demo script: Flight Delays and Weather (about 8 minutes)

## Before class (5 minutes)

1. Check that the MySQL80 service is running. From the project folder run `.venv\Scripts\streamlit run app\Home.py`, then open http://localhost:8501.
2. Warm-up: in **Plan lab**, click **Compare designs** once for **Q1** and once for **Q8**, so the timings are quick when you show them.
3. In **Query workload → Q4**, set the dates to **2026-01-01 to 2026-01-31** (the full year takes about 12 s).
4. Keep the app and the final report open.

---

## 0. Opening — *Home* (20 s)

> "I started with a simple question: when the weather turns bad, how much later do flights leave? To answer it, I put every US domestic flight from the past year, about 7 million, into MySQL, and matched each one with the weather at its airport when it departed and the plane that flew it.
>
> Then I used that database to test something every developer runs into: how do you make queries fast, and when do the usual tricks backfire? It's a solo project, so instead of the NoSQL part I spent that time on these experiments. Everything you'll see is running live."

## A. Getting the data — *sidebar → Data pipeline* (1 min)

**Do:** point at the diagram.

> "The data comes from four free public sources: the government's flight records, a weather service, the FAA's aircraft registry, and a list of airports.
>
> Two things made this harder than downloading files. The weather service limits how fast you can ask, so my script paces itself and can pick up where it left off; it took about two hours for 359 airports. And flight times are local while weather is in UTC, so I converted every flight, including daylight saving changes. Otherwise a 9 a.m. flight in Denver would be matched with the wrong hour's weather."

**Do:** click the **Quarantined rows** tab.

> "Real data is messy, so the pipeline checks it instead of trusting it. Palm Beach has a different airport code in two of the sources, and some old tail numbers now belong to helicopters. This one flight says it landed but has no arrival time, so it's set aside here instead of quietly dropped. Each month loads in about three and a half seconds, and all eleven consistency checks pass."

## B. The database — *sidebar → Home* (1 min)

**Do:** point at the numbers, then the **Schema** diagram.

> "The database has nine tables and about 12 million rows. The flight table in the middle is the big one; it links to the airline, the two airports, the plane and the cancellation reason.
>
> Two design choices matter later. First, I numbered flights in date order, and MySQL physically stores rows in that order, so think of the table as a library shelved by date. Second, this dashed line: weather is organized by airport and hour, and each flight stores its departure hour, so finding a flight's weather is one direct lookup."

## C. Asking questions — *sidebar → Query workload* (1.5 min)

**Do:** pick **Q1** (DEN, 2026-01-15, 30 min), click **Run query**.

> "The app has ten questions in plain English, and you can change the airport, airline or dates. This one is a departure board: which Denver flights left more than 30 minutes late on January 15? It answers instantly, and the SQL tab shows the exact query."

**Do:** pick **Q4** (DEN, January 2026), click **Run query**, open the **Chart** tab.

> "This is the question that started the project. Over the full year, Denver flights leave about 34 minutes late on average in snow, compared with 12 in clear weather. To get that, the database matches every flight to the weather in the hour it was scheduled to leave."

**Do:** pick **Q6** (N491AS, 2026-01-15), click **Run query**.

> "And this one follows a single plane through its 17 flights in one day, so you can see how a delay early in the day carries into the later flights."

## D. Making it fast — *sidebar → Plan lab*, then *Experiment results → E1* (2 min)

**Do:** pick **Q1** (DEN, 2026-01-15). Leave **Design A = No secondary index** and **Design B = Production design**. Click **Compare designs**.

> "This page runs the same question two ways, with and without indexes. An index is like a library catalog: instead of walking every shelf, you look up exactly where to go."

*(Point at design A, then design B and the green banner.)*

> "Without an index, MySQL reads all 7 million flights, which takes about 3 seconds. With the index it reads fewer than a thousand, about 300 times faster. That's the result everyone expects."

**Do:** sidebar → **Experiment results → E1**, **Chart** tab.

> "This experiment checks whether that always holds. I tried five designs, for a busy airport, Denver, and a tiny one, Grand Forks, over one day and over a whole year."

*(Point at the **DEN hub, 12 months** chart.)*

> "For Denver's whole year, the same index becomes the slowest option, 11.5 seconds, while simply reading the whole table takes 3.2. The library is shelved by date, so Denver's flights are on almost every shelf, and the catalog sends you back and forth 25,000 times. MySQL still chose the index. So a report that's fast for 'today' can quietly get slow for 'this year'."

*(Point at the **GFK small, 12 months** chart.)*

> "Column order is the cheap win: with the same two columns, airport first takes 21 milliseconds and date first takes 3.7 seconds. My takeaway: put the exact-match column first, and test with realistic date ranges, not just one day."

## E. How MySQL runs a query — *Plan lab → Q8*, then *Experiment results → E4* (1.5 min)

**Do:** **Plan lab → Q8** (2026-01-05 to 2026-01-11), **Compare designs**.

> "This question asks for the 20 worst delays in a week. With an index on delay, MySQL already has the flights in order, so it reads the top 20 and stops, in about 12 milliseconds, whether you ask for a week or a whole year."

**Do:** **Experiment results → E4**.

> "Without that index I found something surprising: for the full year, MySQL sorted almost 7 million flights, spilling to disk, just to show 20 of them. That was because of how the query was written. Moving the 'top 20' step into a subquery let MySQL keep only the best 20 as it went, which cut the time from 7.4 to 5.4 seconds. Sometimes how you write the query matters as much as the index."

**Do (optional):** **Experiment results → E6q**.

> "Joins are the same story: there's no single best method. For one airport and one month, looking up each match is fastest. For millions of rows, building a hash table first is three times faster, 10.5 seconds against 32."

## F. NoSQL (10 s)

> "NoSQL was optional for a one-person project, so my approved proposal used that time for the deeper MySQL experiments instead."

## Close — *Experiment results → E8* (40 s)

> "So what would I tell someone building a real app on this data? Three things.
>
> One: indexes aren't free. Loading a month of data takes 3.6 seconds with no extra indexes and 29 seconds with all seventeen I tested, so the final design keeps only nine. The best of them holds every column one report needs, and it took that report from 4 seconds to under a tenth of a second.
>
> Two: an index can make things slower, so test with real data sizes, not a small example.
>
> Three: don't assume the database chooses well. Giving MySQL better statistics about the data turned one 64-second query into 1.4 seconds.
>
> Thank you, I'm happy to take questions."

---

## If the TA asks for details

- **Why was the index slower for Denver's whole year?** The table is clustered on `flight_id`, which is in date order. Denver's 319,000 rows are spread over about two-thirds of the pages, so the index costs about 25,000 random 16 KB page reads, against one sequential scan of about 530 MB. MySQL's cost model charges random and sequential reads the same: it estimated the index at about 619k cost units against 714k for the scan.
- **Why does the Denver 12-month card say 4×?** It compares the fastest design (no index, 3.2 s) with the slowest (the composite index, 11.5 s). The exact ratio is 3.5×.
- **Why only 128 MB of memory?** It's MySQL's default buffer pool. The 591 MB flight table can't fit, so the timings reflect real disk reads, as with a production table bigger than RAM.
- **What is a covering index?** An index that contains every column the query needs, so MySQL never visits the table (E5: 4.0 s to 98 ms).
- **Why the 7-million-row sort in E4?** The `LIMIT` sat above the airport joins, so MySQL couldn't use its top-N heap (priority queue) and did a full external merge sort: 982 sorted runs and 164 merge passes. Putting `ORDER BY ... LIMIT` in a derived table enabled the heap.
- **Hash join vs nested loop?** A nested-loop join does one index lookup per row; a hash join builds a hash table on one input and scans the other. MySQL 8 has no sort-merge join.
- **What did the histogram fix (E3)?** The query was Q5b: completed departures during heavy-snow hours. Once an index on `cancelled` existed, MySQL started from the flights. It read about 7 million completed flights through that index and looked up the weather for each one, which took 64 s. With histograms on `snowfall_cm` and `cancelled`, MySQL learned that heavy-snow hours are rare. It reversed the join order to start from those few hours and find their flights, which took 1.4 s. The problem was join order: without a histogram, MySQL uses a fixed default guess for a range condition on a column with no index.
- **Why convert times to UTC?** BTS gives local times and Open-Meteo gives UTC. Converting with each airport's time zone, including daylight saving, makes the weather match an exact equality join.

## If something goes wrong

- **Plan lab says an experiment is running:** none should be. Delete `experiments/results/.experiment_running` and refresh.
- **A query is slow:** it's probably a full-year question for a big airport; switch the dates to one month.
- **A page looks stuck:** refresh the browser tab. Plan lab always restores the production indexes after each run.
- **The sidebar says MySQL isn't reachable:** start the MySQL80 service in Windows Services, then refresh.
