# bloodbank-shared — Blood Bank data layer

Shared Blood ORM layer for the Blood Bank demo (package `bloodbank`). Both API examples
(`hyper-blood` and `bloodyapi`) and any frontend bind to this package, so the schema, the
repositories and the error semantics stay identical across frameworks.

- Package: `bloodbank` (library, no `main`, caps `.Clock`)
- Deps: `clot`, `spatter` (pinned revision), `sql`; test deps: `clot.test`, `sql.sqlite`
- Migration: `migrations/0001_init.sql` (generated with `clot generate init`),
  `migrations.gen.blood` (`app.migrations_gen.list()`, embeds the SQL for `sql.migrate`)
- Schema source of truth: `bloodbank.tables()`

## Quick start

```blood
/// In the API package, apply the schema (in-memory or file SQLite).
clot.test.install(bloodbank.tables().view_of())?
```

For an explicit migration runner, run the SQL of `app.migrations_gen.list()` through `sql.migrate`
(or serve `migrations/0001_init.sql`). The entities are SQLite (`spatter.sqlite.Table`).

## Entities (`bloodbank.*`)

| Entity | Table | Key fields | Timestamps | Version | Soft delete |
|---|---|---|---|---|---|
| `Donor` | `donors` | `id`, `name`, `email` (unique), `blood_group`, `phone: Option<str>`, `last_donation_at: Option<i64>` | yes | yes | yes (`deleted_at`) |
| `BloodUnit` | `blood_units` | `id`, `code` (unique), `donor_id` → `donors.id`, `blood_group`, `component`, `volume_ml: i64`, `collected_at: i64`, `expires_at: i64`, `status` | yes | yes | no |
| `Patient` | `patients` | `id`, `name`, `blood_group`, `hospital: Option<str>` | yes | yes | yes (`deleted_at`) |
| `Transfusion` | `transfusions` | `id`, `unit_id` → `blood_units.id`, `patient_id` → `patients.id`, `transfused_at: i64`, `notes: Option<str>` | yes | no | no |

All four derive `clot.Entity` (+ `clot.SoftDelete` for `Donor` and `Patient`), so the generated
`find`, `find_or_fail`, `create`, `patch`, `patch_at`, `save`, `page`, `soft_delete`, `restore`,
`alive`, and their `_in(tx, …)` variants are available directly.

Canonical string values:

- `blood_group`: `"A+"`, `"A-"`, `"B+"`, `"B-"`, `"AB+"`, `"AB-"`, `"O+"`, `"O-"` (`bloodbank.blood_groups()`)
- `component`: `"whole"`, `"plasma"`, `"platelets"` (`bloodbank.components()`)
- `status`: `"available"`, `"reserved"`, `"transfused"`, `"expired"` (`bloodbank.statuses()`)

### Relations (`@derive(clot.Relations)`)

| Loader | Parent | Relations | Queries |
|---|---|---|---|
| `DonorRels.load(donors)` | `Donor` | `units: Vec<BloodUnit>` (`has_many` on `donor_id`) | 1 |
| `PatientRels.load(patients)` | `Patient` | `transfusions: Vec<Transfusion>` (`has_many` on `patient_id`) | 1 |
| `BloodUnitRels.load(units)` | `BloodUnit` | `donor: Option<Donor>` (`belongs_to`), `patients: Vec<Patient>` (`many_to_many` via `transfusions`, `unit_id` → `patient_id`) | 1 + 2 |
| `TransfusionRels.load(transfusions)` | `Transfusion` | `unit: Option<BloodUnit>`, `patient: Option<Patient>` (both `belongs_to`) | 2 |

`blood_units` carries `donor_id` and `transfusions` carries `unit_id`/`patient_id`, so the
donor↔patient link is reached through `BloodUnitRels.patients` (a donor's patients are the patients
of that donor's units); there is no direct donor↔patient `many_to_many` because the `transfusions`
join table has no `donor_id` column. `load(parents)` uses one query per relation (2 for
`many_to_many`) and zero queries for an empty parent list.

## Functions (namespace `bloodbank`)

Pure helpers (`from {}`):

```blood
pub fn blood_groups() -> Vec<str>
pub fn components() -> Vec<str>
pub fn statuses() -> Vec<str>
pub fn is_valid_blood_group(group: str) -> bool
pub fn is_valid_component(component: str) -> bool
pub fn is_valid_status(status: str) -> bool
pub fn compatible(unit_group: str, patient_group: str) -> bool
```

`compatible` implements the standard RBC matrix: O- is the universal donor, AB+ the universal
recipient, Rh-negative recipients only receive Rh-negative units (27 compatible pairs of 64).
Unknown groups are never compatible.

Schema source:

```blood
pub fn tables() -> Vec<clot.Table>
```

### Donors

```blood
pub fn create_donor(name: str, email: str, blood_group: str, phone: Option<str>)
    -> Donor needs { sql.Db, std.sys.Clock } fails { sql.Error, Error }

pub fn list_donors(blood_group: Option<str>) -> Vec<Donor>
    needs { sql.Db } fails { sql.Error }

pub fn get_donor(id: i64) -> Option<Donor>
    needs { sql.Db } fails { sql.Error }
```

`list_donors` and `get_donor` only see alive (non-soft-deleted) donors, ordered by `id`.
`create_donor` validates `blood_group`; duplicate emails surface as `sql.Error.UniqueViolation`.

### Patients

```blood
pub fn create_patient(name: str, blood_group: str, hospital: Option<str>)
    -> Patient needs { sql.Db, std.sys.Clock } fails { sql.Error, Error }

pub fn list_patients() -> Vec<Patient>
    needs { sql.Db } fails { sql.Error }

pub fn get_patient(id: i64) -> Option<Patient>
    needs { sql.Db } fails { sql.Error }
```

`list_patients` / `get_patient` only see alive patients, ordered by `id`.

### Blood units

```blood
pub fn create_unit(code: str, donor_id: i64, blood_group: str, component: str,
                   volume_ml: i64, collected_at: i64, expires_at: i64)
    -> BloodUnit needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error, Error }

pub fn list_units(status: Option<str>, blood_group: Option<str>) -> Vec<BloodUnit>
    needs { sql.Db } fails { sql.Error }

pub fn stock_by_group() -> Vec<GroupStock>
    needs { sql.Db, std.sys.Clock } fails { sql.Error }

pub fn expiring_within(days: u64) -> Vec<BloodUnit>
    needs { sql.Db, std.sys.Clock } fails { sql.Error }

pub fn donor_history(donor_id: i64) -> Vec<BloodUnit>
    needs { sql.Db } fails { sql.Error }
```

- `create_unit` runs in a transaction. Validations: `blood_group` ∈ canonical set, `component` ∈
  canonical set, `volume_ml > 0`, `expires_at > collected_at`; the donor must exist
  (`sql.Error.NotFound`) and be alive (`Error.DonorDeleted`); the unit's group must equal the
  donor's group (`Error.BloodGroupMismatch`). The new unit starts `"available"`. When
  `collected_at` is newer than the donor's `last_donation_at` (or it is `None`), the donor is
  updated with a CAS on its version (`clot.Error.Conflict` if a concurrent write won) in the same
  transaction. Duplicate `code` → `sql.Error.UniqueViolation`.
- `list_units` filters on the **stored** status and group, ordered by `id`; it does not rewrite a
  stored `"available"` that is past `expires_at` (use `expiring_within` / `stock_by_group` /
  `transfuse` for time-aware behaviour).
- `stock_by_group` counts units with `status = "available"` and `expires_at > now` per group and
  always returns 8 `GroupStock { blood_group, available }` rows, in `blood_groups()` order,
  zero-filled. One query.
- `expiring_within(days)` returns `"available"` units with `now < expires_at ≤ now + days*86_400_000`,
  soonest first. A unit with `expires_at <= now` is already expired and is excluded.
- `donor_history` returns all units of the donor regardless of status, newest collection first
  (`collected_at DESC, id DESC`).

### Reservations and transfusions

```blood
pub fn reserve_unit(unit_id: i64)
    -> BloodUnit needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error, Error }

pub fn transfuse(unit_id: i64, patient_id: i64, notes: Option<str>)
    -> Transfusion needs { sql.Db, std.sys.Clock } fails { sql.Error, clot.Error, Error }

pub fn history_for_patient(patient_id: i64) -> Vec<Transfusion>
    needs { sql.Db } fails { sql.Error }
```

`reserve_unit` reads the unit, requires `status = "available"` and `expires_at > now`, then writes
`status = "reserved"` via `patch_at` on the version read (`clot.Error.Conflict { expected, actual }`
if another writer changed the row first). Returns the updated row.

`transfuse` runs in one `sql.tx()` (any refusal or error rolls everything back: no status change,
no transfusion row):

1. load the unit (`sql.Error.NotFound` if missing) and the patient (`sql.Error.NotFound` if
   missing); a soft-deleted patient is refused (`Error.PatientDeleted`);
2. require `status = "available"` (`Error.UnitUnavailable { unit_id, status }`);
3. require `expires_at > now` (`Error.UnitExpired { unit_id, expires_at }`);
4. require `compatible(unit.blood_group, patient.blood_group)`
   (`Error.Incompatible { unit_id, unit_group, patient_group }`);
5. mark the unit `"transfused"` with `patch_at_in` on the version read in the same transaction
   (`clot.Error.Conflict { expected, actual }` on a concurrent version change);
6. insert the `Transfusion` with `transfused_at = now` and return it.

`history_for_patient` returns the patient's transfusions, most recent first
(`transfused_at DESC, id DESC`).

## Error semantics

| Origin | Errors | Notes |
|---|---|---|
| Any DB statement | `sql.Error` as-is | `NotFound` (missing donor/patient/unit), `UniqueViolation` (email, unit code), `ForeignKeyViolation`, `Busy`, `Timeout`, `Decode`, `Usage`. Never wrapped. |
| Compare-and-swap (`version: true`) | `clot.Error.Conflict { expected, actual }` | `reserve_unit`, `transfuse`, `create_unit` donor bump; callers may re-read and retry, never reuse a stale row. |
| Business rules | `bloodbank.Error` (see below) | Raised as typed `fail Error.*`; a refusal inside `transfuse`/`create_unit` rolls the transaction back. |

`bloodbank.Error`:

```blood
pub enum Error {
    InvalidBloodGroup { blood_group: str },      // create_donor, create_patient, create_unit
    InvalidComponent { component: str },         // create_unit
    InvalidVolume { volume_ml: i64 },            // create_unit
    InvalidExpiry { collected_at: i64, expires_at: i64 }, // create_unit
    DonorDeleted { donor_id: i64 },              // create_unit
    PatientDeleted { patient_id: i64 },          // transfuse
    BloodGroupMismatch { donor_group: str, unit_group: str }, // create_unit
    UnitUnavailable { unit_id: i64, status: str }, // reserve_unit, transfuse
    UnitExpired { unit_id: i64, expires_at: i64 }, // reserve_unit, transfuse
    Incompatible { unit_id: i64, unit_group: str, patient_group: str }, // transfuse
}
```

Suggested HTTP mapping for route binders: `sql.Error.NotFound` → 404, `UniqueViolation` /
`clot.Error.Conflict` / `UnitUnavailable` / `UnitExpired` / `Incompatible` → 409,
`Invalid*` / `BloodGroupMismatch` / `DonorDeleted` / `PatientDeleted` → 422,
other `sql.Error` → 500.

## `GroupStock`

```blood
pub struct GroupStock { pub blood_group: str, pub available: i64 }
```

## Tests

`blood test examples/bloodbank-shared` covers CRUD, validation, unique/FK/NotFound errors, soft
delete filtering, relations (batched, `QueryBudget`), stock and expiry queries, the 64-pair
compatibility matrix, transfuse happy path and every refusal, reserve, and CAS conflict/rollback.
