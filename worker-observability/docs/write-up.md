# Write-up — Worker Observability Project

*Fill this in yourself after completing all 10 lessons. Each section is a prompt; replace the placeholder text with your own answer.*

---

## In one paragraph, what does this project do?

*Describe the system: what it produces, what queue it uses, how the worker consumes jobs, and how it reports on its own health. Write for someone who has not seen the code.*

---

## The three monitors: what they watch and why

For each monitor, state:
- The metric and threshold you chose
- The failure mode that causes it to fire
- The action you would take when it fires

### Monitor 1: Dead-letter queue non-empty

*Your answer here.*

### Monitor 2: Queue lag sustained above threshold

*Your answer here.*

### Monitor 3: End-to-end latency p95 too high

*Your answer here.*

---

## The dead-letter behaviour

Describe the lifecycle of a job that fails three times:
1. What happens after the first failure?
2. What happens after the second?
3. What happens after the third?
4. How does the DLQ entry differ from the original stream entry?
5. How would you replay a dead-lettered job?

*Your answer here.*

---

## One trade-off you would change

Pick one of the five trade-offs from lesson 10. Explain:
- What you would change
- Why the original choice was reasonable at the time
- What specific problem in production would motivate the change

*Your answer here.*

---

## What surprised you

Name one thing you expected to work one way and found out it works differently.

*Your answer here.*

---

## What you would add next

If you had one more day, what single piece of observability would you add, and why?

*Your answer here.*
