# C04 overnight execution review under Decision 46

## Standby stop

`cell-12` Stage 1 had a one-hour phase window ending at **01:24:34 Amman time
on December 6**. Windows logged an idle standby entry at 00:52:23, a lid-related
standby entry at 00:52:37, and a power-source change with `AcOnline=false` at
00:52:43. A new Modern Standby interval began immediately after the switch to
battery. Windows logged an exit at 01:45:58. The supervisor observed a
3,045.156-second polling gap and stopped the worker at 01:45:59. Cleanup passed
and the fit produced no accepted checkpoint. Windows policy events establish
that the phase deadline expired during standby. They do not identify why AC
was lost. [Decision 45 continuity record](continuity/RECKONING_RESTART_HANDOFF_2026-11-25_v02.md)

`powercfg /a` identified network-connected S0 Low Power Idle and hibernate.
Traditional S3 is unavailable. The current Balanced scheme reports no AC sleep
timer, a 180-second DC sleep timer, and a lid-close action of **Do nothing**
for both AC and DC. The readback describes the current scheme. Kernel-Power
records the transitions during the run. The current override list is empty.
`powercfg /requests` and the two-day SleepStudy report each returned an
administrator-required error. Their output could not be collected in the
current session. Raw command results and the filtered event timeline are in
local Decision 46 audit evidence.
[Microsoft Modern Standby](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/modern-standby)
[Powercfg diagnostics](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/powercfg-command-line-options)

## Awake request and supervision

The campaign owner acquires a process-scoped `PowerRequestSystemRequired`
request through `PowerCreateRequest` and `PowerSetRequest` before scheduling
phases. It requires confirmed AC power before creating the request and
rechecks AC during supervision. It keeps the request active across the run and
clears it and closes its handle on release, including exception paths. There
is no display request or change to the machine's power scheme.

The guard compares a Windows uptime clock that includes sleep with one that
excludes sleep. If the difference increases by at least one second outside the
sampling bounds, the supervisor stops on the observed suspension. Existing
phase and campaign deadlines remain in force. Power loss and request or clock
telemetry errors also stop work. Windows can revoke requests when entering
user-initiated sleep, and lid closure and critical power events can still
interrupt execution. [Win32 power requests](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-powersetrequest)
[Windows interrupt time](https://learn.microsoft.com/en-us/windows/win32/sysinfo/interrupt-time)
[Scoped request implementation](../experiments/c04/power.py)

The host was on battery during the audit at 66%. The native campaign guard
refused entry. A separate sub-second, workload-free native test successfully
created, set, cleared and closed the real Windows request. Synthetic cases
exercise AC acquisition, AC loss, suspend detection, request and telemetry
failures and cleanup.

On retry at 03:57:38 Amman time, the native campaign guard acquired the
request on AC, verified 11 AC samples over 10 seconds, and released it
successfully. The retry ran without a worker. All 15 focused power tests
passed again in 4.70 seconds. Both `powercfg /requests` while the request was
active and SleepStudy still required administrator access. The native AC
retry receipt SHA-256 is
`9928fd57c86e660ae862efef69690bb55d333f9fba186f193bd68d6fd765cddc`.

## Focused verification

The complete Windows C04 synthetic suite passed all **121 tests in 192.24
seconds**, including 15 power tests. One test starts an owned synthetic worker,
injects AC loss, verifies process cleanup and a terminal stop receipt, and
checks that the phase remains unaccepted. The native API test and native DC
startup rejection also passed. The exact source hashes, focused test XML and
audit inputs are bound by local verification receipt SHA-256
`0db8756041c9f045c4ed325286835c7e53286439bb30ca9ca1f2c9d756db0e8a`.
The read-only reuse ledger SHA-256 is
`4ab462a01215b8a7cea4f3c52f2bdc3fbc84f971625743e197a14e91bce68e5a`.

## Hardware and measured utilization

| Item | Observed |
| --- | --- |
| CPU | Intel Core Ultra 9 275HX, 24 physical and 24 logical processors from Windows CIM |
| Memory | 15.44 GiB usable. A five-second snapshot without a C04 fit ended with 0.68 GiB available. |
| Storage | Healthy 1.024 TB NVMe SSD. The NTFS output volume had about 406.6 GiB free. |
| Current host activity | Five one-second host CPU samples averaged 25.6%, with a host sample peak of 28.7%. Individual core samples ranged from 0% to 89.1%. Host disk averages were 7.0 MB/s read and 2.4 MB/s write. |
| Historical campaign memory | Peak observed worker-tree RSS 1.82 GiB. Minimum sampled available host RAM 271 MiB. |
| Thermal and throttling evidence | Thermal-zone WMI access was denied. No Kernel-Processor-Power event 37 matched the V1 and successor interval. Thermal and power throttling during fits remain unmeasured. |

Historical fit receipts do not contain average or peak CPU utilization,
per-core scheduling, per-thread CPU time, concurrent process counts, or disk
throughput and I/O wait. The five-second snapshot reflects background host
activity and cannot establish utilization during fitting. Windows accounting
recorded three lifetime job members in each of 12 successful Decision 45 fit
phases. That count does not measure simultaneous child processes or RF worker
threads. The frozen estimator has `n_jobs=2`; its supervisor schedules one cell
phase at a time and monitors its whole process tree. The previous approved
memory, containment and checkpoint validation contracts were tested under this
configuration.

| Measured time | Contiguous Stage 1 | Contiguous Stage 2 | Group-safe Stage 1 | Group-safe Stage 2 |
| --- | ---: | ---: | ---: | ---: |
| Supervised phase, seconds | 1,913.76 | 132.72 | 1,287.59 | 99.67 |
| Matrix assembly, seconds | 50.81 | 43.08 | 10.33 | 6.27 |
| Fit through prediction witness, seconds | 1,859.88 | 88.64 | 1,274.48 | 90.63 |
| Save, reload and verification, seconds | 0.25 | 0.23 | 0.13 | 0.17 |

Contiguous figures are medians from 11 verified new-cell fits per stage.
Contiguous Stage 1 ranged from 784 to 2,412 seconds. Group-safe figures are
single pilot observations. The median paired outer overhead beyond the logged
fit body was 3.16 seconds for contiguous Stage 1 and 3.34 seconds for Stage 2.
That includes launch and supervision overhead. Fit and witness time dominates
the measured Stage 1 phase. The logs cannot isolate CPU saturation, scheduler
waiting or memory bandwidth inside that interval.

## Configuration comparison

The forecast applies measured contiguous medians to 18 remaining contiguous
pretests and the group-safe pilot profile to 29 remaining group-safe pretests.
It credits the completed `cell-12` preparation. The estimate uses each
construction's pilot diagnostic and scoring times for the 58 cells awaiting
post-seal work. Allow up to 1 hour 45 minutes for the seven remaining partition
activities, including four physical group-safe materializations. Successful
provisioning for the new group-safe seeds is still unmeasured.

| Option | Total with partition allowance | Interpretation |
| --- | ---: | --- |
| A. Serial with four RF workers | About 18 h 54 min in an idealized case | Assumes the measured fit-and-witness component halves and everything else takes the same time. CPU scaling, peak memory and numerical equivalence remain unverified. |
| B. Two independent pretest cells, two RF workers each | About 17 h 58 min in an idealized case | Assumes ideal overlap of all remaining pretest work. Partition work and all post-seal work remain serial. Concurrent memory, isolation, seal dependencies and deterministic reuse would require verification. |
| C. Serial with two RF workers | About 29 h 16 min on the historical profiles | Includes 27 h 31 min of observed-profile phase time plus the partition allowance. Current host activity and new group-safe seeds can change the actual duration. |

**Recommend C.** It preserves the verified execution policy. Two overlapping
fits would consume considerably more memory on a host that has already shown
low available RAM with one fit. Option A changes the resolved `n_jobs` field
and would need explicit execution-policy approval and equivalence checks.
Neither idealized comparison establishes a credible real throughput gain on
this host. An extra fit is unnecessary for the recommended contract. If a
future authorization includes performance observation, sample the first five
minutes of its already-planned Stage 1 fit at one-second cadence. Record the
owned job CPU and RSS, per-core host CPU, thread CPU times, job process counts
and available disk and frequency counters. Preserve timestamps and normalize
CPU percentages against the reported 24 logical processors. That scope
requires no extra model fit and can inform a later execution-policy decision.

## Reuse, remaining deadline and a single approval proposal

The read-only audit verified **59 supervised references**, comprising all 27
V1 receipts and all 32 Decision 45 receipts. Both terminal hashes and both
original Botnet pilot seals still verify. There are **11 completed pretest
selections**. The interrupted V1 `cell-06` preparation and the interrupted
Decision 45 `cell-12` Stage 1 attempt stay excluded. The newly supervised
`cell-06` preparation and the completed `cell-12` preparation are eligible.
References retain their exact original request, dependency, receipt and payload
hashes. No common seal or new scored cell exists.

A successor would need to start or finish pretest work for **47 cells**, with
46 preparations, 47 fits at each stage and 58 cells awaiting post-seal work.
V1 and Decision 45 retain **802,875,450 bytes** combined. Count those bytes
against the existing 20 GiB cumulative artifact cap. The original overall
cutoff is **December 8, 2026 at 15:01:54 Amman time**. The audit found roughly
59 hours remaining. The measured-profile estimate fits within that window at
audit time, subject to a fresh estimate and headroom check at launch.

> Approve one distinct successor within the original overall deadline. Bind
> both closed campaigns, the exact 59 verified phase references and the two
> pilot seals. Before launch, verify the cross-origin import through the real
> launcher, the unchanged freeze, cumulative artifact accounting, exclusive
> ownership, live awake-request acquisition on stable AC, and enough remaining
> time. Run serially with the frozen two-worker fits, current per-phase limits,
> 4 GiB observed worker-tree RSS ceiling, 30 GiB starting free-disk requirement,
> phase disk floors and 20 GiB cumulative artifact cap. Leave the lid open and
> allow the display to turn off. Recompute `cell-12` Stage 1 from its verified
> preparation under the same phase limit. Materialize only the four remaining
> group-safe partitions. Bind all required pretest dispositions into the common
> seal before any new test scoring. Stop on a power, deadline, integrity,
> supervision or resource failure.

The existing Decision 45 launch gate is specific to the one used successor.
The combined ledger verifies evidence eligibility. Cross-origin launch routing
and its synthetic integration gate remain part of the proposed next contract.
If updated time or power checks cannot support the run, stop before launch and
seek an explicit execution-window decision. Decision 46 grants no launch,
new deadline, real-data measurement fit or global Windows power change.
