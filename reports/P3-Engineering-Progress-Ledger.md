# P3 Engineering Progress Ledger — Magnitude Next

## Frozen handoff

- Repository: `czp3200-code/magnitude-next`
- Original audit commit: `96a0881410e47d3c5573d8ed1cc0d2140c4f6f69`
- Target baseline: `07b8ece2003e08751be27d991d5c769d874ee8c2`
- Repair branch: `fix/p3-reactor-teardown-lifecycle`
- Source-audited HEAD for this entry: `76a1918bc84650bf069c238a15d900e176134431`

This ledger is an evidence log, not an acceptance declaration. P3 remains NOT COMPLETE until every required source audit, independent repair commit, and exact-SHA cloud CI verification is complete.

## 2026-12-12 — MemoryGate unknown-error fault isolation (source audit)

### Scope

First task in the current handoff: trace unknown CUDA event-query and uncertain-submission failures through the production MemoryGate, define fail-fast behavior without releasing resources whose device completion is unknown.

### Source evidence at HEAD 76a1918bc84650bf069c238a15d900e176134431

1. `inference/seismic/backends/cuda/src/driver.rs`
   - Lines 25–45: `DeferredFlightDone = Box<dyn Fn() -> bool + Send>` and `MemoryGateState` track active host-gated flights, unreleased owners, deferred predicates, and memory-change waiters; there is no persistent fault/error field.
   - Lines 69–89: `prune_deferred_locked` executes each boolean predicate while the MemoryGate state mutex is held. A false result is retained without distinguishing Pending from an unknown driver error.
   - Lines 120–165: `HostGatedFlightGuard::release_when` transfers the permit into a deferred predicate; ordinary guard Drop decrements the active count.
   - Lines 489–515: `classify_event_query` already distinguishes Complete, Pending, DeviceLost, and UnknownError. `event_query_terminal` collapses the last two nonterminal outcomes (Pending and UnknownError) into `false`.
   - Lines 1179–1217: `changing_memory` waits indefinitely when active flights remain and there are no deferred predicates; with deferred predicates it polls on a 200-microsecond timed wait. There is no error/fault exit.
   - Lines 1219 onward: `begin_host_gated_flight` also waits without a persistent fault check.
   - Lines 4461–4480: unit coverage checks classification only; it does not prove MemoryGate waiter wakeup or error propagation for UnknownError.

2. `inference/seismic/backends/cuda/src/direct.rs`
   - Lines 2534, 2753, 2902, and 2978 transfer host-gated permits using `event_query_terminal(done.query())`; the callback interface therefore discards the actual `DriverError`.
   - Lines 386–435: production `BackendIssuedResources::drop` quarantines graph executables and intentionally forgets the host-gated guard and event owners when issuance may have occurred without a safe completion fence. It does not mark the MemoryGate as faulted or notify its waiters of an error.
   - Lines 2990–3009: the no-sync failure path likewise forgets the host-gated permit and quarantines graph executables.
   - Lines 4750–4904: the CPU-only P3 integration test proves that the real waiter remains blocked after a SubmittingUnknown unwind. Test-only teardown later releases the deliberately retained permit so the test can join. This proves conservative retention, not fail-fast behavior.

3. `inference/seismic/backends/cuda/src/executor.rs`
   - Lines 30–55 and 96–160: EventPool checks active host-gated flights before destroying overflow events.
   - Lines 174–217 and 248–273: stream-sync pool classifies event query outcomes; UnknownError is retained with Pending in the in-flight list. This is conservative for event ownership but does not report a persistent MemoryGate fault.
   - Lines 430–456: Device exposes infallible `begin_host_gated_flight` and `drain_host_gated_flights` wrappers.

4. Additional `changing_memory` call sites were found in `registered.rs`, `peer.rs`, and multiple CUDA driver operations. These callers must be included if the gate APIs become fallible; teardown/drop paths need explicit quarantine-safe handling rather than silently ignoring the fault.

### Confirmed gap

The existing design correctly fails closed for resource release: an unknown event-query result does not retire the host-gated permit. However, it has no fault channel. An unknown query can therefore leave memory-changing waiters polling forever; an uncertain submission can leave them blocked indefinitely on a forgotten permit. The current P3 test intentionally asserts the latter blocked state.

### Design direction — not yet implemented

- Preserve the full poll outcome: Complete, Pending, terminal device loss, or UnknownError carrying the original `DriverError`. Do not reduce UnknownError to a boolean.
- On UnknownError, atomically record a persistent per-device MemoryGate fault with the first error and flight identity; retain the corresponding deferred event/owner and keep the active-flight accounting nonzero. Never free or destroy resources whose completion is unproven.
- Mark the gate faulted on a production SubmittingUnknown / IssuedUnfenced quarantine path when it owns a host-gated permit. Retain/quarantine the permit and associated events/executables exactly as required for safety.
- Wake all waiters on fault. Existing and new memory-changing operations and new host-gated flights must fail fast with the stored cause; they must not wait indefinitely or bypass the fault.
- Keep `has_active_host_gated_flight` conservative: a faulted gate must continue to report active/unsafe so EventPool destruction remains deferred.
- Do not invoke CUDA event-query callbacks while holding the MemoryGate state mutex. Use single-poller ownership plus stable flight IDs/generations, poll outside the mutex, then reconcile outcomes under the mutex. Drop only completed/terminally-lost owners outside the mutex; move unknown owners into quarantine without dropping them.
- Propagate the typed fault through `Context`, `Device`, and all fallible call sites. Drop paths must preserve safety and must not panic during an existing unwind.
- Replace the current “waiter remains blocked” expectation with deterministic CPU-only tests proving: Pending still waits; Complete and terminal device loss retire safely; UnknownError stores the original cause, quarantines ownership, wakes existing waiters with an error, and rejects new entrants immediately; uncertain submission quarantine also faults/wakes the gate; no quarantined resource is dropped; and polling is not performed under the gate mutex.

### Constraints

- Follow root `AGENTS.md` and `inference/AGENTS.md`: fix the system, keep ownership singular, preserve correct-by-construction invariants, and satisfy denied Clippy lints.
- No Windows `cargo test`. Do not weaken Clippy or broaden test suites without a decision need.
- Do not repeat CI already proven for an earlier exact SHA. Any new repair must be validated against its own exact commit SHA.
- No production baseline mutation; no premature P3 acceptance.

### Status

- Source audit: COMPLETE for the MemoryGate paths listed above.
- Failure model and design direction: RECORDED; implementation review still required.
- Code changes / repair commit: NONE in this entry.
- Cloud CI for source-audited SHA `76a1918bc84650bf069c238a15d900e176134431`: push and pull-request workflow-run lookups returned no runs; no PR was found for this repair branch. This is not a CI pass.
- P3: NOT COMPLETE.
- Next: implement the smallest coherent typed-fault/quarantine change, update this ledger with the independent repair SHA, then verify cloud CI for that exact SHA before moving to EventPool.


## 2026-12-12 — MemoryGate implementation readiness revalidation

### Remote baseline verification

- Repository: `czp3200-code/magnitude-next`.
- Branch: `fix/p3-reactor-teardown-lifecycle`.
- Branch HEAD verified through GitHub matching-refs and commits APIs: `68f77d7905bb4bc287f9709cc026cb6a3bec2080`.
- The commit's parent is `76a1918bc84650bf069c238a15d900e176134431`; the commit records the source audit and does not modify production code.
- Repository write permission is available.
- No branch reset or production-code mutation was performed during baseline verification.

### Additional source evidence at frozen HEAD 68f77d7905bb4bc287f9709cc026cb6a3bec2080

1. `driver.rs`
   - Lines 25–100: deferred completion is still a boolean closure and is polled by `prune_deferred_locked` while the gate mutex is held. There is no stored fault or quarantine collection.
   - Lines 1179–1255: `changing_memory` and `begin_host_gated_flight` are infallible and have no fault exit.
   - Lines 1584, 1803, 1945, 3078, 3326, and 3462: memory-changing paths are entered from allocation/creation operations.
   - Lines 1856, 2028, 3267, 3393, 3518, 3530, and 3559: teardown/drop paths also enter the gate and require explicit fail-safe handling if the gate becomes faulted.
   - Lines 4323–4445: CPU-only tests cover normal deferred wakeup, reentrant acquisition, and forgotten permits, but not persistent fault propagation.

2. `direct.rs`
   - Lines 386–435: `BackendIssuedResources::drop` is generic over its host-gated owner and intentionally forgets the permit and events for uncertain issuance. A production fault transition must be integrated into this shared ownership seam, not only added to one launch error branch.
   - Lines 2511–2534, 2717–2753, 2842–2902, and 2978: all event-backed release paths currently reduce the event query to a boolean terminal predicate.
   - Lines 4750–4904: the existing SubmittingUnknown integration test asserts that the waiter remains blocked and uses test-only permit release for teardown. This assertion must be replaced by a bounded error-delivery assertion while preserving the resource-retention assertions.

3. `executor.rs`
   - Lines 430–456: Device exposes infallible host-gated acquisition and memory-drain APIs. These wrappers must carry the fault outcome rather than hiding it.

4. `registered.rs`
   - Lines 89 and 146: allocation and unregistration both enter the gate. The unregistration helper already has a boolean fail-safe seam that can retain the host pages when teardown cannot safely proceed.

5. `peer.rs`
   - Lines 83, 302, 370, 433, 802, 866, 941, 957, 1011, 1295, and 1445: peer allocation, mapping, module, graph, and teardown paths use the gate. Several are Drop implementations and must quarantine or retain their underlying mapping/handle on a gate fault.

### Implementation constraints refined

- The gate API change cannot be applied mechanically: all fallible creation paths must propagate the typed fault, while Drop paths must retain/leak unsafe resources without panicking.
- Deferred event queries must execute outside the gate mutex. A single-poller state transition is required so concurrent waiters cannot poll or retire the same flight twice.
- A pending query must retain its flight without faulting; Complete and documented terminal device loss may retire it; UnknownError must preserve the original `DriverError`, quarantine the associated completion owner, and notify all waiters.
- Uncertain submission must fault the gate before the host permit is intentionally retained.
- The old CPU-only blocked-waiter expectation is obsolete and must be replaced with deterministic fail-fast and no-drop assertions.

### Session outcome

- Task 1 — remote branch and frozen HEAD verification: COMPLETE.
- Task 2 — cross-module MemoryGate caller and regression-test inventory: COMPLETE.
- Production source changes: NONE.
- Repair commit: NONE.
- CI: not run for this session; no production repair SHA exists to validate.
- P3: NOT COMPLETE.

### Execution environment limitation

The connected GitHub interface permits source inspection and repository writes, but this session has no working local checkout/build runner: a direct repository clone failed because the execution environment could not resolve `github.com`. The project instructions require compile/test evidence before landing inference changes. Therefore no uncompiled production patch will be pushed merely to satisfy a commit count. The next implementation step requires a working project checkout or an equivalent repository-connected build runner; then implement the typed fault/poll-outside-lock state machine, update every listed call site, and run the narrow CUDA crate checks before committing.



## 2026-12-12 — MemoryGate source revalidation at 8fb707a

### Verified remote baseline

- Repository: `czp3200-code/magnitude-next`.
- Repair branch: `fix/p3-reactor-teardown-lifecycle`.
- Branch HEAD: `8fb707a153cef539770facbdd0d486580c0933d1` (GitHub branch ref and recursive tree both resolve to this SHA).
- The HEAD commit changes only this progress ledger; no production source has been changed in this round.
- Frozen audit commit `96a0881410e47d3c5573d8ed1cc0d2140c4f6f69` and target baseline `07b8ece2003e08751be27d991d5c769d874ee8c2` remain untouched.

### Current source evidence at exact HEAD 8fb707a153cef539770facbdd0d486580c0933d1

1. `inference/seismic/backends/cuda/src/driver.rs`
   - `DeferredFlightDone` remains `Box<dyn Fn() -> bool + Send>`; `MemoryGateState` has no persistent fault/error field or explicit quarantine collection.
   - `MemoryGate::prune_deferred_locked` still invokes each completion predicate while the gate state mutex is held. The bool result cannot preserve the original `DriverError` or distinguish Pending from UnknownError.
   - `HostGatedFlightGuard::release_when` still stores that bool closure and immediately prunes under the same lock.
   - `classify_event_query` does distinguish Complete, Pending, DeviceLost, and UnknownError, but `event_query_terminal` reduces this to a bool and treats only Complete/DeviceLost as terminal. The UnknownError payload is discarded by the completion callback interface.
   - `Context::changing_memory` still has no fault exit: with deferred flights it polls on a 200-microsecond timeout; with an unreleased permit and no deferred predicate it waits indefinitely.
   - `Context::begin_host_gated_flight` likewise waits without checking a persistent fault. The test-only `release_one_forgotten_flight_for_test` exists specifically to release an intentionally leaked permit during teardown.

2. `inference/seismic/backends/cuda/src/direct.rs`
   - `BackendIssuedResources::drop` still quarantines the graph executable and calls `mem::forget` for host-gated permit and event owners in SubmittingUnknown / IssuedUnfenced / FencedInFlight states. It does not mark MemoryGate faulted or wake waiters with the originating failure.
   - The CPU-only SubmittingUnknown integration test still asserts that the real `changing_memory` waiter remains blocked after unwind; test teardown later releases the retained permit. This proves resource retention, not fail-fast behavior.
   - Event-backed release paths still pass bool-returning `event_query_terminal(done.query())` predicates to `release_when`; the typed driver error is not propagated into MemoryGate.

3. `inference/seismic/backends/cuda/src/executor.rs`
   - Device's `begin_host_gated_flight` and `drain_host_gated_flights` wrappers remain infallible and cannot expose a persistent MemoryGate fault.
   - EventPool's active-flight protection remains conservative, but does not provide the required fault propagation.

4. Repository build instructions
   - Root `AGENTS.md` requires narrow, decision-driven checks and denied Clippy lints must remain satisfied.
   - `inference/AGENTS.md` requires `mrig check` / Clippy acceptance before landing inference changes and prohibits bypassing the prescribed check discipline.
   - CUDA crate manifest is `inference/seismic/backends/cuda/Cargo.toml`; workspace manifest is `inference/Cargo.toml`. A CPU-only focused test path must be selected from the actual test names once a runnable checkout exists.

### Round result

- Task 1 — source revalidation of MemoryGate, uncertain-submission Drop, Device API and existing CPU-only regression expectation at the exact current HEAD: COMPLETE. The prior gap remains present; no claim of repair is made.
- Task 2 — executable workspace/build environment: BLOCKED. A shallow clone of the exact repair branch was attempted from the session runner, but failed before checkout because DNS resolution for `github.com` failed (`Could not resolve host: github.com`). No local checkout, Rust build, or test was therefore available. GitHub's source API is sufficient for inspection but is not a compiler/test runner.
- Production code changes: NONE.
- Production repair commit: NONE.
- Exact-SHA cloud CI: GitHub Actions lookups for both `push` and `pull_request` events on `8fb707a153cef539770facbdd0d486580c0933d1` returned zero workflow runs. No PR was found for the repair branch. This is NOT a CI pass and no prior SHA's CI is being reused.
- P3: NOT COMPLETE.

### Next handoff

1. Obtain a working repository checkout/build runner pinned to `8fb707a153cef539770facbdd0d486580c0933d1`; do not move or reset the repair branch.
2. Implement the smallest coherent persistent typed-fault state, preserve the first original `DriverError` and flight identity, and move event polling outside the MemoryGate mutex with single-poller/reconciliation ownership.
3. Integrate faulting into the production uncertain-submission quarantine seam while retaining unsafe permits/events/executables; make fallible entrants fail fast and make Drop paths non-panicking and fail-safe.
4. Replace the blocked-waiter CPU-only expectation with bounded error-delivery, original-error, no-drop/quarantine and lock-not-held-during-poll tests.
5. Only after narrow compile/tests and denied Clippy pass, create an independent production repair commit, then verify cloud CI against that exact new SHA and append the evidence here.



## 2026-12-12 — Executable workspace attempt and CI capability check

### Frozen source and branch state

- Repository: `czp3200-code/magnitude-next`.
- Production source baseline remains `8fb707a153cef539770facbdd0d486580c0933d1`.
- Repair branch: `fix/p3-reactor-teardown-lifecycle`.
- Current branch HEAD before this ledger entry: `b325e8256bc998e9a17395f1eb4a519870981991`.
- The immediately preceding ledger-only commit is a documentation change; it is not a production repair and does not move the source baseline.

### Task 1 — establish an executable source workspace

Status: BLOCKED, with environment evidence recorded.

Actions and observations:
1. Attempted a shallow, single-branch clone of the repair branch:
   `git clone --filter=blob:none --no-checkout --single-branch --branch fix/p3-reactor-teardown-lifecycle https://github.com/czp3200-code/magnitude-next.git magnitude-next`.
   Result: failed before checkout with `Could not resolve host: github.com`.
2. Inspected the actual runner toolchain:
   - `git version 2.47.3` is installed.
   - `rustc` is not installed.
   - `cargo` is not installed.
   - DNS lookup for `github.com` returns no address.
3. Verified the repository-pinned toolchain from both `rust-toolchain.toml` and `inference/rust-toolchain.toml`: Rust `1.91.1`, minimal profile, `clippy` and `rustfmt`.
4. Re-read `AGENTS.md` and `inference/AGENTS.md`: inference changes require the prescribed `mrig check`/Clippy discipline; hardware checks and measurements go through `mrig`. No `mrig` runner or executable Rust toolchain is available in this session.
5. Inspected repository workflow definitions. The visible `phase-a2-production.yml` workflow is scoped to the unrelated branches `production/phase-a2-dual-guard` and `audit/phase-a2-1-panic-matrix-daa0be`; it is not an authorized validation route for this repair branch. The desktop-native workflow does not validate the CUDA MemoryGate paths.

No source files were changed, no patch was staged, and no production commit was created. The GitHub source API can provide read-only source inspection but cannot replace a local checkout/compiler/test runner. Proceeding with a production patch without the mandated build/test path would violate the project validation rules.

### Task 2 — exact-SHA CI status recheck

For source baseline `8fb707a153cef539770facbdd0d486580c0933d1`:
- Combined commit statuses: empty.
- Push workflow runs: empty.
- Pull-request workflow runs: empty.

For prior ledger commit `b325e8256bc998e9a17395f1eb4a519870981991`:
- Combined commit statuses: empty.
- Push workflow runs: empty.
- Pull-request workflow runs: empty.

These are no-record results, not successful checks. No CI pass is claimed.

### Round disposition

- Executable checkout/build environment: BLOCKED by DNS/network unavailability and missing Rust/Cargo.
- MemoryGate production implementation: NOT STARTED; deliberately withheld rather than pushing uncompiled code.
- CPU-only regression tests: NOT RUN; no runnable workspace/compiler.
- Production repair commit: NONE.
- P3: NOT COMPLETE.

### Next handoff — exact actions

1. Resume with a network-enabled checkout or an authorized connected runner that can clone `czp3200-code/magnitude-next` at `8fb707a153cef539770facbdd0d486580c0933d1`; verify `git rev-parse HEAD` before edits.
2. Install/use the repository-pinned Rust `1.91.1` toolchain with `clippy` and `rustfmt`; follow the repo's `mrig` check requirements.
3. Implement typed persistent MemoryGate fault state preserving the first original `DriverError` and flight identity; poll completion outside the gate mutex with single-poller ownership and reconciliation.
4. Integrate uncertain-submission faulting into the production quarantine/Drop seam while retaining all resources whose completion is unproven; ensure existing and new entrants fail fast and Drop never panics during unwind.
5. Replace blocked-waiter tests with CPU-only bounded error-propagation, original-cause, resource-retention, and lock-not-held-during-poll tests.
6. Run the narrow required compile/tests and denied Clippy checks before making an independent production repair commit.
7. Verify cloud CI/status for that exact production commit SHA, then update this ledger with actual results. Do not infer CI success from an empty status.
