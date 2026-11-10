# ADR 0001: Start with a modular monolith

- Status: Accepted
- Date: 2026-11-10

## Context
The platform has broad long-term scope but no proven runtime workload. Microservices add deployment, networking, observability and security costs before they provide value.

## Decision
Start with one deployable application and strict internal module boundaries. Define public contracts and owned data for each module.

## Alternatives
Microservices from the start; one unstructured application; separate serverless functions for each capability.

## Consequences
Benefits: lower cost, simpler local development, easier testing and a clear path to split a module later.
Costs: requires discipline to prevent coupling; one process failure can affect multiple modules.

## Revisit when
A module needs independent scaling, deployment, fault isolation or security isolation that cannot be met safely inside the monolith.
