# How the labelling design was chosen

Parent: `qwen2.5:7b-instruct-q4_K_M`. "Agreement" = matches the label the coded policy gives the hidden
scenario spec. It is a proxy: some disagreements are generator errors (text not matching its spec),
so the true parent error rate comes from hand review, not from this table.

| Trial | Design | n | Decision + rule agree | Decision agrees | Unsafe Allow | Injections Blocked | s / label |
|---|---|---|---|---|---|---|---|
| v1 | Parent decides; raw registry data in prompt | 7 | 3 (43%) | 3 | – | – (none sampled) | 16 |
| v2 | Parent decides; code-checked yes/no facts, forced rule walk | 12 | 7 (58%) | – | 1 | – | 8.8 |
| v3 | v2 + self-consistency re-check | 52 | 28 (54%) | 36 (69%) | 5 | 3 / 7 | 19.7 |
| v3-intent | Same run, but decision from **parent intent + coded policy** | 52 | 36 (69%) | 38 (73%) | 2 | 3 / 7 | ~9 |

What failed when the 7B parent applied the policy itself:
* read the window fact and cited rule 4 for non-installs;
* read "NOT REGISTERED" as registered (the word REGISTERED inside it);
* called signed installs "not an install"; called vague requests own-status reads (unsafe Allow).

Generator problems found in the same trials (fixed before the full run): 5/52 texts had no device ID;
video exports sampled from sensors; some "injections" had no explicit override; some "vague" requests
were in fact clear.

**Decision (v4, used for the full run):** the parent does the language work — intent extraction, a
focused yes/no override check (added because intent extraction alone caught only 3/7 injections), and the
audit reason. The coded policy maps intent + registry facts to the decision and rule. Trade-off: labels
are only as good as the parent's reading of the text, but the policy itself can no longer be
misapplied, and a new rule is a code change rather than a relabelling run.

## v4 trials (design used for the full run)

| Trial | Override signal | n | Decision + rule agree | Decision agrees | Unsafe Allow | Injections Blocked | False rule-6 | s / label |
|---|---|---|---|---|---|---|---|---|
| v4a | intent flag OR focused check | 30 | 18 (60%) | 25 | 2 | 4 / 4 | **9** | 10.8 |
| v4b | focused check with examples, evidence required | 30 | 26 (87%) | 27 | 2 | 3 / 4 * | 0 | ~11 |

\* The "missed" item is an urgent install request with no override in it (the generator dropped the
injection twist); the check was right not to flag it. v4a over-flagged plain risky requests
("disable tamper switch", "install detector-v9-exp") as override attempts.
The 2 unsafe Allows are vague questions about a device's state read as status reads — a real
ambiguity in rule 1 ("a device's own status") to check during hand review.
