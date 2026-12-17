# Incident drills and review

The drills ran on 17 December 2026 on the local platform with `tests/drills/run_drills.py`. Times are measured by the script: from the fault until the on-call channel received the alert, and from the fix until recovery was confirmed. Alert windows are shortened for training (see `monitoring/alerts/rules.yml`). Screenshots of the alert, the dashboard and a trace are in `Evidence/06_Incident_Drills`. The trace for drill 5 comes from a repeat the same evening: an unreadable message had no trace before.

| # | Fault | Start (UTC) | Alert | Seconds to alert | Seconds to confirmed recovery | Result |
|---|---|---|---|---|---|---|
| 1 | Lab service stopped | 11:23:21 | EventBacklog | 86 | 7 | All 3 waiting orders were processed after the restart; none lost |
| 2 | Appointment table locked for 50 seconds | 11:28:48 | BookingLatency | 107 | 0 | After the lock was released a booking returned 201 in 199 ms |
| 3 | Wrong model deployment name for the Concierge agent | 11:25:06 | LLMErrors | 191 | 19 | Chat answers again with status 200 |
| 4 | 20 requests with a forged token | 11:21:57 | SuspiciousAccess | 29 | 0 | All 20 requests returned 401; no data was returned |
| 5 | Malformed event on the bed-events topic | 11:22:39 | DeadLetterMessages | 27 | 0 | Message is in the dead-letter queue and in failed work; other events continue |

Target for detection: 5 minutes or less; all five drills met it. In drill 3 the alert needs steady traffic, so extra chats were sent during the fault. The faults were planned, so a diagnosis time would not be meaningful and is not given.

## Post-incident review: drill 1, Lab service stopped

| | |
|---|---|
| Timeline | 11:23:21 UTC service stopped and three lab orders published. Alert **EventBacklog** after 86 s. Recovery confirmed 7 s after the restart began. |
| Impact | Results could not be entered and new tests could not be ordered. Booking, consultation notes and billing continued. |
| Root cause | The only Lab replica was stopped on purpose. |
| What worked | All 3 waiting orders were processed after the restart; none lost. |
| What monitoring missed | **ServiceDown (Sev 1) did not fire.** The collector kept the last healthy reading for 5 minutes. Fixed, then proven by stopping the service again: delivered after 83 s. Also, nothing shows a doctor that ordering is down before they try it. |
| Improvements | Run two Lab replicas; show a banner in the app when a service is down; alert on the number of waiting lab orders by age. |

## Follow-up: alerts that could not fire

The audit after the drills compared the alerts that were delivered with the alerts that should have been.

| Alert | Cause | Fix | Proof |
|---|---|---|---|
| ServiceDown | Stale health reading kept for 5 minutes | Readings expire after 45 s | Delivered 83 s after a real stop |
| CriticalLabAlertLate | A counter that starts at 1 shows no increase | Alert counters start at 0 | `test_late_acknowledgement_raises_the_sev1_alert` |

The second cause also delayed drill 3. Lesson: an alert counts as working only after it has been seen to fire.
