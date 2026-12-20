# Workload files

A workload is a JSON file that pins the tasks for an A/B run. It is validated
before anything runs; a bad file is rejected with a message naming the task.

```json
{
  "name": "example",
  "margin": 0.1,
  "tasks": [
    {
      "id": "q1",
      "repo": "https://example.invalid/repo.git",
      "sha": "0000000000000000000000000000000000000000",
      "kind": "question",
      "prompt": "Which module parses the config file?",
      "answer": "config loader module"
    },
    {
      "id": "c1",
      "repo": "https://example.invalid/repo.git",
      "sha": "0000000000000000000000000000000000000000",
      "kind": "change",
      "prompt": "Make the parser accept empty files.",
      "hidden_tests": "hidden/c1",
      "test_cmd": ["python", "-m", "pytest", "-q"]
    }
  ]
}
```

Fields:

- `name`: label for the workload.
- `margin`: the pre-registered non-inferiority margin, a number strictly between 0 and 1. Required.
- `tasks[].id`: unique within the file.
- `tasks[].repo`: any git URL.
- `tasks[].sha`: the full 40 hex character commit to pin.
- `tasks[].kind`: `question` (requires `answer`, graded by token F1) or `change` (requires `hidden_tests` and `test_cmd`).
- `hidden_tests`: a directory, resolved relative to the workload file. It must exist when the workload is loaded (a missing one is rejected before anything runs). It is kept outside the clone until grading.
- `test_cmd`: the argv list run in the clone to grade a change.

The values above are placeholders. Real workloads use SHA-pinned public
repositories, including at least one documentation-heavy repository
(spec section 8.2, "Workloads").
