
For concurrent tests, coordinate deterministically with explicit signals, not
sleeps. Bound waits and clean up spawned tasks even when assertions fail.
