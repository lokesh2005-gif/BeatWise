# Historical Visit Log — Trust Backtest

> **Core Limitation:** **The old log can never be verified for location — this is why GPS check-in exists.**

## 1. What Could vs. Could Not Be Applied

- **Applied (metadata & behavioral rules):** `odd_hour` (<08:00 or >=20:00), `sunday_visit`, `out_of_territory`, `closed_but_long` (`shop closed` & >=20m), `same_bdm_same_minute`, `purpose_remark_conflict`, and `attempt_pattern` (>=3 closed/unavailable attempts at the same outlet in 30 days).
- **Cannot be applied (requires GPS):** `location_verified`, `unverified_far`, `verified_ambiguous` (wall-sharing neighbours), `impossible_travel`, and `repeated_coordinates`.

## 2. Per-BDM Flag Counts (May–Jul 2026, 5,904 Visits)

| BDM | Territory | Visits | Odd Hour | Sunday | Out of Terr | Closed & >=20m | Same Min | Conflict | 3+ Attempt Outlets |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sundar R (BDM001) | Chennai | 481 | 2 | 8 | 26 | 13 | 4 | 20 | 12 |
| Prakash M (BDM002) | Madurai | 511 | 3 | 37 | 15 | 15 | 2 | 13 | 9 |
| Vetri S (BDM003) | Karur | 489 | 1 | 9 | 16 | 18 | 0 | 15 | 3 |
| Ashok Kumar (BDM004) | Tirupur | 500 | 2 | 28 | 5 | 18 | 0 | 14 | 5 |
| Dhanush P (BDM005) | Vellore | 467 | 2 | 7 | 2 | 14 | 0 | 15 | 3 |
| Jegan R (BDM006) | Thanjavur | 460 | 2 | 14 | 4 | 8 | 0 | 10 | 7 |
| Mohan Raj (BDM007) | Dindigul | 435 | 4 | 13 | 55 | 14 | 10 | 16 | 7 |
| Sathya N (BDM008) | Coimbatore | 484 | 3 | 21 | 26 | 14 | 0 | 9 | 3 |
| Gowtham S (BDM009) | Trichy | 491 | 3 | 31 | 29 | 15 | 0 | 12 | 8 |
| Praveen K (BDM010) | Tirunelveli | 510 | 1 | 10 | 26 | 19 | 6 | 16 | 10 |
| Ilango M (BDM011) | Erode | 543 | 3 | 14 | 53 | 20 | 4 | 16 | 9 |
| Yuvaraj S (BDM012) | Salem | 533 | 5 | 20 | 29 | 15 | 4 | 18 | 9 |
