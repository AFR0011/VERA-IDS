# C04 post-seal continuation

The original paired run completed all four 300-tree RF fits and both complete
validation searches. Both constructions selected feasible operating points.
The paired seal is
`acac6822da94383343befa053e9fc248dd13515f2b9840e1fa6fdb0b3a78a7ec`.

The first post-seal diagnostic stopped after the artifact monitor reported a
redirect while scanning temporary files. Inspection of the stopped directory
found no reparse points. A check-then-resolve race on a disappearing SQLite
scratch entry is consistent with the stop. The monitor now treats a vanished
entry as transient and still fails on a present symlink, junction or any
other telemetry error. The original stop and failed resource evidence remain
unchanged.
Windows job-list entries are checked against process handles so an exited
process is distinguishable from a surviving worker or descendant.

The user's continuation on 2026-12-04 advances the already authorized pair.
Its original supervisory time window expired, so run one separate post-seal
successor with a 105-minute overall deadline, 30 minutes per diagnostic and
20 minutes per evaluation. Keep the original observed RSS, polling, disk and
artifact limits. Verify the original environment, definition, paired seal and
checkpoint hashes. Reuse the original fit, selection and input bytes in a
read-only role. The successor writes only new diagnostic and test checkpoints
in its own exclusive directory. No model fit, threshold selection, campaign
launch or widening of test populations belongs to this continuation.
