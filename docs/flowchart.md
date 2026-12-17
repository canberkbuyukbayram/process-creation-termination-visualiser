# Flowcharts (Checkpoint 2)

Owner: Zeynep · Sources: `docs/decisions.md` Section 5 (tick order) and Section 7 (UI)

## 1. One simulation tick

Every tick runs the same six steps in the same order. This order is what makes the
simulation deterministic and lets the manual trace match the event log.

```mermaid
flowchart TD
    start([Start of tick t]) --> s1
    s1["1. I/O completion (T4)<br/>Waiting processes with io_remaining == 0<br/>go to the end of the Ready queue, smaller PID first"] --> s2
    s2["2. Admission (T1)<br/>New processes created before tick t<br/>join the Ready queue (creation_time, then PID)<br/>while READY_QUEUE_CAPACITY allows"] --> s3
    s3{"3. Creation<br/>creation_time == t?"}
    s3 -- "parent alive" --> new["Process becomes New (CREATE)"]
    s3 -- "parent Terminated" --> ff["Terminated, reason fork_failed (E2)"]
    s3 -- "no process" --> s4
    new --> s4
    ff --> s4
    s4{"4. Dispatch (T2)<br/>CPU free and Ready queue not empty?"}
    s4 -- yes --> disp["Head of queue becomes Running<br/>first run: first_run_time = t"]
    s4 -- no --> s5
    disp --> s5
    s5["5. Execute<br/>Running: remaining_time - 1, cpu_used + 1<br/>Ready: waiting_time + 1<br/>Waiting: io_remaining - 1<br/>No Running process: IDLE"] --> s6
    s6{"6. End-of-tick checks (time t+1)"}
    s6 -- "remaining_time == 0" --> exit["Terminated, reason completed (T5)<br/>live children re-parented to init (ADOPT)"]
    s6 -- "cpu_used == io_start" --> io["Waiting (T3)<br/>io_remaining = io_duration"]
    s6 -- otherwise --> keep["Stays Running (non-preemptive FCFS)"]
    exit --> next
    io --> next
    keep --> next
    next["t = t + 1"] --> done{"All processes except init Terminated<br/>or MAX_TICKS reached?"}
    done -- no --> start
    done -- yes --> finish([Simulation ends])
```

User events happen **between** ticks: Kill (T6) terminates the selected process at
once and re-parents its live children; I/O request (T3) sends the Running process to
Waiting for `DEFAULT_IO_DURATION` ticks.

## 2. User flow: load, edit, run, results

```mermaid
flowchart TD
    open([python3.12 main.py]) --> auto["data/processes.csv is loaded automatically"]
    auto --> view["Tree + table show every process (state –)"]
    view --> choice{"What does the user do?"}

    choice -- "Load CSV / Import CSV" --> file["Pick a CSV file"]
    file --> valid{"V1–V11 all pass?"}
    valid -- no --> err["Error box lists every error<br/>with line number and rule code<br/>nothing is loaded"]
    valid -- yes --> view
    err --> view

    choice -- "Add / Update / Remove" --> form["Process form or selected row"]
    form --> mvalid{"process_model accepts it?"}
    mvalid -- no --> err2["Error box (rule code)"]
    mvalid -- yes --> view
    err2 --> view

    choice -- "Step / Run to end" --> lock["Simulation starts:<br/>Load, Add, Update, Remove disabled"]
    lock --> sim["Tree, timeline, event log and tick counter update"]
    sim --> user{"During the run"}
    user -- "Kill / I/O request on selected row" --> sim
    user -- "Step again" --> sim
    user -- "finished" --> results["Results panel:<br/>averages, CPU utilization, throughput,<br/>completed / killed / fork_failed, adopted, max depth"]
    results --> out{"Next?"}
    out -- "Export log / Save CSV" --> saved["CSV written"]
    out -- "Reset" --> reset["Back to tick 0, editing enabled again"]
    saved --> out
    reset --> view
```
