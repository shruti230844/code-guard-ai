# CodeGuard AI: evaluation of the static impact analysis

All numbers below are copied from the result files in `evaluation/results/`; nothing is estimated.

## Method

Ground truth is what really happens when a repository's own test suite runs. `evaluation/codeguard_tracer.py`
is a pytest plugin that records, for code inside the repository only:

* **runtime call links**: function A called function B;
* **test coverage**: test T executed function F.

`evaluation/codeguard_eval.py` builds CodeGuard AI's static graph for the same checkout and compares:

| Measure | Definition |
|---|---|
| Call-link recall | static links that also happened ÷ links that happened |
| Observable precision | static links that happened ÷ static links whose two ends both ran (a link between functions that never ran can be neither confirmed nor refuted, so it is left out rather than counted as wrong) |
| Test-selection recall / precision | for every repository function executed by the tests: the tests CodeGuard AI recommends (test functions among its callers, any depth) vs the tests that really executed it. *Macro* = average over functions; *micro* = pooled over all (function, test) pairs |
| Functions with a correct test | share of functions for which at least one recommended test really executes them (what matters in CI: "will something catch a break here?") |
| Impact recall / precision | non-test callers up to 3 levels: predicted vs runtime |

HTTP links (a test-client request matched to a route handler) are indirect by nature: the runtime trace shows the
web framework, not the test, calling the handler. They are counted separately (`http_links`) and left out of the
call-link figures; they do count for test selection, which is what they are for.

Reproduce:
```powershell
.\.venv\Scripts\python.exe -m evaluation.codeguard_eval --repo . --name shruti230844/code-guard-ai --out evaluation\results\codeguard_eval_self.json -- tests
```

## Results: CodeGuard AI's own repository

Python. Baseline: 692 static functions (127 tests), 141 tests run, 568 functions executed.
After: 704 static functions (128 tests), 142 tests run, 580 functions executed.

| Measure | Baseline (`codeguard_eval_self_baseline.json`) | After improvements (`codeguard_eval_self.json`) |
|---|---:|---:|
| Runtime call links | 855 | 877 |
| Call-link recall, certain links | 75.32% | **81.64%** |
| Call-link recall, certain + name-matched | 90.29% | **93.50%** |
| Observable precision, certain links | 89.82% | **90.29%** |
| Observable precision, name-matched links | 79.01% | 68.87% |
| Test selection recall (macro) | 37.54% | **84.49%** |
| Test selection recall (micro) | 24.55% | **56.34%** |
| Test selection precision (macro) | 72.43% | 71.24% |
| Test selection precision (micro) | 65.63% | 55.69% |
| Functions with at least one correct recommended test | 58.28% | **91.59%** |
| Impact recall, callers ≤ 3 levels (macro) | 84.22% | **87.64%** |
| Impact observable precision (macro) | 78.84% | 75.93% |

(The improvements added one test, so the two suites differ by that test.)

### What the baseline showed, and what changed

The links the baseline missed fell into three groups, each fixed and covered by tests in
`tests/test_dependencies.py::test_types_properties_and_http_routes`:

1. **Calls on typed variables**: `access.info()` where `access: RepoAccess`, `r = Repo(...)`, `self.repo = GitRepo(...)`.
   The analyzer now infers receiver classes from parameter annotations, constructor assignments, `with` targets and
   instance attributes, and resolves those calls as *certain*.
2. **Property reads**: `settings.allow_local_repos` runs a `@property`; reads of repository properties now count as calls.
3. **Tests that reach API handlers over HTTP**: `client.post("/analyze")` is matched to the route
   `POST /analyze` (including `APIRouter(prefix=...)`), which raised test-selection recall the most.

Trade-off, reported rather than hidden: matching requests to routes adds tests that call an endpoint whose handler
does not always reach the changed function (different branches), so **test-selection precision fell** (micro 65.6% →
55.7%) while recall more than doubled. For pre-merge test selection, missing a relevant test is the costlier error,
so the higher-recall setting is kept; every such link is labelled *matched by name/URL* in the UI.

### Remaining misses (from `examples_missed_links`)

Calls through dependency injection and test doubles (`run_job` calling whatever indexer factory a test installs),
functions returned from factories (`_js_info_factory(...)` returning `make`), and callbacks passed as arguments to
code outside the repository. Static analysis cannot see these without running the code.

## Limits

* One repository so far, written in Python. JavaScript/TypeScript analysis is tested on fixtures
  (`tests/test_dependencies.py`), not yet on a real code base.
* Test suites exercise only some paths; functions the tests never run are excluded from every figure.
* Other repositories (more dynamic dispatch, plugins, metaprogramming) will score differently. Third-party
  repositories are evaluated only inside the Podman test sandbox (running their test code on the host is not
  allowed); Podman was not installed on the development PC when this report was written, so those runs are pending.
* "Manually verified" ground truth was not produced: the ground truth here is objective (runtime traces), not a
  human review.
