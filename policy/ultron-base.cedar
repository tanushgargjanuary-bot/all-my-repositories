// ---------------------------------------------------------------------------
// Notes on the operators used below, because getting this wrong is silent.
//
// Cedar has NO string methods. `resource.path.contains("...")` and
// `resource.path.startsWith("...")` do not exist: they parse as extension-function
// calls, and at evaluation the lookup fails, which is an *error*, and an error in a
// `when` clause means the rule does not apply. In a permit that reads as a denial.
// The `.contains(".ssh")` credential guard below used to be exactly that, so every
// benign `file.read` was denied while the deny it was supposed to enforce was never
// actually being enforced -- it was right by accident, and only for the deny.
//
// The operators that do exist:
//   * `like`   -- wildcard pattern match on a String; `*` matches any run of characters
//                 including `/`. `like "/home/*"` matches every path under /home/.
//   * `in`     -- ENTITY hierarchy membership only. `"a" in ["b"]` is a type error, and
//                 the evaluator suggests `.contains()` (a Set method) if you try.
//   * `.contains()` on a Set -- set membership.
//   * custom string extension functions -- see the credential rule below.
// ---------------------------------------------------------------------------

// Launch
permit(
  principal == Ultron::Agent::"orchestrator",
  action == Ultron::Action::"ui.launch",
  resource
) when {
  context.provenance == "user-typed" &&
  resource.app in ["slack", "discord", "vscode", "terminal", "browser"]
};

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
  (context.provenance == "user-typed" || context.provenance == "app-rendered")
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

// Credentials: user-typed only.
//
// `like` can express a prefix but not an infix, and the credential directories can sit at
// any depth (`/home/t/.ssh/...`, `/home/t/../.ssh/...`). A custom extension called through
// the ordinary `context` holds the predicate (`is_credential_path`, registered by
// `crates/ultron-core/src/provenance.rs`). Doing this in Rust means the classification is
// unit-testable and cannot silently become a no-op the way a mis-typed method call does.
forbid(
  principal == Ultron::Agent::"orchestrator",
  action, resource
) when {
  context.is_credential_path &&
  context.provenance != "user-typed"
};

// Internal tools use the authoritative section 4.5 action names and scheme.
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

// Epistemic investigations: read-only, no credentials, no GUI mutation.
//
// Deliberately NOT restricted to /home/: an investigation legitimately reads /etc/os-release
// and similar, and the blueprint's rule carries no path prefix. The credential exclusions
// are what bound it.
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
  !context.is_credential_path
};
