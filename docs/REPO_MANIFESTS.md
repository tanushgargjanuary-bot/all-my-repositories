# Repository manifest registry

The Hub owns the organization-wide repository registry. A repository manifest records its tier, topology, lifecycle, autonomy ceiling, verification standard, data classification, runner boundary, monthly spend ceiling, protected paths and explicit Tier-0 action identifiers.

## Layout

- `org.yaml`: organization defaults, schema locations and tier-count targets.
- `repos/<repository>.yaml`: one manifest per repository, named by its GitHub repository name.
- `schemas/repo-manifest.schema.json`: required per-repository fields and conditional restrictions.
- `schemas/org-manifest.schema.json`: organization-level registry/defaults contract.

## Fail-closed defaults

An unclassified repository is not eligible for autonomous mutation. Its per-repository manifest must be reviewed before any agent is given a runner or write grant. Organization defaults use autonomy level 0, no runner, a zero monthly budget and an empty Tier-0 allowlist. A manifest field does not itself grant permissions.

## Tier targets

The confirmed targets are Tier A=5, C=22 and D=14. Tier B=14 is the residual needed to reach the 55-repository planning target; treat it as a count target, not a per-repository assignment. These counts are not a classification algorithm. The exact per-repository B/C/D mapping must be preserved from the approved portfolio decision record; do not infer it from repository language, popularity or recent activity.

**Inventory drift must be resolved before generating instance files:** current Hub `repos.toml` contains 54 entries (49 non-archived and 5 archived), while `registry/portfolio_snapshot.json` records 51 resources. Neither matches the requested 55. Reconcile the canonical GitHub inventory and snapshot before generating the 55 per-repository manifests.

Tier D is parked: read-only inventory and security review only until explicitly promoted. Synapse remains Tier C until implementation exists beyond its README. The four beginner Python exercises remain Tier D. Do not silently promote parked or archived repositories.

## LOCAL_ONLY containment

A `LOCAL_ONLY` manifest must use `runner_profile: lab-isolated`, a strict or safety-critical verification regime, autonomy level no greater than 1, and a containment object declaring `network_boundary: lab_network_only`, `internet_egress: false`, restricted host access and no credentials. Allowed destinations must be explicit IP addresses/CIDRs. Do not mount general-purpose secrets or provide public internet egress.

`Cybersecurity-Lab` and `G0DM0D3-tanush` are designated LOCAL_ONLY. Their instance manifests must not be published until the Hub visibility change is complete, and their runner/network settings must be verified on the actual lab host before any execution.

## Canonical validation API

The repository schema uses the custom `ip-or-cidr` format for semantic address validation. Generic JSON Schema validators may ignore unknown formats, so they must not be used directly as the enforcement boundary.

All Python consumers must use the shared validator, which registers the format checker before validating:

```python
from pathlib import Path
import yaml

from odp_core.repo_manifest_validation import repository_manifest_validator

validator = repository_manifest_validator(Path("schemas/repo-manifest.schema.json"))
manifest = yaml.safe_load(Path("repos/example.yaml").read_text(encoding="utf-8"))
validator.validate(manifest)  # Raises jsonschema.ValidationError on any violation.
```

Install the hash-verified development dependencies before using this API in a development environment, as described in [Getting Started](GETTING_STARTED.md). Do not construct a bare `Draft202012Validator` for repository manifests; it will not know the project's custom semantic format.

## Publication gate

The Hub is currently public. Do not add instance manifests that identify private repositories until the Hub is private and that state is verified. This PR adds only generic schema/defaults/docs; it deliberately does not create the 55 `repos/*.yaml` instances. Once the visibility gate and full tier mapping are available, generate and validate all 55 manifests as a separate PR.
