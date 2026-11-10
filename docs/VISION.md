# Vision and Product Boundaries

## Vision
Build a personal digital operations platform that helps one owner discover, understand, organise and coordinate digital resources, projects, AI agents and workflows.

It starts with GitHub. It must not depend on GitHub as its permanent boundary.

## Outcomes
1. Maintain an accurate inventory of digital resources.
2. Build evidence-backed understanding of projects and their health.
3. Preserve decisions, investigations and useful technical context.
4. Coordinate AI agents through explicit tasks and bounded permissions.
5. Support controlled development, review, automation and operations.
6. Make failures, costs, risks and system state visible.
7. Replace providers and modules without a full rewrite.

## Scope
Potential resources include repositories, local projects, documents, deployments, domains, APIs, databases, automations, AI providers and agent runtimes.

Potential capabilities include discovery, registry, project intelligence, knowledge, task orchestration, policy enforcement, monitoring, backup and recovery. Implement a capability only when a concrete use case justifies its cost.

## Responsibility boundaries
- Manage: own the registry, policies, tasks, knowledge, configuration and operational records.
- Coordinate: request approved actions from external providers, agents and services.
- Observe: collect status from systems that the platform cannot safely or directly control.

The platform does not become the source of truth for external resources. It does not promise universal control of every connected service.

## Constraints
- Single-user operation first.
- Keep data and permission boundaries clear so future multi-user support remains possible.
- Prefer local and low-cost operation where practical.
- Avoid mandatory paid services.
- Keep the core provider-independent.
- Use a modular monolith until measured needs justify separation.

## Success measures
- Resource records have stable identities and provenance.
- Important project claims link to current evidence.
- Stale data is visibly marked.
- Every managed task has an owner, scope, permissions and result evidence.
- No unauthorised external action is accepted.
- Failed operations do not corrupt last known-good data.
- Backup restoration is tested.
- Integration reliability and cost are visible.
- Each subsystem provides more value than its maintenance and security cost.

## Initial non-goals
No microservices, Kubernetes, custom AI model, custom agent framework, graph database, distributed event bus, enterprise workflow engine, multi-user collaboration, autonomous production deployment or automatic merge system. Revisit only when a documented use case and measurable need exist.
