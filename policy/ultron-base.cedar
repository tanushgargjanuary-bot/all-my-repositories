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
