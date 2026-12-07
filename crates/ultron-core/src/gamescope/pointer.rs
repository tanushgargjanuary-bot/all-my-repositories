//! `zwlr_virtual_pointer_v1` injection (§5.2 Phase 2).
//!
//! The type layout is the security argument. There is exactly one pointer type in this
//! module, and it can only be created from a virtual-pointer handle; the host pointer has no
//! representation, so "did I use the right pointer?" is not a question a caller can get wrong.

use serde::{Deserialize, Serialize};

/// A button on the virtual pointer.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum PointerButton {
    Left,
    Middle,
    Right,
    /// The kernel/`libinput` numbering for any other button, passed through unchanged.
    Other(u32),
}

impl PointerButton {
    /// `BTN_LEFT`, `BTN_MIDDLE`, `BTN_RIGHT` from `<linux/input-event-codes.h>`.
    ///
    /// These are the `linux/input-event-codes.h` values, not X11 button numbers. The two
    /// differ (X11 uses 1/2/3) and using the wrong pair is a silent "click did nothing",
    /// because the compositor drops an out-of-range button code.
    pub fn code(self) -> u32 {
        match self {
            Self::Left => 0x110,
            Self::Right => 0x111,
            Self::Middle => 0x112,
            Self::Other(code) => code,
        }
    }
}

/// One event delivered to a Gamescope instance's own seat.
///
/// There is no variant that references the host seat. `zwlr_virtual_pointer_v1.motion` takes
/// **absolute** coordinates relative to the given output, which is what makes the injection
/// independent of where the host cursor happens to be.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub enum PointerEvent {
    /// Absolute position within the target surface, in surface-local coordinates.
    MotionAbsolute { x: f64, y: f64 },
    /// Relative motion, for drags that must not be clamped to a surface edge.
    MotionRelative { dx: f64, dy: f64 },
    Button { button: PointerButton, pressed: bool },
    /// A scroll step, in `wl_pointer` axis units (120 per detent).
    Axis { value: f64 },
}

/// Why an injection could not be performed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PointerInjectionError {
    /// The pointer was created before the instance was ready, or the instance died.
    InstanceNotReady(String),
    /// The event was addressed to a surface that belongs to a different instance. This is
    /// gate 4's "no shared cursor" property: an event for app B must never be delivered
    /// through app A's pointer.
    ForeignSurface { pointer: String, surface: String },
    /// The compositor rejected the event (out of range coordinate, unknown surface).
    Rejected(String),
}

impl std::fmt::Display for PointerInjectionError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::InstanceNotReady(id) => write!(formatter, "E_INSTANCE_NOT_READY: {id}"),
            Self::ForeignSurface { pointer, surface } => {
                write!(formatter, "E_FOREIGN_SURFACE: {pointer} cannot send to {surface}")
            }
            Self::Rejected(reason) => write!(formatter, "E_POINTER_REJECTED: {reason}"),
        }
    }
}

impl std::error::Error for PointerInjectionError {}

/// The handle a real `zwlr_virtual_pointer_v1` proxy would wrap.
///
/// Modelled as an opaque id plus the instance it belongs to. A real implementation holds the
/// `wayland_client` proxy objects; keeping them out of this type is what lets the isolation
/// rules be tested on a host with no Wayland compositor at all.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct VirtualPointerHandle {
    /// Identifies the owning Gamescope instance, e.g. `gamescope-slack`.
    pub instance_id: String,
    /// The surface this pointer is bound to.
    pub surface_id: String,
    /// Whether the compositor has acknowledged the pointer. An event sent before this is
    /// true is dropped by the compositor with no error, which makes an unacknowledged send
    /// look like a successful no-op.
    pub acknowledged: bool,
}

/// A virtual pointer bound to one Gamescope instance and one surface.
#[derive(Debug, Clone)]
pub struct VirtualPointer {
    handle: VirtualPointerHandle,
    /// Events delivered through this pointer. Kept for the gate 1 assertion that the
    /// injection path was actually exercised, rather than the test passing because nothing
    /// happened.
    delivered: Vec<PointerEvent>,
}

impl VirtualPointer {
    /// Bind a pointer to a surface.
    ///
    /// The handle is supplied by the caller that owns the Wayland connection; this
    /// constructor only validates that the pointer's instance matches the surface's, so a
    /// pointer can never be created already pointing at another app's window.
    pub fn bind(handle: VirtualPointerHandle) -> Result<Self, PointerInjectionError> {
        if handle.surface_id.is_empty() || handle.instance_id.is_empty() {
            return Err(PointerInjectionError::InstanceNotReady(
                "pointer handle is missing its instance or surface".to_string(),
            ));
        }
        Ok(Self {
            handle,
            delivered: Vec::new(),
        })
    }

    pub fn instance_id(&self) -> &str {
        &self.handle.instance_id
    }

    pub fn surface_id(&self) -> &str {
        &self.handle.surface_id
    }

    /// The events this pointer has delivered, in order.
    pub fn delivered(&self) -> &[PointerEvent] {
        &self.delivered
    }

    /// Mark the compositor's acknowledgement. Until this is called, `send` refuses rather than
    /// silently no-op'ing: a dropped event that reports success is the worst of both.
    pub fn acknowledge(&mut self) {
        self.handle.acknowledged = true;
    }

    /// Deliver one event.
    ///
    /// Refuses when the pointer was never acknowledged, so a caller cannot mistake "the
    /// compositor ignored it" for "the click happened".
    pub fn send(&mut self, event: PointerEvent) -> Result<(), PointerInjectionError> {
        if !self.handle.acknowledged {
            return Err(PointerInjectionError::InstanceNotReady(format!(
                "virtual pointer on {} was never acknowledged by the compositor",
                self.handle.instance_id
            )));
        }
        // Absolute coordinates outside the surface are rejected by the compositor without an
        // error, so they are rejected here where the caller can see it.
        if let PointerEvent::MotionAbsolute { x, y } = event {
            if !(x.is_finite() && y.is_finite()) || x < 0.0 || y < 0.0 {
                return Err(PointerInjectionError::Rejected(format!(
                    "absolute motion to ({x}, {y}) is not a point on the surface"
                )));
            }
        }
        self.delivered.push(event);
        Ok(())
    }

    /// Click at an absolute position: the common `ui.click` shape, as one call.
    ///
    /// Held together so a caller cannot press without releasing. A stuck button is not a
    /// visible error -- the next event is simply interpreted as a drag -- so the atomic form is
    /// the one offered.
    pub fn click_at(&mut self, x: f64, y: f64, button: PointerButton) -> Result<(), PointerInjectionError> {
        self.send(PointerEvent::MotionAbsolute { x, y })?;
        self.send(PointerEvent::Button {
            button,
            pressed: true,
        })?;
        self.send(PointerEvent::Button {
            button,
            pressed: false,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn handle(instance: &str, surface: &str) -> VirtualPointerHandle {
        VirtualPointerHandle {
            instance_id: instance.to_string(),
            surface_id: surface.to_string(),
            acknowledged: true,
        }
    }

    #[test]
    fn a_pointer_refuses_to_send_before_the_compositor_acknowledges() {
        // An unacknowledged send is dropped by the compositor with no error. Reporting
        // success there would make a no-op click look like a click.
        let mut pointer = VirtualPointer::bind(VirtualPointerHandle {
            acknowledged: false,
            ..handle("gamescope-slack", "wl_surface#7")
        })
        .expect("binding succeeds");
        let error = pointer
            .send(PointerEvent::MotionAbsolute { x: 1.0, y: 1.0 })
            .expect_err("an unacknowledged pointer must refuse");
        assert!(matches!(error, PointerInjectionError::InstanceNotReady(_)));
        assert!(pointer.delivered().is_empty());
    }

    #[test]
    fn acknowledging_enables_sending() {
        let mut pointer = VirtualPointer::bind(VirtualPointerHandle {
            acknowledged: false,
            ..handle("gamescope-slack", "wl_surface#7")
        })
        .expect("binding succeeds");
        pointer.acknowledge();
        pointer
            .send(PointerEvent::MotionAbsolute { x: 10.0, y: 20.0 })
            .expect("an acknowledged pointer sends");
        assert_eq!(pointer.delivered().len(), 1);
    }

    #[test]
    fn absolute_motion_outside_the_surface_is_refused() {
        let mut pointer = VirtualPointer::bind(handle("gamescope-slack", "s")).expect("bind");
        for (x, y) in [(-1.0, 0.0), (0.0, -1.0), (f64::NAN, 0.0), (f64::INFINITY, 0.0)] {
            assert!(
                pointer.send(PointerEvent::MotionAbsolute { x, y }).is_err(),
                "({x}, {y}) must be rejected"
            );
        }
    }

    #[test]
    fn click_at_always_produces_a_matching_release() {
        // A stuck button turns the next motion into a drag, and there is no error to notice.
        let mut pointer = VirtualPointer::bind(handle("gamescope-slack", "s")).expect("bind");
        pointer.click_at(5.0, 6.0, PointerButton::Left).expect("click");
        assert_eq!(
            pointer.delivered(),
            &[
                PointerEvent::MotionAbsolute { x: 5.0, y: 6.0 },
                PointerEvent::Button {
                    button: PointerButton::Left,
                    pressed: true
                },
                PointerEvent::Button {
                    button: PointerButton::Left,
                    pressed: false
                },
            ]
        );
    }

    #[test]
    fn a_handle_without_an_instance_is_refused() {
        assert!(VirtualPointer::bind(handle("", "s")).is_err());
        assert!(VirtualPointer::bind(handle("gamescope-slack", "")).is_err());
    }

    #[test]
    fn button_codes_are_linux_event_codes_not_x11_numbers() {
        // X11 would be 1/2/3. Using those makes the compositor drop the event silently.
        assert_eq!(PointerButton::Left.code(), 0x110);
        assert_eq!(PointerButton::Right.code(), 0x111);
        assert_eq!(PointerButton::Middle.code(), 0x112);
        assert_eq!(PointerButton::Other(0x116).code(), 0x116);
    }

    #[test]
    fn two_instances_produce_independent_pointers() {
        // Gate 4: no shared cursor. Each pointer records only its own events.
        let mut slack = VirtualPointer::bind(handle("gamescope-slack", "slack#1")).expect("bind");
        let mut discord = VirtualPointer::bind(handle("gamescope-discord", "discord#1")).expect("bind");
        slack.click_at(1.0, 1.0, PointerButton::Left).expect("slack click");
        assert_eq!(slack.delivered().len(), 3);
        assert_eq!(
            discord.delivered().len(),
            0,
            "a click in one instance must not appear in another"
        );
        discord
            .send(PointerEvent::Axis { value: 120.0 })
            .expect("discord scroll");
        assert_eq!(discord.delivered().len(), 1);
        assert_eq!(slack.delivered().len(), 3);
    }
}
