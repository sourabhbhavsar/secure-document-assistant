# Threat model (M1 to M3)

## What we protect

Documents a user is not allowed to read: their content, title and existence. Also
passwords and tokens.

## Who we defend against

- A logged-in user trying to read another user's or another workspace's documents.
- Someone with no account.
- Our own mistakes: a new query, route or table that forgets a check.

## Leak paths

| # | Leak path | What stops it | Test |
|---|---|---|---|
| 1 | A user requests a hidden document by its id | One access rule; 404, the same as a missing document | `test_access.py::test_a_hidden_document_looks_exactly_like_a_missing_one` |
| 2 | A combination of roles, workspaces and visibility that nobody thought of | Comparison against a simple model of the rule | `test_leakage.py::test_no_user_ever_sees_a_document_they_may_not` |
| 3 | A query forgets the permission filter | Row-level security | `test_layers.py::test_database_filters_a_query_that_has_no_where_clause` |
| 4 | A pooled connection keeps the previous user's identity | The identity lasts one transaction only | `test_layers.py::test_identity_does_not_stay_on_a_pooled_connection` |
| 5 | The API connects with a role that skips the policies | The app role is not a superuser, cannot bypass, owns no tables | `test_database.py::test_app_role_cannot_bypass_row_level_security`, `test_threats.py::test_app_role_owns_no_tables` |
| 6 | A new table has no row-level security | Every table is checked | `test_threats.py::test_every_table_has_row_level_security` |
| 7 | A new route has no login check | Every route is checked | `test_access.py::test_every_route_needs_a_token_unless_listed_as_public` |
| 8 | A forged, expired or unsigned token | Signature, algorithm and expiry checks | `test_auth.py::test_untrustworthy_tokens_are_rejected` |
| 9 | A removed member uses a token that is still valid | Membership is read from the database on every request | `test_access.py::test_leaving_the_workspace_removes_access_at_once` |
| 10 | Login replies reveal which emails have accounts | One reply for every failure | `test_login.py::test_wrong_password_and_unknown_email_look_the_same` |
| 11 | Private text or secrets end up in logs | Only method, path, status and error type are logged | `test_threats.py::test_logs_hold_no_passwords_tokens_or_document_text` |
| 12 | A user adds a document as someone else, or to a workspace they may not write to | Core check, then a row-level security insert policy | `test_upload.py::test_database_refuses_an_insert_the_core_rule_should_have`, `test_upload.py::test_a_viewer_may_not_upload` |
| 13 | A file name chooses where the file is stored | The storage key comes from a new id | `test_upload.py::test_the_file_name_cannot_choose_the_storage_path` |
| 14 | A file is not what its name claims | Type and size checks on the content | `test_upload.py::test_bad_files_are_refused_and_nothing_is_stored` |
| 15 | A user reads the chunks of a hidden document | Row-level security on chunks follows the document's | `test_ingest.py::test_bob_sees_no_chunks_of_alices_private_file` |
| 16 | The worker, or the API, does more than its job | Separate database roles with narrow grants | `test_ingest.py::test_roles_cannot_do_more_than_their_job` |
| 17 | A user deletes a document they may only read, or cannot see | Core rule, then a row-level security delete policy | `test_delete.py::test_who_may_delete_in_code_and_in_the_database`, `test_delete.py::test_deleting_a_hidden_document_looks_like_deleting_a_missing_one` |
| 18 | A deleted document lives on in chunks, vectors or file storage | Chunks cascade with the row; the file is removed, with retries | `test_delete.py::test_delete_leaves_nothing_behind`, `test_delete.py::test_deleting_while_the_worker_is_embedding_leaves_nothing` |
| 19 | Duplicate detection reveals that another user has a file | Only your own uploads are compared | `test_retries.py::test_another_users_copy_is_not_revealed` |
| 20 | A document carries instructions meant for the model | Flagged for the owner. Containment at answer time comes in M3 | `test_injection.py::test_instruction_like_text_is_flagged` |
| 21 | Search returns a passage the user may not read | The permission rule is inside the search query; row-level security behind it | `test_leakage.py::test_no_user_ever_sees_a_document_they_may_not`, `test_search.py::test_bob_gets_nothing_from_alices_file_however_close_it_is` |
| 22 | Hidden documents crowd permitted ones out of the results | Filtering happens before ranking | `test_search.py::test_hidden_passages_do_not_take_up_places_in_the_results` |

## Gaps we know about

| Gap | Effect | Plan |
|---|---|---|
| `users` has no row-level security | The app role can read every email and password hash, so an injection flaw would expose them | Accepted for now: login must find a user before anyone is identified |
| The app sets the user id itself | Anyone who can run SQL as the app role can act as any user | Inherent in this design. Queries are built with bound parameters |
| No login rate limit | Passwords can be guessed repeatedly | M7 |
| No logout or token revocation | A stolen token works until it expires (15 minutes) | Accepted |
| The size limit applies after the request has arrived | A huge request can fill temporary disk, even without logging in | Limit it at the proxy in M7 |
| Stored files are not encrypted by the app | Anyone with the storage keys can read every upload | Keys stay in `.env`; storage listens on localhost only |
| The worker can read every document | A flaw in PDF parsing that runs code would expose all of them | It has no user data or token secret; sandbox it further in M7 |
| Anyone with the Redis password can add jobs | They can have documents processed again, but jobs are JSON and hold only ids | Listens on localhost only |
| Document text is sent to the embedding server | With a hosted provider, private text leaves your machine | The default is Ollama, locally; use only synthetic documents with a hosted one |
| A deleted file can be left behind | If storage and the queue are both down, only a log line records it | Accepted; a sweep could find orphans |
| Database backups keep deleted text | Erasure is not complete until backups expire | Set a backup retention in M7 |
| The injection check is a short list of English patterns | Rephrased or hidden instructions pass unflagged | It is only a warning; M3 must not rely on it |
| Uploads are not scanned for personal data | Private details are stored and indexed as they are | Access rules protect them; add a detector if needed |
| `/docs` is public | Anyone can see the API's shape | Revisit in M7 |
| Response timing | Differences in timing are not measured | Not planned |
