---
name: greg
description: Work on a task under a deadline set by the user with /greg <time> <task>.
disable-model-invocation: true
argument-hint: <time like 90s, 10m, 1h> <task>  | stats | feedback [--history] <text>
---

The user set a deadline for this task. A hook already started the clock and told you the deadline; the first word
of the arguments may be that time, so ignore it. Hooks report the time left after each batch of tool calls. After
the deadline, Greg blocks every tool call.

Task: $ARGUMENTS

1. Give a plan of a few lines, then exactly one line: `Greg estimate: N tool calls` (your best guess for the whole
   task).
2. Do the task. Prefer finishing something that works over starting everything.
3. End with a short report:
   - **Done:** what is finished and checked.
   - **Not done:** what isn't.
   - **What's left and how to finish:** concrete next steps.

If the deadline passes, stop calling tools and write the report.
