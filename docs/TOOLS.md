# TOOLS: the agent's read-only tools

> Protected after Gate 1. Implemented in `src/appeals/tools.py`; `run_tool(name, input, call_no)` is the only entry point.

| Tool | Input | Returns |
|---|---|---|
| `get_denial` | case_id | Codes, denied amount, remittance date, today, appeal deadline, whether it has passed |
| `get_claim` | case_id | The claim without names, plus days from service to filing |
| `get_policy` | case_id | The policy in force on the service date: grounds and criteria |
| `list_documents` | case_id | Document ID, type, date, patient ID, author role; and the claim's patient ID |
| `get_document` | case_id, doc_id | One document's text, and days before the service |
| `lookup_code` | code_set, code | A short description in our own words |

1. Every property is required and every object is closed. Errors are outputs: `{"error": {"code", "message"}}` with `is_error`. Codes: `INVALID_INPUT`, `NOT_FOUND`.
2. Same input, same bytes. Nothing writes, opens a connection, or reads `label.json`.
3. Patients appear as IDs. Names never leave the generator.
4. Dates and amounts come from code: the deadline, the filing gap and the policy version are worked out here.
5. A misfiled document is returned as it is, with its own patient ID. The agent must notice; the grounding checker refuses any quote from it.
