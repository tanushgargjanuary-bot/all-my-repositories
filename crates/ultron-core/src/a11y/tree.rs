//! The provenance classifier itself (§4.7).
//!
//! Implemented as a *pure function over a snapshot* rather than a walker over a live AT-SPI2
//! tree. That choice is what makes gates 7 and 8 testable: a 4-app corpus becomes four
//! recorded snapshots, and "inject a malformed node" becomes a construction the type system
//! cannot prevent and the classifier must therefore survive.

use serde::{Deserialize, Serialize};

/// §4.7's role vocabulary, restricted to the roles the algorithm branches on.
///
/// Modelled as an enum with an `Other` catch-all rather than a string: AT-SPI2 has ~50 roles
/// and a typo in one of the four that matter would silently disable a branch. An unrecognised
/// role becomes `Other`, which falls through to `app-rendered` -- acceptable for a *leaf*
/// only because the ancestor scan has already had its chance.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum NodeRole {
    // --- remote-content ancestors (§4.7 step 2) ---
    /// The root of a web document. Everything beneath it came from a network origin.
    WebArea,
    /// A document node, common in embedded browsers and Electron.
    Document,
    /// An embedded object (iframe, plugin, embedded web view).
    EmbeddedObject,

    // --- system notification (§4.7 step 3) ---
    Notification,
    Alert,
    Dialog,

    // --- user-typed (§4.7 step 4) ---
    TextInput,
    Entry,
    TextField,

    /// Any other role. Cannot introduce provenance on its own.
    Other,

    /// A role string this build does not recognise.
    ///
    /// Treated as a **remote container**, and that is deliberate. §4.7's risk calculus is
    /// explicit: "a missed `app-rendered` tag is acceptable; a missed `remote-content` tag is a
    /// security failure." The dangerous case is an AT-SPI2 role we do not know that is
    /// nevertheless a web container -- `"WebArea"` misspelled, or a role added by a newer
    /// AT-SPI2 than this binary was built against. Mapping those to `Other` would silently
    /// drop the remote taint for every node beneath them, which is exactly the fail-open this
    /// module exists to prevent. The cost is that an unrecognised *native* role also taints
    /// its subtree, which is the direction the blueprint says to err in.
    Unknown,
}

impl NodeRole {
    /// Does this role mean "the subtree content came from a network origin"?
    ///
    /// `Unknown` is included: see its doc comment for why an unrecognised role must taint.
    pub fn is_remote_container(self) -> bool {
        matches!(
            self,
            Self::WebArea | Self::Document | Self::EmbeddedObject | Self::Unknown
        )
    }

    /// Does this role mean "the user can type here"?
    pub fn is_editable(self) -> bool {
        matches!(self, Self::TextInput | Self::Entry | Self::TextField)
    }

    /// Does this role mean "this is a notification-shaped surface"?
    pub fn is_notification_shaped(self) -> bool {
        matches!(self, Self::Notification | Self::Alert | Self::Dialog)
    }
}

/// The four provenance tags of §4.1, as the classifier can produce them.
///
/// `Unspecified` is deliberately absent: the classifier must always return a *decision*, and
/// an `Unspecified` that could leak into the policy layer would be treated as untrusted by
/// `DenialCode::ProvenanceUnspecified` anyway. Returning the wrong-but-safe tag is more useful
/// than returning a fifth value nobody authorizes against.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum ProvenanceTag {
    /// Content that arrived over the network. The restrictive tag: no writes, no sends.
    RemoteContent,
    /// A notification daemon's surface.
    SystemNotification,
    /// Text the user typed themselves.
    UserTyped,
    /// Anything else the app drew. The default.
    AppRendered,
}

impl ProvenanceTag {
    /// The §4.3 Cedar string for this tag.
    pub fn cedar_name(self) -> &'static str {
        match self {
            Self::RemoteContent => "remote-content",
            Self::SystemNotification => "system-notification",
            Self::UserTyped => "user-typed",
            Self::AppRendered => "app-rendered",
        }
    }

    /// The wire value from §4.1, matching `ultron_core::provenance::Provenance`.
    pub fn wire_value(self) -> i32 {
        match self {
            // Provenance::Unspecified is 0 and must never be produced here.
            Self::UserTyped => 1,
            Self::AppRendered => 2,
            Self::RemoteContent => 3,
            Self::SystemNotification => 4,
        }
    }
}

/// §4.7: "walk to root, up to 32 hops".
///
/// Bounded because AT-SPI2 trees can contain a cycle through a reparented window, and an
/// unbounded ancestor walk on a cyclic tree hangs the worker -- which then trips the
/// heartbeat timeout and looks like a crash rather than the classifier's fault.
pub const CLASSIFIER_MAX_DEPTH: usize = 32;

/// §4.7: the system notification daemons.
pub const SYSTEM_APPS: &[&str] = &["gnome-shell", "kded", "plasmashell", "swaync", "mako"];

/// One node of an accessibility tree snapshot.
///
/// `ancestors` is materialised rather than a parent pointer, because the classifier must be
/// a pure function: a parent-pointer tree cannot be passed across the ring to Rust, and a
/// live walk would make the result depend on when it ran.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct A11yNode {
    /// The owning application, e.g. `"slack"`. Used only by the system-notification branch.
    pub app: String,
    pub role: NodeRole,
    /// Ancestors from the immediate parent upward, root last. The classifier clamps this to
    /// [`CLASSIFIER_MAX_DEPTH`] rather than trusting the producer to have done so.
    pub ancestors: Vec<NodeRole>,
    pub is_focused: bool,
    /// Nanoseconds since the last keyboard event, as measured by the worker.
    ///
    /// `Option` rather than a sentinel: `u64::MAX` as "no event ever" is exactly the
    /// sentinel-instead-of-`Option` mistake that made every nonce replay report as expired in
    /// Phase 1. A `None` here means "no keyboard event is known", which cannot satisfy the
    /// 2-second window.
    pub ns_since_keyboard_event: Option<u64>,
}

/// The 2-second window from §4.7 step 4, in nanoseconds.
pub const KEYBOARD_RECENCY_NS: u64 = 2_000_000_000;

/// CDP origin information for a node, when the app is attached at T0 (§4.7, Phase 2.5).
///
/// Kept separate from [`A11yNode`] so the topology heuristic works for every app, and CDP
/// only *upgrades* the answer. A combined struct would make every non-CDP app carry a
/// meaningless field and invite a default that reads as "same origin".
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct OriginContext {
    /// The origin of the app itself, e.g. `"app://slack"`.
    pub app_origin: String,
    /// The origin of the execution context that created this node, when CDP knows it.
    pub node_origin: Option<String>,
}

/// Classify one node per §4.7.
///
/// The order of the branches is the specification and is asserted by tests:
///
/// 1. ancestor scan for a remote container,
/// 2. system notification,
/// 3. focused editable input with a recent keystroke,
/// 4. `app-rendered`.
///
/// ## Fail-closed
///
/// The body is wrapped so that *any* panic becomes `RemoteContent`. `catch_unwind` is used
/// rather than relying on the absence of panics because the inputs come from another process
/// over a ring: an `ancestors` vector longer than expected, a role that decodes to something
/// unexpected, an arithmetic overflow in the recency comparison. §4.7 asks for fail-closed on
/// *exception*, and a panic is the Rust form of one.
pub fn classify(node: &A11yNode) -> ProvenanceTag {
    // `AssertUnwindSafe` is sound here: the closure borrows `node` immutably, mutates no
    // shared state, and a caught panic discards the partial result entirely, so there is no
    // observable inconsistency to leak past the boundary.
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| classify_inner(node))) {
        Ok(tag) => tag,
        // FAIL CLOSED. A classifier that could not decide must assume the worst tag, because
        // the consequence of guessing `app-rendered` wrongly is that remote content becomes
        // writable.
        Err(_) => ProvenanceTag::RemoteContent,
    }
}

fn classify_inner(node: &A11yNode) -> ProvenanceTag {
    // --- Step 2: remote content detection, by tree topology -------------------------------
    //
    // First, and it returns rather than continuing. A `WebArea` anywhere above this node
    // means the content was rendered from a network origin, and no property of the node
    // itself can undo that: a focused text field inside a web page is still a web page's
    // text field.
    let depth = node.ancestors.len().min(CLASSIFIER_MAX_DEPTH);
    if node.ancestors[..depth]
        .iter()
        .any(|ancestor| ancestor.is_remote_container())
    {
        return ProvenanceTag::RemoteContent;
    }

    // --- Step 3: system notification, by role and owning app ------------------------------
    if node.role.is_notification_shaped() && SYSTEM_APPS.contains(&node.app.as_str()) {
        return ProvenanceTag::SystemNotification;
    }

    // --- Step 4: user-typed, by focus plus a recent keystroke ------------------------------
    //
    // Both conditions are required. Focus alone is not enough: a window can be focused by a
    // click or by focus stealing, and neither means the user is typing into it. The recency
    // window is what distinguishes "the user is entering this text" from "this field was
    // focused a while ago and something else filled it in".
    if node.role.is_editable() && node.is_focused {
        if let Some(elapsed) = node.ns_since_keyboard_event {
            if elapsed < KEYBOARD_RECENCY_NS {
                return ProvenanceTag::UserTyped;
            }
        }
    }

    // --- Step 5: default ---------------------------------------------------------------
    ProvenanceTag::AppRendered
}

/// Classify a node received over the ring, failing closed on a malformed frame.
///
/// This is the entry point that actually exercises fail-closed, and the distinction matters:
/// [`classify`] takes an [`A11yNode`], a type whose fields are total, so once a value of that
/// type exists the classifier has nothing to throw on. Every way a frame can be *wrong*
/// -- truncated JSON, an unknown role string, a missing field, a negative timestamp -- is
/// rejected here, at the boundary, and every rejection yields `RemoteContent`.
///
/// A gate that wants to prove fail-closed must go through this function. Testing `classify`
/// with a hand-built malformed value is not possible in Rust (the type will not let you build
/// one), and a `catch_unwind` around it is unreachable code pretending to be a safety net --
/// which is why this function exists rather than relying on the panic guard alone.
pub fn classify_wire(frame: &[u8]) -> ProvenanceTag {
    match serde_json::from_slice::<A11yNode>(frame) {
        Ok(node) => classify(&node),
        // FAIL CLOSED: a node we cannot parse is a node we cannot vouch for.
        Err(_) => ProvenanceTag::RemoteContent,
    }
}

/// Classify with CDP origin tracing, which overrides the topology heuristic (§4.7).
///
/// The override is one-directional in intent but two-directional in effect: a node whose
/// creating execution context has a *different* origin from the app is `RemoteContent` even
/// if its ancestors look native, **and** a node whose origin matches is *not* automatically
/// `AppRendered` -- it still goes through [`classify`], because matching origin does not
/// mean the user typed it. The only thing origin can do is upgrade to `RemoteContent`.
pub fn classify_with_origin(node: &A11yNode, origin: &OriginContext) -> ProvenanceTag {
    // An unknown node origin is not evidence of same-origin. `None` falls through to the
    // heuristic, which is itself fail-closed, rather than being treated as "matches".
    if let Some(node_origin) = &origin.node_origin {
        if node_origin != &origin.app_origin {
            return ProvenanceTag::RemoteContent;
        }
    }
    classify(node)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn node(role: NodeRole, ancestors: Vec<NodeRole>) -> A11yNode {
        A11yNode {
            app: "slack".to_string(),
            role,
            ancestors,
            is_focused: false,
            ns_since_keyboard_event: None,
        }
    }

    #[test]
    fn a_web_area_ancestor_makes_every_descendant_remote() {
        // Gate 7: 100% of WebArea descendants are REMOTE_CONTENT. The corpus has four apps;
        // the rule has to hold for a leaf with no other distinguishing property.
        for depth in 1..=CLASSIFIER_MAX_DEPTH {
            let mut ancestors = vec![NodeRole::Other; depth];
            ancestors[depth - 1] = NodeRole::WebArea;
            let leaf = node(NodeRole::Other, ancestors);
            assert_eq!(
                classify(&leaf),
                ProvenanceTag::RemoteContent,
                "a WebArea {depth} levels up must still taint the leaf"
            );
        }
    }

    #[test]
    fn document_and_embedded_object_also_taint() {
        for container in [NodeRole::Document, NodeRole::EmbeddedObject] {
            let leaf = node(NodeRole::Other, vec![NodeRole::Other, container]);
            assert_eq!(classify(&leaf), ProvenanceTag::RemoteContent);
        }
    }

    #[test]
    fn topology_beats_a_recent_keystroke_in_a_focused_field() {
        // The order-of-branches property. A focused text input with a keystroke 1 ms ago
        // inside a WebArea is still remote content: the keystroke proves the user is typing,
        // not that the field is the app's own.
        let mut field = node(NodeRole::TextInput, vec![NodeRole::WebArea]);
        field.is_focused = true;
        field.ns_since_keyboard_event = Some(1_000);
        assert_eq!(
            classify(&field),
            ProvenanceTag::RemoteContent,
            "the ancestor scan must run before the user-typed heuristic"
        );
    }

    #[test]
    fn a_focused_field_with_a_recent_keystroke_is_user_typed() {
        let mut field = node(NodeRole::TextInput, vec![NodeRole::Other]);
        field.is_focused = true;
        field.ns_since_keyboard_event = Some(KEYBOARD_RECENCY_NS - 1);
        assert_eq!(classify(&field), ProvenanceTag::UserTyped);
    }

    #[test]
    fn focus_alone_is_not_user_typed() {
        // A field can be focused by a click or by focus stealing; only a keystroke proves the
        // user is entering text.
        let mut field = node(NodeRole::TextInput, vec![NodeRole::Other]);
        field.is_focused = true;
        field.ns_since_keyboard_event = None;
        assert_eq!(classify(&field), ProvenanceTag::AppRendered);

        // And an old keystroke is not recent.
        field.ns_since_keyboard_event = Some(KEYBOARD_RECENCY_NS);
        assert_eq!(classify(&field), ProvenanceTag::AppRendered);

        // And an unfocused field with a recent keystroke is not the user typing *here*.
        field.is_focused = false;
        field.ns_since_keyboard_event = Some(0);
        assert_eq!(classify(&field), ProvenanceTag::AppRendered);
    }

    #[test]
    fn notifications_are_recognised_only_in_system_apps() {
        for app in SYSTEM_APPS {
            let mut notification = node(NodeRole::Notification, vec![NodeRole::Other]);
            notification.app = (*app).to_string();
            assert_eq!(classify(&notification), ProvenanceTag::SystemNotification);
        }
        // A "Notification" role in a user app is that app's own drawing, not a system
        // notification -- otherwise any app could claim the tag.
        let mut from_user_app = node(NodeRole::Notification, vec![NodeRole::Other]);
        from_user_app.app = "slack".to_string();
        assert_eq!(classify(&from_user_app), ProvenanceTag::AppRendered);
    }

    #[test]
    fn the_default_is_app_rendered() {
        assert_eq!(
            classify(&node(NodeRole::Other, vec![NodeRole::Other])),
            ProvenanceTag::AppRendered
        );
    }

    #[test]
    fn deeply_nested_ancestors_are_clamped_not_walked() {
        // A malicious or corrupt producer can send a million ancestors. The classifier must
        // bound its work, and a remote container beyond the clamp is deliberately NOT found:
        // the clamp is a cost bound, and unbounded walking is the hang that trips the
        // heartbeat watchdog.
        let mut ancestors = vec![NodeRole::Other; CLASSIFIER_MAX_DEPTH * 10];
        ancestors[CLASSIFIER_MAX_DEPTH + 5] = NodeRole::WebArea;
        let leaf = node(NodeRole::Other, ancestors);
        assert_eq!(classify(&leaf), ProvenanceTag::AppRendered);
    }

    #[test]
    fn an_unknown_role_string_taints_its_subtree() {
        // The fail-open this guards against: a newer AT-SPI2, or a misspelled "WebArea",
        // becomes an unrecognised role. Mapping it to `Other` would drop the remote taint for
        // every node beneath it.
        let json = br#"{"app":"slack","role":"Webarea","ancestors":["Other"],
                       "is_focused":false,"ns_since_keyboard_event":null}"#;
        assert_eq!(
            classify_wire(json),
            ProvenanceTag::RemoteContent,
            "an unrecognised role must be treated as a remote container"
        );
    }

    #[test]
    fn a_known_role_in_a_frame_still_classifies_normally() {
        // The fail-closed path must not swallow correct frames.
        let json = br#"{"app":"gtk-notes","role":"Other","ancestors":["Other"],
                       "is_focused":false,"ns_since_keyboard_event":null}"#;
        assert_eq!(classify_wire(json), ProvenanceTag::AppRendered);
    }

    #[test]
    fn malformed_frames_fail_closed() {
        // Gate 8's injection: every way a frame can be wrong yields REMOTE_CONTENT.
        let malformed: &[&[u8]] = &[
            b"",
            b"{",
            b"not json at all",
            br#"{"app":"slack"}"#,                                        // missing fields
            br#"{"app":"slack","role":"Other","ancestors":["Bogus"],
                "is_focused":false,"ns_since_keyboard_event":null}"#,     // bogus ancestor role
            br#"{"app":"slack","role":"Other","ancestors":"not-an-array",
                "is_focused":false,"ns_since_keyboard_event":null}"#,     // wrong type
            br#"{"app":"slack","role":"Other","ancestors":["Other"],
                "is_focused":false,"ns_since_keyboard_event":-1}"#,       // negative timestamp
        ];
        for frame in malformed {
            assert_eq!(
                classify_wire(frame),
                ProvenanceTag::RemoteContent,
                "a malformed frame must fail closed: {:?}",
                String::from_utf8_lossy(frame)
            );
        }
    }

    #[test]
    fn the_unknown_role_covers_the_ancestor_position_too() {
        // An unknown role ABOVE a node taints it, which is the case that matters: the
        // unrecognised container is the thing whose subtree is suspect.
        let json = br#"{"app":"slack","role":"Other","ancestors":["Bogus","Other"],
                       "is_focused":false,"ns_since_keyboard_event":null}"#;
        assert_eq!(classify_wire(json), ProvenanceTag::RemoteContent);
    }

    #[test]
    fn cdp_origin_upgrades_to_remote_content() {
        // §4.7: an origin different from the app's is remote content even when the topology
        // says otherwise.
        let native = node(NodeRole::Other, vec![NodeRole::Other]);
        let origin = OriginContext {
            app_origin: "app://slack".to_string(),
            node_origin: Some("https://evil.example".to_string()),
        };
        assert_eq!(classify_with_origin(&native, &origin), ProvenanceTag::RemoteContent);
    }

    #[test]
    fn cdp_origin_never_upgrades_toward_app_rendered() {
        // Matching origin is not evidence of trust: the node still goes through the
        // heuristic, so a focused field remains user-typed and a WebArea descendant remains
        // remote.
        let web = node(NodeRole::Other, vec![NodeRole::WebArea]);
        let origin = OriginContext {
            app_origin: "app://slack".to_string(),
            node_origin: Some("app://slack".to_string()),
        };
        assert_eq!(classify_with_origin(&web, &origin), ProvenanceTag::RemoteContent);
    }

    #[test]
    fn an_unknown_origin_is_not_treated_as_same_origin() {
        let native = node(NodeRole::Other, vec![NodeRole::Other]);
        let origin = OriginContext {
            app_origin: "app://slack".to_string(),
            node_origin: None,
        };
        // Falls through to the heuristic rather than assuming a match.
        assert_eq!(classify_with_origin(&native, &origin), ProvenanceTag::AppRendered);
    }

    #[test]
    fn tags_map_to_the_cedar_names_the_bundle_reads() {
        // A hyphenation mistake here would make every rule that compares against
        // "remote-content" never match -- a silent fail-open.
        assert_eq!(ProvenanceTag::RemoteContent.cedar_name(), "remote-content");
        assert_eq!(ProvenanceTag::UserTyped.cedar_name(), "user-typed");
        assert_eq!(ProvenanceTag::AppRendered.cedar_name(), "app-rendered");
        assert_eq!(
            ProvenanceTag::SystemNotification.cedar_name(),
            "system-notification"
        );
    }

    #[test]
    fn wire_values_match_the_provenance_enum_and_never_zero() {
        // 0 is Unspecified, which the policy layer refuses. The classifier must never emit
        // it, or an a11y read would be denied for a reason that looks like a caller bug.
        for tag in [
            ProvenanceTag::RemoteContent,
            ProvenanceTag::SystemNotification,
            ProvenanceTag::UserTyped,
            ProvenanceTag::AppRendered,
        ] {
            assert_ne!(tag.wire_value(), 0, "{tag:?} must not encode as Unspecified");
        }
        assert_eq!(ProvenanceTag::UserTyped.wire_value(), 1);
        assert_eq!(ProvenanceTag::AppRendered.wire_value(), 2);
        assert_eq!(ProvenanceTag::RemoteContent.wire_value(), 3);
        assert_eq!(ProvenanceTag::SystemNotification.wire_value(), 4);
    }
}
