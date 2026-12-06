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
  resource.path like "/home/*" &&
  context.provenance in ["user-typed", "app-rendered"]
};

// File writes under home.
//
// <!-- v1.4.2 amendment, owner-authorised 2026-12-05: gate 4 was vacuous -->
// This permit was NOT in the v1.4.2 bundle. Without it, `file.write` was denied for every
// provenance because no permit matched, so gate 4's "remote-content + file.write is denied"
// passed even with the forbid below deleted -- it certified a mechanism that was not doing
// the prohibiting. The owner authorised adding it so the deny becomes provenance-specific.
//
// Narrower than the file.read permit on purpose: `user-typed` only, never `app-rendered`.
// A rendered UI cannot originate a write; only something a human typed can. The credential
// forbid below still applies on top, and Cedar's forbid overrides this permit, so writes to
// `.ssh`/`.gnupg` remain impossible for every non-user-typed provenance.
permit(
  principal == Ultron::Agent::"orchestrator",
  action == Ultron::Action::"file.write",
  resource
) when {
  resource.path like "/home/*" &&
  context.provenance == "user-typed"
};

// Credentials: user-typed only
forbid(
  principal == Ultron::Agent::"orchestrator",
  action, resource
) when {
  resource.path like "/home/*" &&
  resource.path.contains(".ssh") &&
  context.provenance != "user-typed"
};

// Internal tools use the authoritative §4.5 action names and scheme.
permit(
  principal == Ultron::Agent::"orchestrator",
  action in [
    Ultron::Action::"echo.say",
    Ultron::Action::"voice.transcribe",
    Ultron::Action::"voice.speak",
    Ultron::Action::"llm.summarize"
  ],
  resource
) when { resource.scheme == "internal" };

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
