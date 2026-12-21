# Pedix 2.0 demo: motion-graphic script

Length: about 75 seconds, no voice needed (captions only), 16:9, dark theme matching the app.
Audience: recruiters and engineers. Goal: show in one pass that the system is *safe*, *explainable* and *measured*.
Every number below is taken from the repository; the ablation figures are the ones in `scripts/reports/ablation.md` (update them after the clean re-run before recording).

## Scenes

| # | Time | On screen | Caption |
|---|---|---|---|
| 1 | 0-6 s | Chat, Vietnamese: "Be 2 thang tuoi sot 38.5, bu kem" (with accents when typed). A red emergency card appears in under a second | "A 2-month-old with fever and poor feeding. Emergency in under a second, with no model call." |
| 2 | 6-16 s | Switch to English: "My 8-month-old has a fever." The clarification card slides in with three yes / no / not sure rows. Cursor taps two answers, presses Send | "It asks only what changes the answer: up to 3 questions, one Send." |
| 3 | 16-30 s | Right panel: agent timeline fills row by row (Safety gate, Intake, Triage rules, Evidence, Medication safety, Reasoner). Deterministic rows are tagged "no model" | "8 nodes. 4 call a model, 4 do not. The expensive ones run only when needed." |
| 4 | 30-42 s | Panel "Why this urgency": chain `Finding -> Rule -> Source` as chips. Click a chip: the knowledge-graph page opens, centred on that finding, neighbours expand | "Every urgency traces to a rule and a source. 97 findings, 54 rules, WHO IMCI." |
| 5 | 42-52 s | Split screen: engine with the rule floor, then a model trying to lower it; the number stays. Text "floor: urgent" | "A model can raise urgency, never lower it. Tested with property tests and mutants." |
| 6 | 52-66 s | Bar chart builds from `ablation.md`: A0 legacy (clean, 77/180 answered: 27.8% all / 64.9% ans, $0.0128, 6.8 s), A2 graph without ontology (clean, 174/180: 38.3% all / 39.7% ans, $0.0096, 9.5 s), A3 multi-agent graph + ontology (**provisional** git SHA, 0 `llm_call_errors`, 166/180: 59.4% all / 64.5% ans, $0.0111, 8.0 s); placeholder slot for A1 (pending). Show paired 74-run subset (A0 67.6%, A2 59.5%, A3 73.0% provisional) | "Do agents earn their cost? Ontology (A2 to A3, 0 LLM errors): +24.2 points [14, 35]. A1 run still pending." |
| 7 | 66-75 s | Terminal: `python -m mcp_server`, then a Claude Desktop-style tool call `triage_assess`; JSON with floor and sources | "The rule engine is also a read-only MCP server. No keys, no network." |
| End | 75-80 s | Logo, repo link, live-demo link, "0 missed emergencies in 180 runs per pipeline" | "Pedix 2.0" |

## Rules for the recording

- Use the real app and real outputs, except scene 6, which is drawn from the report file. Do not retouch numbers.
- Scene 6 must show the confidence intervals as thin whiskers. Do not hide that A1 and A3 overlap: that honesty is the point of the scene.
- No medical advice claims in captions. Keep the banner "navigation aid, not a diagnosis" visible in scenes 1 and 3.
- Vietnamese text is shown with its accents.

## Before recording

1. Re-run A0, A2, A3 (see the README, "Tests and evaluation") and regenerate `scripts/reports/ablation.md`.
2. Replace the numbers in scene 6 and in the README table.
3. Start the stack with `PEDIX_PIPELINE=graph` and check scenes 1 to 4 once by hand.
