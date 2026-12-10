# C04 post-seal monitor recovery

The first successor stopped at 116.712 seconds in the contiguous identity
diagnostic after another volatile artifact path was reported as redirected.
The stopped scratch held SQLite and its rollback journal. Both terminal
failures and scratch states are preserved. No post-seal scoring checkpoint or
diagnostic result was published.

A synthetic SQLite writer reproduced the mismatch on its rollback journal.
The journal had ordinary Windows archive attributes while live path
resolution returned a different path. This reproduced the false redirect
without accessing experimental data.

The recovered monitor counts file identities with lstat without opening or
resolving live files. It rejects symlinks and Windows reparse points before
descent, accepts transient disappearance and still stops on unexpected
telemetry errors. Resource accounting includes artifacts retained from both
earlier run directories. RSS, polling and disk guards are unchanged.

Recover only the post-seal phases in the already-open successor time window.
The incomplete contiguous diagnostic uses the remaining time from its
original 30-minute allocation. The original overall successor deadline
continues to bind later phases. The original paired seal, RF checkpoints and
validation decisions are verified and reused. No test outcome is used to
change policy. The frozen campaign scientific specification remains intact.
