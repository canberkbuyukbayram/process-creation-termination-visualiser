# Manual Trace – trace_example.csv

Prepared by: Beray · Date: 2026-11-23

This document follows the "Manual trace" method in decisions.md Section 9. The table is filled in with pen and paper, according to the tick order in decisions.md Section 5. It is then compared with the application's event log.

## 1. Input

`data/trace_example.csv`:

```csv
pid,ppid,name,creation_time,burst_time,io_start,io_duration
1,0,init,0,,,
2,1,logger,1,3,,
3,1,login,1,2,,
4,3,bash,3,4,2,2
5,4,gcc,6,5,2,3
```

## 2. Filling rules (in this order for every tick)

1. I/O completion (T4): Waiting processes with `io_remaining == 0` go to the end of the queue (smaller PID first)
2. Admission (T1): New processes created in earlier ticks go to the queue
3. Creation: those with `creation_time == t` become New (E2 if the parent has died)
4. Dispatch (T2): if the CPU is free, the head of the queue becomes Running
5. Execution: Running runs for 1 tick, the `waiting_time` of those in the Ready queue increases by 1, the `io_remaining` of those in Waiting decreases by 1
6. End of tick (written as t+1): termination (T5) or move to I/O (T3); the living children of the terminated process are attached to init (ADOPT)

The columns show the state after step 5. End-of-tick events (T3, T5, ADOPT) are written in the "Events" column together with the time at which they are recorded (t=…).

## 3. Tick-by-tick table

| Tick | Created | Ready queue | Running | Waiting | Events |
| --- | --- | --- | --- | --- | --- |
| 0 | init | – | – | init | E1 1, IDLE |
| 1 | logger (2), login (3) | – | – | init | CREATE 2, CREATE 3, IDLE |
| 2 | – | [3] | 2 | init | T1 2, T1 3, T2 2 |
| 3 | bash (4) | [3] | 2 | init | CREATE 4 |
| 4 | – | [3, 4] | 2 | init | T1 4; end of tick: T5 2 (t=5) |
| 5 | – | [4] | 3 | init | T2 3 |
| 6 | gcc (5) | [4] | 3 | init | CREATE 5; end of tick: T5 3 (t=7), ADOPT 4 (t=7) |
| 7 | – | [5] | 4 | init | T1 5, T2 4 |
| 8 | – | [5] | 4 | init | end of tick: T3 4 (t=9, I/O 2 ticks) |
| 9 | – | – | 5 | init, 4 | T2 5 |
| 10 | – | – | 5 | init, 4 | end of tick: T3 5 (t=11, I/O 3 ticks) |
| 11 | – | – | 4 | init, 5 | T4 4, T2 4 |
| 12 | – | – | 4 | init, 5 | end of tick: T5 4 (t=13), ADOPT 5 (t=13) |
| 13 | – | – | – | init, 5 | IDLE |
| 14 | – | – | 5 | init | T4 5, T2 5 |
| 15 | – | – | 5 | init | – |
| 16 | – | – | 5 | init | end of tick: T5 5 (t=17) |
| 17 | – | – | – | init | Simulation finished: all processes other than init are Terminated |

### Metrics calculated by hand

| PID | Name | Creation | First run | End | Turnaround | Waiting | Response |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2 | logger | 1 | 2 | 5 | 4 | 0 | 1 |
| 3 | login | 1 | 5 | 7 | 6 | 3 | 4 |
| 4 | bash | 3 | 7 | 13 | 10 | 3 | 4 |
| 5 | gcc | 6 | 9 | 17 | 11 | 2 | 3 |

Averages: turnaround 7.75, waiting 2.00, response 3.00

CPU utilisation: 14 / 17 ticks = 82.4% (CPU idle at ticks 0, 1 and 13)

Check: for each process, turnaround = burst + waiting + I/O time + 1 (the time spent as New in the tick it was created). Example: for bash 4 + 3 + 2 + 1 = 10, for gcc 5 + 2 + 3 + 1 = 11.

## 4. Comparison with the application's event log

In the application, `trace_example.csv` was loaded, "Run to end" was done, and the event log was compared with the events found by hand. In the log, end-of-tick events (T3, T5, ADOPT) appear at tick t+1, when they are recorded, so the table was arranged by the ticks in the log.

| Tick | Events I found by hand | Events in the application log | Same? |
| --- | --- | --- | --- |
| 0 | E1 1, IDLE | E1 1, IDLE | ✓ |
| 1 | CREATE 2, CREATE 3, IDLE | CREATE 2, CREATE 3, IDLE | ✓ |
| 2 | T1 2, T1 3, T2 2 | T1 2, T1 3, T2 2 | ✓ |
| 3 | CREATE 4 | CREATE 4 | ✓ |
| 4 | T1 4 | T1 4 | ✓ |
| 5 | T5 2, T2 3 | T5 2, T2 3 | ✓ |
| 6 | CREATE 5 | CREATE 5 | ✓ |
| 7 | T5 3, ADOPT 4, T1 5, T2 4 | T5 3, ADOPT 4, T1 5, T2 4 | ✓ |
| 9 | T3 4, T2 5 | T3 4, T2 5 | ✓ |
| 11 | T3 5, T4 4, T2 4 | T3 5, T4 4, T2 4 | ✓ |
| 13 | T5 4, ADOPT 5, IDLE | T5 4, ADOPT 5, IDLE | ✓ |
| 14 | T4 5, T2 5 | T4 5, T2 5 | ✓ |
| 17 | T5 5 | T5 5 | ✓ |

At ticks 8, 10, 12, 15 and 16 there are no events in the log; in these ticks only the remaining time of the running process decreases.

The application's results summary: avg turnaround 7.75, avg waiting 2.00, avg response 3.00, CPU utilization 82.4%, ticks 17, completed 4, adopted orphans 2.

**Differences and explanation:**

- No difference. The only point to watch is that end-of-tick events appear in the log with time t+1. For example, logger finishes at the end of tick 4 and appears in the log as "tick 5: T5 2". In the manual table this event was written in the tick 4 row with the note "(t=5)".

**Conclusion:** The manual trace and the application's event log are exactly the same at every tick. The metrics calculated by hand are also the same as the application's results summary and the table in decisions.md Section 5.

## 5. Screenshots

### Screenshot 1 – After 3 Steps (ticks 0–2 the same as the manual table)

![After tick 3](screenshots/02_trace_after_3_steps.png)

### Screenshot 2 – After Run to end: state timeline, event log and results summary

![Run to end](screenshots/03_trace_run_to_end.png)
