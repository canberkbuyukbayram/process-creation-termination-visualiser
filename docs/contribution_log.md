# Contribution Log

| Date | Member | Work done | Commit / file |
| --- | --- | --- | --- |
| 2026-11-16 | Canberk | Repository setup and design decisions document | Initial project structure and design decisions |
| 2026-11-16 | Canberk | process_model.py, trace_example.csv, processes.csv (24 records), unseen_practice.csv, invalid/ (V1–V10), test_process_model.py (31 tests) | PR #1 (merged into main) |
| 2026-11-16 | Canberk | Details clarified during the model work were added to decisions.md (V5, error formats, ppid/original_ppid, new constants, data set results) | Update decisions.md with model clarifications |
| 2026-11-18 | Beray | simulation.py (Simulator, FCFS tick order, kill, I/O request, metrics, event log) and tests/test_simulation.py (F5–F8, I5–I7) | Add Simulator with FCFS tick order and tests |
| 2026-11-19 | Beray | PR #2 review fixes: timeline/cpu_timeline formats, LIMIT event and `finished`, 11 new tests (49 in total), decisions.md Section 8 notes, manual_trace.md template, log fixes | Store timeline per PID and add cpu_timeline and the other commits on the same branch (PR #2) |
| 2026-11-20 | Zeynep | UI sketch and flowcharts (CP2), main.py UI, test_integration.py (5 tests), README; the stub was removed and it was connected to simulation.py | Branch `zeynep/ui` (PR to main) |
| 2026-11-20 | Beray | PR #3 (UI, integration tests) was reviewed, tested on my own computer, approved and merged | PR #3 review and merge |
| 2026-11-23 | Beray | docs/manual_trace.md was filled in (tick-by-tick table, metrics, comparison with the event log) and 2 screenshots were added; the [T-invalid] code was added to the InvalidTransitionError message | Fill manual trace and add rule code to invalid transition errors |
| 2026-11-23 | Zeynep | Proposal draft (Sections 1, 2, 5, 6, 7, 8) and merging Canberk's 3.1, 3.2, 3.8, 4 and Beray's 3.3–3.7, 5.5, 6.5 sections in proposal.docx; start-up screen screenshot; resolving the PR #4 log conflict; test output to docs/; 5 of the 7 screenshots (01, 04–07) | Branch `zeynep/final-docs` |
| 2026-11-23 | Beray | PR #4 (proposal, test output, screenshots) was reviewed: my own sections 3.3–3.7, 5.5, 6.5 and Figure 5–6 were checked in the PDF, approved and merged | PR #4 review and merge |
| 2026-11-23 | Zeynep | Beray's PR #6 (log rows) was reviewed and merged; the extra backticks in proposal 3.6 were fixed; a line ending was added at the end of the log files | Branch `zeynep/proposal-fixes` (PR #7) |
