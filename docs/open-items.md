# Open items

Gaps in the shipped code, deferred work, and decisions nobody has made yet.
Decisions already made are in [decisions.md](context/decisions.md).

## Known problems

- **Lineage follows names, not objects**: what a helper's body reads follows the
  helper's name, a name bound to the helper and instances of a helper class, but
  not an object reached through a container, a bound method or a closure. A
  change made through an alias binds only the alias: after
  `symbols = params["symbols"]`, a later `symbols.append("B")` is not a producer
  of `params`, and an instance of a subclass reads what its own class's methods
  read, not inherited ones. Before recipe input lineage, such a recipe lacked
  the binding step and replay failed with `NameError`. Now it keeps that step,
  so replay can rebuild data from before a later step changed it, and
  validation, which compares schema and row count, can pass it. Catching it
  needs tracking which objects each name reaches. Silent.
- **`in` on zoned columns of frame-backed relations**: an `in` filter with two
  or more items on a tz-aware column of a relation over an in-memory frame needs
  `pytz`. DuckDB imports it for the scan, and Quarry does not depend on it.
  Fails loudly with `InvalidInputException`; `eq` and relations over parquet are
  unaffected.
- **Open DuckDB result streams get cut short**: a result left open across steps
  on the shared connection is truncated by the next query, including the
  kernel's own previews and view queries. Silent: a probe read 100,000 of
  3,000,000 rows with status `ok`. After an interrupt, the stream fails loudly
  instead.
- **A running polars `collect()` ignores interrupts**: the `KeyboardInterrupt`
  lands only once the collect finishes, so a long collect cannot be stopped.
  Silent: `interrupt` reports the signal delivered, and the step keeps running.
- **Four RPCs cannot be interrupted**: `describe`, `list_datasets`, `query` and
  `snapshot` run outside the guarded regions, so a slow relation preview, query
  or snapshot holds the kernel until it ends. Silent: `interrupt` answers
  `delivered: false`.
- **Previews run eagerly**: every step describes its writes, so a LazyFrame or
  relation runs its plan as soon as it is assigned. Silent cost, with no error.
- **Stale previews from outside a step**: the kernel clears cached dataset
  metadata only when a step runs, so a parquet file rewritten under a LazyFrame,
  or a DuckDB file another process writes, shows an old preview until the next
  step. Silent.
- **Time and UUID filters**: an ISO string against a Time column fails on the
  polars target with `InvalidOperationError`, since only Date and Datetime
  literals are coerced. Relation UUID columns are described as String, yet
  `contains` and `starts_with` on them raise DuckDB's `BinderException`. Both
  fail loudly; `eq` on a UUID works.
- **Targets disagree on loosely typed literals**: a string against an integer
  column, or a datetime-shaped string against a Date column, filters on a
  relation but raises on a polars backing. A malformed ISO date raises a bare
  `ValueError` that does not name the column. Loud on polars backings; silent
  coercion on relations.
- **Integer sums lose their exact type without a schema**: `to_source` casts an
  integer sum to `Decimal(38, 0)` only when it is given the dataset's schema.
  Without one, a pivot's sum on either backing, and a group-by sum on a polars
  backing, keep polars' native sum type (Int32 stays Int32) and can wrap at its
  limit, while `to_polars` and DuckDB's SQL return Decimal. "To code" and
  export always pass the schema, so only direct callers see this. The
  equivalence tests compare values without dtypes, so they do not catch it.
  Silent.
- **Raw aggregate errors**: an aggregate the column's type cannot take, such as
  `sum` over strings, surfaces as the engine's own error with its query plan,
  for group-by and pivot alike. Fails loudly.
- **Relation intervals sort and filter as text**: INTERVAL columns of relations
  are projected as VARCHAR, so `9 days` sorts after `100 days`. Silent.
- **Odd temporal values**: DuckDB `'infinity'` in a TIMESTAMP_S or TIMESTAMP_NS
  column arrives as a wrong in-range date, 1969-12-31 or 2262-04-11. TIMETZ
  arrives as Time with its offset dropped. Both silent.
- **Large and opaque integers in JSON rows**: 64-bit and 128-bit integers above
  2^53, including sums over 128-bit columns, are JSON numbers, which JavaScript
  rounds. VARINT and BIT values arrive as base64 of DuckDB's internal bytes.
  Both silent.
- **Lineage blind spots**: lineage reads table names only from a string literal
  passed first to `sql_local(...)` or any `.sql(...)` call, so SQL built at run
  time (an f-string, a variable) and literals passed to `.execute(...)` or
  `.query(...)` add no reads. A lambda's body is read where the lambda is bound,
  not where it is called, so a call after its data was rebound recreates the old
  data. In-place mutation inside a function, such as a helper that sets
  `df.columns` or `params["k"]`, is invisible, and so is a mutating method whose
  result is used (`x = lst.pop()`), that runs inside an expression such as a
  comprehension kept for its effects, or that a statement calls on a dataset
  (`df.extend(other)`) or a module (`random.seed(0)`, so replay draws unseeded
  values). Changes through aliases are under the entry above. A step that reads
  `__annotations__` depends on the step that created it, not on later steps
  that annotated, since counting those would chain every annotated step to
  every earlier one; Python 3.14, which `requires-python` allows but CI does not
  run, binds `__annotate__` instead. Silent: a saved recipe can miss a source
  step.
- **Lineage approximations**: a failed step's in-place mutation is not a write.
  A successful step's store that never ran is a write or define, but the step
  then also reads the name, so the step that bound it before stays in the
  recipe. Class bodies report every name they load as a read, and a SQL
  literal's CTE named like a dataset (`WITH df AS (...) SELECT * FROM df`) reads
  that dataset, since DuckDB's parser does not resolve CTEs. A loop variable
  that ends on the same cached integer, a statement calling a method on a logger
  or `loaders`, and a dead `def` beside another value for its name (whose body's
  reads still count) chain steps too, and a docstring or warning binds `__doc__`
  or `__warningregistry__`. All but the first only add steps to a recipe.
  Silent; see [decisions](context/decisions.md#lineage).
- **Interrupts stop only the kernel's DuckDB connection**: DuckDB workers for a
  relation on a researcher's own `duckdb.connect()` can keep running after an
  interrupt. Silent: they hold CPU and delay that connection's next query.
- **A step's child can outlive the kernel**: a process a step started that calls
  `setsid` leaves the kernel's process group, so `close()` does not kill it.
  Silent.
- **No memory cap on macOS**: macOS rejects `RLIMIT_DATA`, so the kernel runs
  uncapped. Silent to the client; the only sign is one line on the kernel's
  stderr.
- **Small memory caps need a thread cap**: on Linux `RLIMIT_DATA` counts thread
  stacks, so with every core in use a small cap kills the kernel as polars
  starts, as 256 MB on 14 cores did. Loud: the kernel dies. `kernel_threads`
  avoids it.
- **A shutdown outside the request drain can cut off a pinned save's
  snapshot**: `quarry serve` drains HTTP requests before its lifespan shutdown
  closes the kernels, so a save in flight finishes first. A direct
  `SessionService.shutdown()` call has no drain: it closes every kernel with
  SIGKILL at once, so a pinned save still writing its parquet leaves a stray
  `.tmp` file beside its target, which keeps its old contents.
  `validate_recipe` also closes right after `shutdown()`, but its scratch
  kernel never snapshots. Silent.
- **A loader that hangs at import hangs startup**: the server imports loaders to
  describe them to the agent, and each kernel imports them at start. Loud only
  through a stderr notice naming the loader after 10 s.
- **Some cache layouts are hidden or misread**: `scan_layout` misses a dataset
  whose parquet files sit only in nested directories not named `key=value`. It
  never reads a partitioned dataset's leaves, so it lists one whose parquet
  files are all dangling links. On Python 3.14, which CI does not run,
  `is_dir()` returns False rather than raising, so a dataset directory whose
  entries cannot be stat'd is dropped without a warning. Silent. The open
  question on how deep the cache scan looks covers the first.
- **Empty or contradicting provider turns pass as a success**: an Anthropic
  reply whose content is empty or holds only block types the adapter does not
  know, or an OpenAI message with neither content nor tool calls, reads as an
  empty turn that succeeded; the open question on an empty provider turn
  decides whether it should. A reply that stops for tool use but carries no
  tool calls reads as a final answer. Silent.
- **Cancel waits for the model**: `/interrupt` and `/restart` stop a prompt step
  only once the provider answers the call in flight, bounded only by the
  provider client's timeout. Meanwhile `/restart` holds its request, a second
  restart gets 409, and under uvicorn a graceful Ctrl-C waits too. Silent.
- **A crashed prompt step saves no code or transcript**: an exception other than
  `ProviderError` or `KernelDead` saves the step's runs and their lineage, but
  leaves `code` empty and saves no view or transcript. Silent.
- **Restart can mislabel a step**: a step that a kernel crash or the
  researcher's cancel ended right before a restart is saved with "stopped by a
  restart". Silent; the status is right.
- **A starting kernel holds the manager lock**: `KernelManager.get` and
  `restart` start a session's kernel under the manager's lock. The start waits
  up to 30 s for the kernel to connect, and with no limit for one it killed to
  exit, so every session's kernel lookup waits too. A per-session lock would
  cover it. Silent.
- **`origin_step` can name a step replay dropped**: replay skips interrupted
  runs and stops at the first failure, but `/datasets` still credits the latest
  saved writer. After a step that rebound `df` is interrupted and the session
  restarts, `df` holds the older data and names the interrupted step. Silent.
- **Saving a step stalls every route**: `_finish` writes and fsyncs the step
  file and its directory under the service lock that every route takes. With a 1
  s fsync in a probe, another session's `/status` took 2 s, so a slow filesystem
  such as an NFS home directory stalls all sessions. A failed save also kills
  the kernel under that lock, which can wait up to 5 s for the process to exit.
  Silent.
- **Restart shows no progress**: replay runs inside the `/restart` request,
  while spec §6 wants progress in the UI. Silent until it returns.
- **Every `/status` poll parses every step**: it loads the whole session under
  the service lock, since no route reads one step, and `/datasets` parses every
  step too. A silent cost that grows with the session.
- **A view can still send rows out over WebRTC or DNS**: no CSP directive covers
  a peer connection's ICE traffic or a DNS prefetch, so a generated view can put
  rows in a STUN host name or a prefetched name despite the runtime CSP and the
  host's `frame-src 'self'`. Silent.
- **Browser tests can fail on load**: in 1 of 5 local full runs,
  the session's first Playwright test waited 30 s for the "New session" button
  in `open_session` and failed, before any step ran; reruns passed. The cause is
  unknown, perhaps a cold first page load. On hosted Linux,
  `test_save_custom_view_to_library` once found no session after
  `open_session`: the rail listed none and no step ran; the rerun passed. Loud:
  a red e2e run on either line points here first.
- **Pivot width is unbounded**: a pivot makes one column per distinct value of
  its `columns` key, which neither `row_cap` nor `limit` bounds, so a heatmap of
  dates by ticker over 5,000 tickers is 5,000 columns wide. A silent cost.
- **Other local users can read the licensed libraries**: `/libs/` serves the
  configured Highcharts and SciChart files without the token, since the
  opaque-origin frame loads them, so on a shared machine any account that can
  reach the loopback port can copy them while the server runs. Silent. This is
  the Stage 3 static design; the keys stay behind the token.
- **"To code" can rebind a plain `date`**: its generated
  `from datetime import date` (or `datetime`, `ZoneInfo`) is refused only when
  it would rebind a dataset, so a non-dataset global of that name, such as a
  string, is replaced when the step runs. A line reduction's source also runs
  `import builtins` and `import duckdb`, which replace any global of those
  names. Silent.
- **Perspective rounds large integers**: Arrow sends UInt64, Decimal and 128-bit
  integers as Float64, so values past 2^53 round in the pivot, and a filter term
  the viewer writes for one may not match the exact integer "To code" filters
  on. Silent.
- **Nested values in the pivot are loose JSON**: Arrow sends nested values as
  JSON strings, which can hold `NaN` or `Infinity`, and nested bytes show as a
  Python repr while top-level Binary is base64. Silent.
- **Smaller Perspective mapping gaps**: `!= null` under "or" is not counted
  toward `filter_op "or"`; a filter on a column the schema lacks reaches the
  kernel and fails with a `QueryError`; `in` items on a Decimal column are not
  coerced to Decimal; and sub-millisecond datetime comparisons can differ
  between the viewer and the kernel. The engine reads Float `in` items, and
  those on UInt64 and 128-bit integer columns, which reach the viewer as
  Float64, with `stod` where the mapping uses `Number()` (`0b101` and `0o17`
  differ), compares Float32 `in` items as float32 where the kernel uses Float64,
  and appears from its source to compare a boolean `in` item by pointer. A
  Datetime term within a day of years 1 or 9999 on a zoned column, or outside
  about 1677 to 2262 on a relation's nanosecond column, fails in the kernel, and
  a negative epoch-millisecond Date term that is not a whole second can land a
  day apart (the engine truncates, JavaScript floors). Mostly silent.
- **Scrubbing can keep a later pivot layout**: `PerspectiveViewer` ignores a
  missing `config`, so a snapshot from before the first layout keeps the later
  one. Changing the viewer's settings, theme or title also writes view state.
  Silent; the open question on a missing pivot `config` covers the fix.
- **A Perspective engine that never answers hangs the pivot**: a worker whose
  script fails to run, or a server wasm that is not wasm, leaves
  `perspective.worker` waiting with no error or timeout, so the start never
  fails and is never retried. Silent: the pivot stays empty.
- **Arrow bytes Perspective cannot read leave the pivot blank**: a corrupt Arrow
  stream that is still valid base64 decodes, so `client.table` rejects inside
  `PerspectiveViewer`'s load effect. The runtime reports the unhandled rejection
  to the host, and the pivot stays empty. Loud.
- **A hung `GET /libraries` never mounts a view**: `ViewHost` waits for that one
  answer with no timeout. Silent: the frame stays empty.
- **An outgoing view's cleanup error replaces the incoming view**: the frame
  keeps one error boundary across mounts, so when a replaced view throws from
  an effect cleanup as the next view mounts, the boundary shows that error
  instead of the new view and posts it under the new mount, which brings back
  the host's "Fix this view". Loud.
- **OHLC guesses a column starting with a price's name as that price**: with no
  `open` column, `open_interest` is charted as the open. Silent.
- **Arrowing through a chart picker runs a query per option**: the pickers stay
  mounted while a query loads, and on Windows and Linux a closed `<select>`
  fires a change for each option the arrow keys pass. Nothing cancels a running
  query, so each option runs its own kernel query to the end. Large-series and
  the table built-ins already did this. Silent cost.
- **Snapshot reports are not ordered**: the server handles each report in a
  thread pool, so when two reports of the same state race, the older one can
  replace the newer, and "To code" and "Save view" use stale queries until the
  next report. Silent.
- **A frame reload shows the latest while a pick stays**: a frame reload mounts
  the view on the latest snapshot, but the scrubber and the step actions keep an
  older pick, so "To code" and "Save view" use a snapshot the view no longer
  shows. Silent. The open question on a frame reload's pick covers the fix.
- **A busy session's component save shares a 409**: a busy session's 409 on
  `POST /components` shares its code with an existing id's, though its message
  says the session is busy. The open question on its code covers the fix.
- **Relations compare Float32 and Decimal filters at their own type**: polars
  and the viewer compare a Float32 column, and a fraction against a Decimal
  column, as Float64, but a relation's query compares the Float32 column at
  float width and the Decimal column exactly. So on a relation `== 0.1` keeps a
  stored Float32 0.1 the viewer drops, and on a Decimal column `> 0.3` keeps a
  stored 0.30000000000000000001 that polars drops. The fix needs column types
  in `to_sql`: cast a FLOAT column to DOUBLE and render the literal as a quoted
  string cast (`'0.1'::DOUBLE`), since a bare numeric `::DOUBLE` parses through
  DECIMAL and can land 1 ULP off. DuckDB's own DECIMAL to DOUBLE cast is not
  correctly rounded either, so a Decimal column needs more than a cast. Silent.
- **Whole floats from 1e16 compare rounded on relations**: `quote_literal`
  renders a whole float of 1e16 or more through `repr` as `1e+16`, which DuckDB
  types as DOUBLE, so on a relation `== 1e16` against an integer column keeps
  10^16 + 1, which polars drops. Silent.
- **Readers of the described schema take extension columns as non-numeric**:
  `describe` keeps an extension column's `Extension(...)` dtype, and its readers
  test the dtype string's prefix: the table built-ins' filter operators
  (`table-filters.tsx`), the chart built-ins' column pickers such as OHLC's, and
  component eligibility (`dtype_class`). So an extension Int64 column offers
  only null filters, is not offered as a price or value, and counts as `other`
  when the library matches components. Queries read it as its storage. Silent.
- **The session rail asks for a session while sessions load or fail**:
  `SessionPage` passes `sessions.data ?? []`, and `SessionRail` says "Start a
  session to explore data." whenever the list is empty, so a failure of
  `GET /sessions` other than a 401 is never shown. Silent.
- **An opened project shows nothing while its detail loads or fails**:
  `ProjectRail` falls back to an empty project while `GET /projects/{slug}`
  loads or after it fails, so the sublist looks like an empty project. Silent.
- **Column names that differ in a non-ASCII case are renamed**: `unique_names`
  (`kernel/datasets.py`) folds names with Unicode `lower()`, but DuckDB folds
  ASCII only and keeps `ä` and `Ä` apart, so `Ä` becomes `Ä_1`. Silent.
- **A merge hides a view's late queries**: `merge` in `web/src/runtime/state.ts`
  marks the state restored, so a schema that lands after another card's
  `shared:` merge does not report the view's final queries until the user edits
  it, and "To code" and "Save view" keep the placeholder. Silent.
- **A report sent just before a restore clears the pick**: a state report the
  frame posted before a restore reached it still arrives at the host after the
  pick, and the host then drops the pick and its restore. The scrubber shows the
  reported state as the latest while the view shows the picked one, and "To
  code" and "Save view" use the latest. Silent.
- **A VARINT column reads as bytes**: DuckDB hands VARINT to Arrow as an
  `arrow.opaque` extension over Binary, so queries read the bytes, not the
  number. Silent.
- **A huge float literal fails raw on polars**: against an integer column, a
  filter literal such as 1e300 raises polars' `InvalidOperationError` on a
  polars backing, while a relation compares it as DOUBLE. Loud.

## Deferred work

Stage 5 was the last planned stage, so no item below belongs to a stage; take
one up when a researcher needs it.

### Any time

- Add a tie-breaker to paged sorts, because DuckDB's parallel `ORDER BY` returns
  rows with tied keys in a different order each run. The open question on
  tie-breakers decides when.
- Explain in the UI why an interrupt may not stop a step at once, and offer the
  Stage 2 restart.
- Run restart in the background and report replay progress through `/status`, as
  spec §6 asks.
- Add a route that reads one step, so polling stops parsing the whole session.
- Fix filter coercion for Time literals, UUID and other natively imported
  relation columns, strings against integer columns, and datetime-shaped strings
  against Date columns.
- Turn spec-caused failures into errors that name the column: malformed ISO
  dates on the polars target, unchecked nested list items and raw errors from
  eager pivots. `to_source` already raises a `QueryError` naming the column.
- Settle the JSON row contract with the renderer, and return null for DuckDB
  `'infinity'` in TIMESTAMP_S and TIMESTAMP_NS columns.
- Pre-aggregate relation pivots by index and pivot columns in SQL, because the
  pivot now pulls every filtered row into polars.
- Make `npm run dev` views work inside the null-origin frame: Vite's dev CORS
  allowlist and its inline React preamble are both blocked there, so views
  render only from a production build today.
- Disable the view's "Fix this view" after a successful repair, and clear a
  replay-failure banner once a restart from another tab succeeds.
- Restore, merge and refresh never clear a caught render error, so a view that
  threw on its state or data stays on the error until it mounts again.
- The Lightweight Charts attribution link is inert under the sandbox (no
  popups).
- Count in-place mutation inside a function as a write of the frame it changes:
  a helper that sets `df.columns` or deletes `df["k"]` is invisible to lineage,
  and a lambda's body is read where it is bound. Module-level attribute and
  subscript assignment and `del` are covered. Rare in step code; revisit if a
  recipe misses a step for that reason.
- Read SQL built at run time (f-strings, concatenation) and literals passed to
  `.execute(...)` or `.query(...)`: only literals given to `sql_local(...)` or
  `.sql(...)` reach DuckDB's parser (`json_serialize_sql`). The recipe then
  shows the missing read; a `# reads: name` comment the researcher writes is one
  way to declare it.
- Perspective shows at most 50,000 rows, the pivot built-in's limit and the
  default `row_cap`. Server-side pivoting through the mapped spec is what "To
  code" gives; the viewer stays a client-side explorer.
- Perspective server mode and Arrow for every view stay deferred, as spec §16
  records.
- Inventory repeated recipes before adding workflow parameters or shared metric
  definitions. Keep formulas in plain Python until examples establish common
  input, output, calendar, weighting and missing-data rules.
- Evaluate reusable time comparisons against repeated research workflows.
- Evaluate dimension drilldown against repeated research workflows.
- Evaluate filter bookmarks against repeated research workflows.
- Assess financial-data adapters after their source contracts are specified.
- Define discoverable parameter schemas after their input contracts are
  specified.
- Load Highcharts modules such as indicators and annotations: only
  `highstock.js` loads. A list of entry files per library could add them.
- Configure SciChart 3D and a wasm fallback: the loader points `wasmUrl` at
  `_wasm/scichart.wasm` and nothing else.
- Export a single view with `quarry projects export`, and import a `.ipynb`.
  Neither is in the spec.
- Keep TIMETZ offsets in JSON rows.
- Smoke-test `sql()` against the firm's SQL Server with `VARCHAR(MAX)` columns,
  which may need arrow-odbc's `max_text_size`.
- Merge canvas layout writes: `CanvasPage` sends the whole card list from its
  own copy of the layout, half a second after a drag, so a write sent after a
  pin made elsewhere drops that card. A `set_canvas` that takes positions by
  view, with Remove its own request, or that refuses a stale write would cover
  every writer.
- Check that the host's `frame-src 'self'` stops a view frame's own navigation
  in Firefox and Safari; the Playwright test runs Chromium only.
- Review the chart built-ins' visuals and accessibility, which no Stage 5 review
  covered.
- Tidy Stage 5 code: `to_code` builds the importable projection twice per
  relation and runs `_imported_names` twice per polars spec, and
  `_imported_names` repeats the filter rendering's literal coercion; the Arrow
  cache keeps both the base64 and the decoded buffer; `PerspectiveViewer` writes
  `latest.current` during render, as the plan wrote it; `tidy._binds` accepts a
  recipe whose only mention of `df` is an attribute store or `del df["k"]`,
  which validation still catches; and `@types/d3-selection` resolves to 1.0.10
  through Perspective, hidden by `skipLibCheck`.
- Close Stage 5 web and browser test gaps: the Perspective cache-hit test checks
  React's row count, not the viewer's table. `mount.queries.test` leaves roots
  mounted. The ECharts browser assertion passes with zero points, and the Plotly
  one depends on the plot's width. OHLC has no non-zero-offset or microsecond
  case, and no browser test loads Highstock or SciChart. No automated test loads
  an all-null, Float16 or extension column into Perspective itself;
  `test_arrow.py` checks only the Arrow types.

## Open questions

- **JSON contract for the Stage 3 renderer**: decimals arrive as exact strings,
  so every sum over integers of up to 64 bits is a string, while a 128-bit sum
  is a number. A Map is an object when its key type allows one and no value
  needs converting, such as Binary to base64; otherwise it is a list of
  `{key, value}` entries, and integers above 2^53 are numbers JavaScript rounds.
  Options: keep these and parse by schema dtype, or send large integers as
  strings. Arrow is no way out: it casts decimals, UInt64 and 128-bit integers
  to Float64 for Perspective.
- **Naive timestamps and offset strings**: keep DuckDB 1.5.6's per-unit rule,
  where only nanosecond columns convert an offset to UTC, or pick one rule for
  every unit? The current rule follows DuckDB's cast, which an upgrade could
  change.
- **Restart UX**: restart always works, and it kills a running step. When the UI
  offers or forces a restart, and what the researcher sees meanwhile, is open.
- **What a missing pivot `config` means**: `PerspectiveViewer` treats a missing
  `config` as "leave the layout alone", so scrubbing to a snapshot from before
  the first layout keeps the later one. Treating it as "default layout" would
  call `reset(true)`, which also clears expressions, column styles and theme.
  It would change what `config={undefined}` means for agent-written views, and
  its echo writes view state, adding a snapshot that moves the scrubber off the
  pick. Which should a missing config mean?
- **When paged sorts get a tie-breaker**: DuckDB's parallel `ORDER BY` returns
  rows with tied keys in a different order each run, so a page of ungrouped rows
  can skip or repeat one. Sorting next by every remaining column fixes it, at
  the cost of a full sort. Add it always, only when a spec sorts, or only when
  it pages with an offset?
- **Which code a busy session's component save returns**: `POST /components`
  answers a busy session with 409, the code an existing id gets, though its
  message says the session is busy. Keep 409, or move it to another code such
  as 503?
- **How long recipe validation may run**: `validate_recipe` waits on the
  scratch kernel with no deadline, and Python execution has no timeout by
  design, so a recipe that hangs hangs the save request, which is synchronous
  so that it can show a saving state. The session stays usable, since the hold
  is released first. Give validation a deadline, and how long, when a slow but
  valid recipe would then fail its save?
- **An empty provider turn**: Anthropic can end a turn with no content, so a
  reply with a stop reason but no text or tool calls may be a real answer or a
  malformed body, and an OpenAI message with neither is just as ambiguous. Both
  adapters read it as a turn that ended. Treat it as an error, or keep it as a
  turn that ended?
- **What a frame reload does to a pick**: a frame reload mounts the view on the
  latest snapshot while the scrubber and the step actions keep an older pick.
  Drop the pick on a reload, which fits "every mount starts from the latest", or
  send the picked state as a restore after the mount, which keeps what the
  researcher chose but has to win over the mount's own report?
- **How deep the cache scan looks**: `scan_layout` reads a dataset's directory
  and its first-level partitions only, so a dataset whose parquet files sit only
  in nested directories not named `key=value` is hidden. List it by walking the
  tree, which can mean thousands of entries on every prompt, or keep requiring
  files at the top or a `key=value` layout?
- **Live provider calls**: neither adapter has called its real API. Whether the
  Anthropic API accepts `fallbacks="default"` with the
  `server-side-fallback-2026-07-01` beta, and whether `gpt-5` is the right
  OpenAI model name, is unverified. `tests/agent/test_live_providers.py` checks
  both once keys are set. It does not check that later calls in a step report
  `cache_read_input_tokens` above zero.
- **Exact class-body lineage**: keep over-reporting class-body reads, or add
  execution-order analysis covering conditionals, loops, `del` and `try`?
  Over-reporting adds recipe dependencies but never drops one.
- **Result streams on the shared connection**: should the kernel protect result
  streams left open across steps from later queries, or only document the limit?
  Neither option has been evaluated.
- **Reusable workflow inputs**: which recurring research question should accept
  a replacement universe, date range and benchmark first? Choose its calendar,
  alignment, output names and live versus pinned refresh behavior before
  extending save and recall.
- **Recipe validation**: validation currently proves matching schema and row
  count. Whether it should compare values, a sample or source identity needs a
  product decision, especially when live recall refreshes data.
- **Session-prefix copying**: branching remains deferred and sessions stay
  linear. Is a new session rebuilt through a completed step with current inputs
  sufficient, or are immutable historical inputs required? Replay skips
  interrupted runs, can repeat external writes and reads mutable pinned paths;
  copying a namespace cannot restore arbitrary process state.
