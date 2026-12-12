## Nonresponse handling (after dispatch, before scoring)

Four assigned sessions produced neither files nor checks. Keep the provider
failure and declined sessions in nonresponses.json, no retries or substituted
models. They are missing observations, not invalid submitted suites. Compute
main comparisons on complete three-arm blocks. Also give results on all
submissions, available pairs, and the conservative assigned denominator
(counting any missing submission as zero for that sensitivity only). An
actually submitted invalid suite still scores zero as planned. Reviewers
receive available suites only, with no description of missing sessions.
