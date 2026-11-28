# Results

Result directories as `agentic-datacenter bench run` and `bench record` made them, kept here so that a result listed on [the page of enrolled systems](../docs/bench/participants.md) can be checked after the run's own artifacts have expired.

One directory per system and benchmark version: `results/<system>/<version>/`. Each holds the card (`result_card.json`), the decisions of every run (`decisions.jsonl`), the release check (`check.txt`), the summary (`summary.md`), the page (`report.html`) and the record of the commit and of the hash of every file (`provenance.json`), which the run attested.

```sh
uv run agentic-datacenter bench verify results/<system>/<version>
```

checks every file against the record. A directory here is a result of its own, with the seeds and length its card states; a season's result has thirty seeds. Nothing here is edited after it was made.
