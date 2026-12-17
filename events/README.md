# Events

Contracts are defined once in `common/common/catalogue.py` and exported to `schemas/`.
CI fails when the exported files differ from the code.

| Event | Topic | Consumers |
|---|---|---|
| PatientRegistered | patient-events | billing, emr, notification |
| AppointmentBooked | appointment-events | notification, doctor-staff |
| AppointmentRescheduled | appointment-events | notification, doctor-staff |
| AppointmentCancelled | appointment-events | notification, doctor-staff |
| WaitingListOffered | appointment-events | notification |
| PatientCheckedIn | appointment-events | emr |
| LabOrdered | emr-events | lab |
| PrescriptionIssued | emr-events | pharmacy |
| EncounterClosed | emr-events | billing |
| LabResultReady | lab-events | emr, notification, billing |
| CriticalLabValueDetected | lab-events | notification |
| MedicationDispensed | pharmacy-events | billing, emr |
| StockBelowReorderLevel | pharmacy-events | notification |
| PatientAdmitted | bed-events | billing, emr, notification |
| PatientDischarged | bed-events | billing, emr, notification |
| AdmissionCancelled | bed-events | billing, notification |
| InvoiceGenerated | billing-events | notification |
| PaymentReceived | billing-events | notification |

## Delivery rules

1. The producer saves the event in its `outbox` table in the same transaction as the change.
2. The relay publishes pending rows and marks them sent. If the broker is down, rows wait.
3. The consumer stores the event id and its effect in one transaction, so duplicates do nothing.
4. A failing event is retried with backoff up to five deliveries, then dead-lettered and recorded in
   `failed_work`. A malformed event is dead-lettered at once.
5. An operator replays valid dead-lettered events from the Platform page.

## Admission saga (choreography)

```mermaid
sequenceDiagram
  participant B as Bed and Ward
  participant E as EMR
  participant I as Billing
  participant N as Notification
  B->>I: PatientAdmitted
  Note over I: Stay charge starts (accruing)
  B->>E: PatientAdmitted
  alt Patient is discharged
    B->>I: PatientDischarged (days)
    Note over I: Stay charge fixed, invoice created
    I->>N: InvoiceGenerated
  else Admission was a mistake
    B->>I: AdmissionCancelled
    Note over I: Compensation: stay charge is void
  end
```
