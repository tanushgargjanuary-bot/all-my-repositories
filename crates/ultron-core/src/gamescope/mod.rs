//! Gamescope lifecycle and virtual-pointer injection (§5.2, Phase 2 gates 1 and 4).
//!
//! The security property this module exists to protect is one sentence in the gate: **the
//! host cursor never moves**. Everything below is arranged so that property is structural
//! rather than a convention someone remembers.
//!
//! ## Two different pointers, and confusing them is the bug
//!
//! * `wl_pointer` / `wl_seat` -- the *real* pointer. Injecting through these moves the host
//!   cursor and, if the user is watching, visibly hijacks their input.
//! * `zwlr_virtual_pointer_v1` -- a *synthetic* pointer delivered to one surface, created by
//!   the compositor's `zwlr_virtual_pointer_manager_v1` global. Input events are dispatched
//!   into the seat of the Gamescope instance, not into the host seat.
//!
//! So the module exposes no way to construct a real-pointer event at all: [`PointerEvent`] is
//! the only event type, and the only sink that accepts it is [`VirtualPointer`], which is
//! constructed from a virtual-pointer handle. There is no `HostPointer` type to call by
//! mistake.
//!
//! ## Why a per-app Gamescope
//!
//! Gate 4: two concurrent `ui.launch` calls must run in **two** Gamescope instances, finish
//! within 2x single-app latency, and share no cursor. A shared instance would serialise them
//! on one seat. [`GamescopeRegistry`] keys instances by app name and refuses to hand the same
//! instance to two different apps, so the isolation is enforced where the instances are
//! created rather than where they are used.
//!
//! ## What is and is not here
//!
//! The wire protocol is not reimplemented: `wayland-client` does not ship
//! `zwlr_virtual_pointer_v1` (it is a `wlr-protocols` extension), so the real client needs a
//! generated protocol binding. This module models the *policy* -- which pointer, which
//! surface, which instance -- and leaves the socket plumbing to the worker that owns the
//! connection. That split is deliberate: the isolation rules are what gate 1 and gate 4
//! measure, and they are testable without a compositor.

pub mod pointer;
pub mod registry;

pub use pointer::{
    PointerButton, PointerEvent, PointerInjectionError, VirtualPointer, VirtualPointerHandle,
};
pub use registry::{
    GamescopeInstance, GamescopeLaunchError, GamescopeRegistry, GamescopeSpec, READY_TIMEOUT_NS,
};
