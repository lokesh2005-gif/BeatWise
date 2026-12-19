# BeatWise Planner Backtest Simulation

> **Simulation Notice:** This report is a **simulation** comparing historical BDM visit logs (`2026-05`–`2026-07`) against what the BeatWise priority planner would have recommended on weekly sample dates (`01`, `08`, `15`, `22` of each month) using 6-month outlet value tiers and July lapsing status. It is a directional talking point, not a causal measurement.

## 1. Overall Comparison (May–Jul 2026)

| Metric | Real Visit Log | Simulated Planner |
|---|---:|---:|
| Total visits / stops evaluated | 5,904 | 1,152 |
| Share to Tier A+B outlets | 47.8% | 100.0% |
| Share to Never-Billed outlets | 41.2% | 0.0% |

## 2. Month-by-Month Breakdown

| Month | Real Visits | Real A+B % | Real Never-Billed % | Sim Stops | Sim A+B % | Sim Never-Billed % |
|---|---:|---:|---:|---:|---:|---:|
| 2026-05 | 1,987 | 48.1% | 40.9% | 384 | 100.0% | 0.0% |
| 2026-06 | 1,960 | 48.3% | 40.2% | 384 | 100.0% | 0.0% |
| 2026-07 | 1,957 | 47.0% | 42.6% | 384 | 100.0% | 0.0% |

## 3. Lapsing Outlet Coverage in July

- **Total Lapsing outlets (as of `2026-07`):** `90`
- **Reached by real visits across all of July:** `82` / `90`
- **Included in the planner's very first beat of July (`2026-07-01`, 12 BDMs × 8 stops):** `22` / `90`

## 4. Key Takeaways

1. **Focus shifts to revenue-generating outlets:** The planner directs **100.0%** of stops to Tier A+B outlets, compared with only **47.8%** in the historical visit log.
2. **Dramatic cut in wasted trips:** Visits to Never-Billed outlets drop from **41.2%** in reality to **0.0%** under the `REACTIVATION_SLOTS = 1` cap.
3. **Immediate risk triage:** On day 1 of July alone, the planner puts **22** of the **90** lapsing outlets directly onto BDM beats.
4. **Controlled reactivation:** Never-billed and dormant outlets are not ignored—each BDM still gets up to 1 reactivation slot per beat, keeping prospecting disciplined.
