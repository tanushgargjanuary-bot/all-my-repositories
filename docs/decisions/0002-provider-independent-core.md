# ADR 0002: Keep the core provider-independent

- Status: Accepted
- Date: 2026-11-10

## Context
GitHub is the first integration, but the platform may later manage local projects, documents, deployments, APIs, databases and other providers.

## Decision
Use stable internal resource models and explicit provider adapters. Keep provider-native IDs and fields separate from platform identity.

## Alternatives
Put GitHub-specific logic into every module; design a universal abstraction for every possible provider before implementation.

## Consequences
Benefits: providers can be added or replaced without redesigning the core.
Costs: adapter contracts and mappings need maintenance; the core must expose provider-specific capability limits.

## Revisit when
A concrete provider exposes requirements that current contracts cannot represent without harming other integrations.
