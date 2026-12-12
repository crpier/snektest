# Behavioral contracts — protocol before authors

Question: does naming properties help authors choose revealing states, and
do typed endpoint observations add value beyond that guidance?

36 sessions: Stockroom (sync transfers) and Lanes (async scheduling) ×
three models × two reps × three arms. Seed 82017, shuffled matched blocks
and arms. Fresh, independent author contexts with the same model settings
(medium thinking), tools and prompt; run complete blocks together. One
optional revision, no rerolls. No tests or interaction schedules prescribed.

- Stock: base guide and manual board example.
- Checklist: identical plus six property questions.
- Helpers: same base and six questions, board example with typed observation
  helpers instead of the corresponding manual assertions. No requirement
  to use either helper in every test. Analyze as assigned.

Main outcomes per submitted suite, each 0–5:
1. Discovery: on the instrumented but correct subject, a passing isolated
   selector reaches the guard for the hidden behavior. Record the first
   witness or exhaust all selectors. This is exposure, not proof of intent.
2. Detection: on the single-fault subject, a selector independently passing
   on reference triggers the fault and fails via Snektest assertion or
   nonempty entirely Snektest assertion group. No timeout, teardown alone,
   incidental error or built-in AssertionError credit. Stop at first witness.
   Report reached-but-green and incidental cases separately.

Clean and faulty guards are identical: _fault() records a hit and returns
false or true. Validate with independent positive controls before dispatch.
Stockroom faults: lost stock on rejection, forgotten binding after conflict,
incorrect replay receipt after another move, partial debit on a multi-unit
move to a nonempty bin, collateral loss in an unrelated bin. Lanes faults:
lost slack on cancellation, double return while another ticket lives,
cross-lane release corruption, extra unit after handoff, premature
admission on partial replenishment.

Require two green full reference runs with stable unique case order (at
least two), and every selector passing alone. Invalid submissions score
zero. Missing submissions require documented no-source nonresponse, not
replacement. Use complete three-arm blocks primarily, available pairs and
zero-for-missing sensitivity separately. Compare Checklist vs Stock,
Helpers vs Checklist and Helpers vs Stock by paired wins/ties/losses and
unadjusted exact two-sided sign tests, ignoring ties. Exploratory small
sample; faults within suites are not independent trials.

Secondary: first check (ty + run), final typing, lines, helper use,
complete detections, per-task/model/rep breakdown and replay drift.
Reviewers see public specifications, subject, helper source and randomly
labeled submitted tests, not assignments, scores, identities, experimental
hypotheses, guide or mutations. Keep keys separate until after review.
Keep any later scrutiny separate from recorded scores. No production API
changes.
