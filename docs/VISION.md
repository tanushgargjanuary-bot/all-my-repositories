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

## Extended Vision & Ambition

- **See how projects depend on each other:** Know right away if changing one project will affect others, so nothing breaks unexpectedly.
- **Daily health & priority view:** Get a simple "what needs my attention today" list across all projects instead of checking them one by one.
- **Keep multiple AI helpers from colliding:** Hand out clear, non-overlapping tasks to different AI chats so two helpers never step on each other's work.
- **Upgrade all projects in one go:** Apply improvements, safety checks, or templates across every project at once, while still letting you review each change before it goes live.
- **Connect code with your daily tools:** Link your projects with your tasks, notes, emails, and calendar so your work lives in one place.

## Scope Gate & Design Safeguards

New features are only added if they have **no critical or medium caveats** (and at most rare, minor ones) by following these rules:

- **Zero-Friction Rule:** The hub must save time, never add bureaucracy. Quick fixes never require multi-step ceremony.
- **Auto-Expiring Locks:** Any agent lock or lease has a short, automatic expiration so a crashed chat can never deadlock your work.
- **Blast-Radius Isolation:** Read-only by default, scoped tokens, and isolated adapters so one broken integration never stalls the rest.
- **Canary-First Upgrades:** Fleet-wide changes must be verified on a single canary repository before rolling out to others.
- **Evidence Over Badges:** Automated checks show what was actually tested and changed, never hiding behind a generic "green" status.
- **Freshness-Tagged Memory:** Every cached fact or dependency link carries a timestamp and is visibly marked stale when out of date.
- **Low-Maintenance Core:** Keep the core dependency-free and simple so maintaining the hub never becomes bigger than your actual projects.

