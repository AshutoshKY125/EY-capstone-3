# Incident drills and review

The drills ran on 17 December 2026 on the local platform with `tests/drills/run_drills.py`. Times are measured by the script: from the fault until the on-call channel received the alert, and from the fix until recovery was confirmed. Alert windows are shortened for training (see `monitoring/alerts/rules.yml`). Screenshots are in `Evidence/06_Incident_Drills`.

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
| What monitoring missed | Nothing shows a doctor that ordering is down before they try it. |
| Improvements | Run two Lab replicas; show a banner in the app when a service is down; alert on the number of waiting lab orders by age. |
