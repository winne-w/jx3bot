## ADDED Requirements

### Requirement: Verified locator token differences permit only independent local classification
The system SHALL reject live publication on an SK01 difference. Only a dedicated query_token_mismatch generated after complete consistent role ID, name, server and zone verification MAY continue to independently verified local evidence for this ranking result. Actual binding/scope/lease/integrity failures SHALL remain terminal. Newly accepted evidence SHALL NOT grant identity, profile or queue write authority.

#### Scenario: Same locator with a different query token
- **WHEN** the dedicated failure passes existing post-query fencing and complete local witnesses establish one matching numeric identity
- **THEN** the ranking MAY classify from existing historical samples with read-only evidence and without canonical display binding
- **AND** no new remote bridge, identity repair or live publication occurs

### Requirement: Current zone witnesses distinguish historical zone differences
The system SHALL require a complete exact current locator witness and uniqueness across every observed candidate. Historical zone differences MAY constrain that same identity without authorizing a current-zone witness. Missing identities, competing identities and within-match contradictory zones SHALL remain failures.

#### Scenario: One identity has current and historical zone records
- **WHEN** complete current-zone evidence exists and every historical-zone candidate provides the same numeric identity
- **THEN** classification MAY continue for this result only without modifying zone metadata or granting new writes

### Requirement: Accountless original-row histories classify only the role's kungfu
The system SHALL support accountless original ranking rows only when both same-row SK01 sources agree and complete twice-observed bounded history matches the frozen server, zone and score at its latest in-window record, whether won or lost. New strict proofs SHALL use schema version 2 with this latest_record separate from the latest winning sample used for kungfu votes and weapon selection. A losing head SHALL NOT count as a winning vote and SHALL precede all sampled wins in the existing time/ID ordering. Version 1 proofs retain their exact previous contract. An explicitly missing original local role ID SHALL be represented as null for personal-only histories without borrowing a profile ID; it SHALL use the same strict dual-source and latest-record checks. Numeric local identity proofs SHALL still require a valid original local ID. Existing account-bearing positive-ID provenance remains compatible. Accountless weapon repositories SHALL return unknown before any database read; readers SHALL reject accountless weapon packets containing weapon data or teammates.

#### Scenario: Role history is available but account fields are empty
- **WHEN** the independent same-row source and strict history conditions hold
- **THEN** personal kungfu is classified while weapon and teammates remain unknown
- **AND** numeric identity/current bindings/profile and queue write permissions are not acquired

### Requirement: Authorized snapshot repair preserves unrelated frozen evidence
An explicitly authorized administrative repair SHALL freeze the target and original ranking source, back up verified BSON, preserve every unaffected row, rebuild all statistics and revisions using the original anchor and atomically publish one guarded summary. It SHALL reject drift, reconcile uncertain writes and support guarded rollback. This exception SHALL NOT cause automatic historical rewrites by normal reads or workers.

#### Scenario: Repair this round's missing classifications
- **WHEN** the exact authorized unknown set is independently verified and candidate validation succeeds
- **THEN** only that set changes, the other frozen rows and independent peak/source records remain unchanged, and all V2 derived reads refer to the same new revision
