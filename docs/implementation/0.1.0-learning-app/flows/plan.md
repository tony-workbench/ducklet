# Flow: understand and plan

1. The page posts the answer worked out by hand. `coding.understand` compares it with the test. Right, or wrong twice: Plan opens.
2. The page posts the plan. `actout.py` has a model turn it into code, word for word; code runs it on every test.
3. All pass: Write opens. Otherwise code traces the plan and the solution, finds the first value that differs
   (`actout.compare`) and the learner's words behind it (`actout.blame`), and the friend says what happened.
4. Still stuck: point at the sentence, work the input by hand, teach on another case, last one plan that works.

**When it fails.** No service set: the plan is kept and Write opens. A set service that fails: an error that can be sent
again, and the plan stays in the box. A plan made into code that is not plain Python (`coderun.plain`) is not run.

More: [design.md, section 0](../../../design.md#0-a-problem-understand-plan-write-trace-explain).
