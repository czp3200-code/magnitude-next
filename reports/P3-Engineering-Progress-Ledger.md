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
