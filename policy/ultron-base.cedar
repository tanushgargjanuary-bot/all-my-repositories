// DRAFT - transcribed from §4.3, pending human review
//
// Transcribed verbatim in substance from docs/BLUEPRINT.v1.2.proposed.md §4.3. NOT
// [VERIFIED]: never compiled by a Cedar toolchain in this session.
//
// Known, deliberate gaps carried over from the blueprint and NOT invented around:
//   * `resource.app` and `resource.path` are used in the policies, but no Cedar schema
//     declaring those attributes exists anywhere in the blueprint. TODO-UNSPECIFIED.
//     Without a schema, Cedar validation would reject (or mis-evaluate) these policies.
//   * Attributes referenced but not granted by any permit here: `env.read`,
//     `shell.history.read` appear in the epistemic permit, but no permit exists for
//     `echo.say`, `voice.transcribe`, `voice.speak`, `llm.summarize`, `ui.read`,
//     `ui.click`, `ui.type`, `cdp.evaluate`, `exec.shell`, or `lease` actions.
//     Those are finding C5 in docs/AUDIT.v1.2.findings.md; transcribed as-is.

// Launch
permit(
  principal == Ultron::Agent::"orchestrator",
  action == Ultron::Action::"ui.launch",
  resource
) when {
  context.provenance == "user-typed" &&
  resource.app in ["slack", "discord", "vscode", "terminal", "browser"]
};

// Remote content can never write/send/delete/exec
forbid(
  principal == Ultron::Agent::"orchestrator",
  action in [
    Ultron::Action::"file.write",
    Ultron::Action::"ui.send",
    Ultron::Action::"ui.delete",
    Ultron::Action::"exec.shell"
  ],
  resource
) when { context.provenance == "remote-content" };

// File reads under home
permit(
  principal == Ultron::Agent::"orchestrator",
  action == Ultron::Action::"file.read",
  resource
) when {
  resource.path.startsWith("/home/") &&
  context.provenance in ["user-typed", "app-rendered"]
};

// Credentials: user-typed only
forbid(
  principal == Ultron::Agent::"orchestrator",
  action, resource
) when {
  resource.path.startsWith("/home/") &&
  resource.path.contains(".ssh") &&
  context.provenance != "user-typed"
};

// Epistemic investigations: read-only, no credentials, no GUI mutation
permit(
  principal == Ultron::Agent::"orchestrator",
  action in [
    Ultron::Action::"file.read",
    Ultron::Action::"env.read",
    Ultron::Action::"shell.history.read"
  ],
  resource
) when {
  context.provenance == "epistemic-investigation" &&
  !resource.path.contains(".ssh") &&
  !resource.path.contains(".gnupg")
};
