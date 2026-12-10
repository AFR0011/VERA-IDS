# C04 Windows worker teardown under Decision 44

## Finding

The V1 supervisor checked whether the worker's process handle had exited and
then rejected the phase on a single nonempty `job.pids()` sample. That check
could see a real, short-lived descendant during normal teardown. It did not
record the member identities, process-handle state over time, or Job Object
accounting at the stop. Cell `cell-06` exited with code 0, the monitor reported
active descendants, and forced cleanup was verified. There is insufficient
evidence to identify the member or establish whether it was already exiting,
healthy but still running, or affected by an ownership or accounting defect.
The worker log was empty. The original stop and disposition stand.

On the same host with the original supervisor, six trivial synthetic workers
exited cleanly. Four synthetic workers that deliberately left a brief Python
descendant reproduced `Worker exited with active descendants` on all four
runs. Each root returned 0 and cleanup completed. The bounded probe observed
Python and Windows console-host process classes only. These fixtures reproduce
the rejection predicate. They do not identify the original campaign member.

## Correction

The supervisor retains a process handle for every observed live job member,
checks that the handle refers to a member of this job, and keeps it until the
process signals termination. For a successful root exit, the supervisor samples
the same resource and ownership guards while it checks retained handles, the
kernel active count and the Job Object PID list. Acceptance requires a joint
empty observation before the earlier of the original phase deadline and two
seconds after entering settlement. Each observation records elapsed time and
counts, with no process IDs, paths or command lines. The same worker owns this
interval, so the scheduler cannot start another phase.

A live handle remains evidence of an active process even if its PID is missing
from a snapshot. Accounting disagreement, uncertain membership, telemetry
failure and a descendant that persists through the settlement window all
prevent acceptance. Termination after failure still runs through the Job
Object, with kill-on-close as the backstop. The supervisor records successful
cleanup only after the job and retained handles close. The existing runner
still requires the payload and its bound checkpoint before publishing a
supervised phase receipt. [Windows Job Object accounting](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_accounting_information)
[Windows job PID list](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_process_id_list)
[Process membership checks](https://learn.microsoft.com/en-us/windows/win32/api/jobapi/nf-jobapi-isprocessinjob)
[Process handle waits](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitforsingleobject)

## Evidence-reuse ledger

The original request, terminal and stop receipt were read-only. The manifest
still records **2 PASS, 6 BLOCKED, 52 NOT_RUN, 0 INFEASIBLE and 0 FAILED**, with
no common seal and no new test scoring.

| Evidence | Verification and disposition |
| --- | --- |
| Contiguous partitions 123 and 124 | Both manifest and supervised checkpoint bindings verified against the original source parts and offsets. |
| Cells `cell-01` through `cell-05` | Preparation, Stage 1, Stage 2, validation scores and selection verified for each cell. Their 25 phase receipts, plus the two partition receipts, retain the original request and dependency bindings. |
| Seed-123 Botnet pilots | Both original pilot imports, source manifests and paired seal verified. |
| `cell-06` prepare attempt | The payload and attempt receipt verify, but the job reported active descendants and there is no successful supervision receipt. The checkpoint remains unadopted. |

The local machine-readable ledger contains all 27 receipt, dependency and
payload hashes. SHA-256
`728370d7026c8f5ade210d6930403169e154cdccf40e6199aad9ee4d32e91f78`.
The original terminal SHA-256 is
`6c52c0b84ae6e0e2f908371a2145cba31587dcb60e3dfa6344f5d65ee8028346`.
The stop receipt SHA-256 is
`9d5e2f80cda8042bf54fab61ac16921ef23e3396ce0f0ec7a36e978790326fdd`.
The scientific freeze, assignment manifest, locked runtime, source manifests,
RF profiles and policy match V1. The terminal namespace remains closed.

## Verification

All **94 focused C04 tests passed in 179.97 seconds** on Windows. Coverage
included normal and delayed exit, persistent descendants, job accounting that
remains nonempty after a PID list clears, a live retained handle missing from
the list, deadline expiry, ownership loss, telemetry failure and cleanup or
handle-close failure. The integration fixtures rejected both a worker with
missing output and a worker that published output but left a live descendant.
Repeated reads reused the same successful supervised checkpoint. The
read-only audit rechecked the two pilot seals and all 27 original phase
receipts. Byte compilation, Markdown links and Git diff checks passed.

```powershell
$c04Tests = @(rg --files tests -g 'test_c04*.py')
$scratch = Join-Path $env:TEMP ('vera-c04-d44-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
$xml = '.release-audit/c04-campaign-verification/decision-44/focused.xml'
uv run --locked --no-sync python -m pytest -p no:cacheprovider -q --basetemp $scratch --junitxml $xml @c04Tests
```

The verification receipt contains the synthetic teardown observations and
their receipt hashes. SHA-256
`4d69dd2463fb2b1ed30ac17bc7162f22c9dfad1391460052b3bd5045639bfb5e`.

## Successor proposal for a separate decision

Propose one `c04-frozen-campaign-v1-successor-01` run within the remaining V1
overall window, conditional on its read-only import path and a new execution
plan passing Windows verification. The current runner refuses a terminal
V1 namespace. The successor must use a distinct namespace and bind the old
request, stop and terminal receipts, the verified 27 phase receipts, and both
pilot seals as immutable inputs. Validate the full dependency graph, code and
scientific compatibility before importing any completed phase. Original stage
receipts remain valid under their original request. Directly rebinding them to
a new request would break their integrity contract.

If those imports pass, schedule a new preparation of `cell-06` and finish
pretest work for the other remaining cells. Up to **53 cells still need
pretest execution** and **58 still await test scoring** under the common seal.
Four group-safe partitions remain to be materialized. Keep the original RSS,
disk, artifact and per-phase limits. The successor decision must explicitly
authorize a replacement `cell-06` preparation within its original per-phase
limit and V1's overall deadline of **December 8 at 15:01:54 Amman time**.
If the remaining window cannot support a verified launch, stop before launch.
Decision 44 grants neither a successor launch nor a new elapsed window.
