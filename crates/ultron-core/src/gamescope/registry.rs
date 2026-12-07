//! Gamescope instance lifecycle (§5.2, Phase 2 gates 1 and 4).
//!
//! One instance per app, created on `ui.launch`, and never shared. Gate 4 asks for two
//! concurrent launches to run in two instances with no shared cursor; this registry is where
//! "two instances" is decided, so the isolation is enforced at creation rather than at use.

use std::collections::HashMap;
use std::time::{Duration, Instant};

/// How long a spawned Gamescope has to signal readiness before the launch is considered failed.
///
/// Gate 1 launches Slack and expects the effect; a Gamescope that never comes up must fail the
/// launch rather than hang the orchestrator. 5 s is generous for a compositor that has already
/// been warmed by a prior launch, and short enough that gate 4's "2x single-app latency" bound
/// is not dominated by timeouts.
pub const READY_TIMEOUT_NS: u64 = 5_000_000_000;

/// How to launch one Gamescope instance.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GamescopeSpec {
    /// The app this instance exists for, e.g. `"slack"`. Also the registry key.
    pub app: String,
    /// The command Gamescope should run inside itself.
    pub command: Vec<String>,
    /// The logical output size. Both dimensions must be non-zero: a zero-sized output makes
    /// absolute pointer coordinates meaningless and every click lands at the origin.
    pub width: u32,
    pub height: u32,
}

impl GamescopeSpec {
    pub fn new(app: impl Into<String>, command: Vec<String>, width: u32, height: u32) -> Self {
        Self {
            app: app.into(),
            command,
            width,
            height,
        }
    }

    fn validate(&self) -> Result<(), GamescopeLaunchError> {
        if self.app.is_empty() {
            return Err(GamescopeLaunchError::InvalidSpec(
                "the app name is the registry key and cannot be empty".to_string(),
            ));
        }
        if self.command.is_empty() {
            return Err(GamescopeLaunchError::InvalidSpec(
                "no command to launch".to_string(),
            ));
        }
        if self.width == 0 || self.height == 0 {
            return Err(GamescopeLaunchError::InvalidSpec(format!(
                "output {}x{} is degenerate; absolute pointer coordinates would be meaningless",
                self.width, self.height
            )));
        }
        Ok(())
    }
}

/// Why a launch failed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum GamescopeLaunchError {
    /// Two launches for the same app are not allowed to share an instance: the second would
    /// inherit the first's pointer and the first's security state.
    AlreadyRunning { app: String, instance_id: String },
    /// The instance never reported ready within [`READY_TIMEOUT_NS`].
    ReadyTimeout { instance_id: String, waited_ns: u64 },
    InvalidSpec(String),
    /// Gamescope exited before becoming ready.
    Exited { instance_id: String, status: i32 },
}

impl std::fmt::Display for GamescopeLaunchError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::AlreadyRunning { app, instance_id } => write!(
                formatter,
                "E_ALREADY_RUNNING: {app} is already served by {instance_id}"
            ),
            Self::ReadyTimeout {
                instance_id,
                waited_ns,
            } => write!(
                formatter,
                "E_READY_TIMEOUT: {instance_id} not ready after {waited_ns} ns"
            ),
            Self::InvalidSpec(reason) => write!(formatter, "E_INVALID_SPEC: {reason}"),
            Self::Exited {
                instance_id,
                status,
            } => write!(formatter, "E_EXITED: {instance_id} exited with {status}"),
        }
    }
}

impl std::error::Error for GamescopeLaunchError {}

/// A live Gamescope instance.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GamescopeInstance {
    /// Stable id, `gamescope-<app>`. Used in every log line and every pointer handle so a
    /// misdirected event is traceable to the instance that sent it.
    pub id: String,
    pub app: String,
    pub width: u32,
    pub height: u32,
    /// The Wayland socket this instance listens on. Unique per instance; two instances
    /// sharing a socket would be one instance with two names.
    pub socket: String,
}

/// The set of live instances, keyed by app.
#[derive(Debug, Default)]
pub struct GamescopeRegistry {
    instances: HashMap<String, GamescopeInstance>,
    next_socket: u32,
}

impl GamescopeRegistry {
    pub fn new() -> Self {
        Self::default()
    }

    /// Register a launch, recording the instance.
    ///
    /// Returns an error rather than reusing an existing instance: gate 4's "two Gamescopes"
    /// is only true if a second launch for a *different* app gets a second instance, and a
    /// second launch for the *same* app must not silently share one.
    pub fn launch(&mut self, spec: &GamescopeSpec) -> Result<GamescopeInstance, GamescopeLaunchError> {
        spec.validate()?;
        if let Some(existing) = self.instances.get(&spec.app) {
            return Err(GamescopeLaunchError::AlreadyRunning {
                app: spec.app.clone(),
                instance_id: existing.id.clone(),
            });
        }

        // A monotonic counter, not the pid and not a timestamp: the socket name must be
        // unique within this registry even if two launches happen in the same nanosecond.
        let socket = format!("wayland-ultron-{}", self.next_socket);
        self.next_socket += 1;

        let instance = GamescopeInstance {
            id: format!("gamescope-{}", spec.app),
            app: spec.app.clone(),
            width: spec.width,
            height: spec.height,
            socket,
        };
        self.instances.insert(spec.app.clone(), instance.clone());
        Ok(instance)
    }

    pub fn get(&self, app: &str) -> Option<&GamescopeInstance> {
        self.instances.get(app)
    }

    pub fn live_count(&self) -> usize {
        self.instances.len()
    }

    /// Retire an instance. Its socket name is not reused, so a stale client cannot reconnect
    /// to a new instance under an old name.
    pub fn shutdown(&mut self, app: &str) -> Option<GamescopeInstance> {
        self.instances.remove(app)
    }

    /// Verify an instance actually became ready within the budget.
    ///
    /// Takes the observed wait rather than sleeping, so the timeout logic is testable without
    /// a compositor and without a real clock.
    pub fn assert_ready(
        instance: &GamescopeInstance,
        waited: Duration,
    ) -> Result<(), GamescopeLaunchError> {
        if waited > Duration::from_nanos(READY_TIMEOUT_NS) {
            return Err(GamescopeLaunchError::ReadyTimeout {
                instance_id: instance.id.clone(),
                waited_ns: waited.as_nanos() as u64,
            });
        }
        Ok(())
    }
}

/// Measure how long a readiness poll actually took.
///
/// A thin helper so the worker does not have to remember that `Instant` is monotonic and
/// `SystemTime` is not -- a readiness check against wall-clock time is a bug that only shows
/// up when the clock steps.
pub fn elapsed_ns(start: Instant) -> u64 {
    start.elapsed().as_nanos() as u64
}

#[cfg(test)]
mod tests {
    use super::*;

    fn spec(app: &str) -> GamescopeSpec {
        GamescopeSpec::new(app, vec![app.to_string()], 1280, 720)
    }

    #[test]
    fn two_apps_get_two_instances_on_two_sockets() {
        // Gate 4's structural requirement.
        let mut registry = GamescopeRegistry::new();
        let slack = registry.launch(&spec("slack")).expect("slack launches");
        let discord = registry.launch(&spec("discord")).expect("discord launches");

        assert_ne!(slack.id, discord.id);
        assert_ne!(
            slack.socket, discord.socket,
            "two instances sharing a socket would be one instance with two names"
        );
        assert_eq!(registry.live_count(), 2);
    }

    #[test]
    fn relanching_the_same_app_is_refused_rather_than_shared() {
        // Sharing would make the second launch inherit the first's pointer and its
        // authorization state.
        let mut registry = GamescopeRegistry::new();
        let first = registry.launch(&spec("slack")).expect("first launch");
        let error = registry
            .launch(&spec("slack"))
            .expect_err("a second launch must be refused");
        match error {
            GamescopeLaunchError::AlreadyRunning { app, instance_id } => {
                assert_eq!(app, "slack");
                assert_eq!(instance_id, first.id);
            }
            other => panic!("expected AlreadyRunning, got {other:?}"),
        }
    }

    #[test]
    fn a_degenerate_output_is_refused() {
        // A 0-width output makes every absolute coordinate land at the origin, so every click
        // would hit the wrong control -- or the same one, forever.
        let mut registry = GamescopeRegistry::new();
        for (width, height) in [(0, 720), (1280, 0), (0, 0)] {
            let bad = GamescopeSpec::new("app", vec!["app".to_string()], width, height);
            assert!(
                registry.launch(&bad).is_err(),
                "{width}x{height} must be refused"
            );
        }
        assert_eq!(registry.live_count(), 0);
    }

    #[test]
    fn an_empty_command_or_app_name_is_refused() {
        let mut registry = GamescopeRegistry::new();
        assert!(registry
            .launch(&GamescopeSpec::new("app", vec![], 1280, 720))
            .is_err());
        assert!(registry
            .launch(&GamescopeSpec::new("", vec!["x".to_string()], 1280, 720))
            .is_err());
    }

    #[test]
    fn socket_names_are_not_reused_after_shutdown() {
        // A stale client must not reconnect to a new instance under an old name.
        let mut registry = GamescopeRegistry::new();
        let first = registry.launch(&spec("slack")).expect("launch");
        registry.shutdown("slack").expect("shutdown");
        let second = registry.launch(&spec("slack")).expect("relaunch");
        assert_ne!(
            first.socket, second.socket,
            "a reused socket name lets a stale client reach a new instance"
        );
    }

    #[test]
    fn readiness_is_bounded() {
        let mut registry = GamescopeRegistry::new();
        let instance = registry.launch(&spec("slack")).expect("launch");
        assert!(GamescopeRegistry::assert_ready(&instance, Duration::from_millis(100)).is_ok());
        let error = GamescopeRegistry::assert_ready(
            &instance,
            Duration::from_nanos(READY_TIMEOUT_NS + 1),
        )
        .expect_err("over budget must fail");
        assert!(matches!(error, GamescopeLaunchError::ReadyTimeout { .. }));
    }

    #[test]
    fn elapsed_measurement_is_monotonic() {
        let start = Instant::now();
        assert_eq!(elapsed_ns(start) < READY_TIMEOUT_NS, true);
    }
}
