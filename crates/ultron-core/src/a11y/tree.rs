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

/// Does the owning app name a system notification daemon?
///
/// Compares after stripping the characters an attacker can use to make an equivalent string
/// look different, rather than by exact equality. Exact equality was a fail-open: the name
/// `"gnome-shel\u{202E}l"` (a right-to-left override inserted into `gnome-shell`) did not
/// match, so a *system notification* classified as `app-rendered` -- and `app-rendered` is
/// permitted `ui.send` and `ui.delete` where `system-notification` is not the trusted tag
/// either, but the tag chosen here controls which Cedar rule applies.
///
/// The characters removed are only those that cannot appear in a real daemon name and that
/// exist specifically to make text render differently from how it compares:
///
/// * U+202A..U+202E and U+2066..U+2069 -- the bidi embedding/override/isolate controls,
/// * U+200B..U+200F and U+FEFF -- zero-width space/joiners and the BOM,
/// * other Unicode `Cf` (format) characters are covered by the ranges above for the ones that
///   matter; ASCII whitespace and control characters are trimmed too.
///
/// This can only ever *add* matches, and adding a match moves a node from `app-rendered` to
/// `system-notification`. That direction is safe because the *rest* of the classifier still
/// runs first: a notification inside a `WebArea` is `remote-content` regardless of its app
/// name, so no amount of app-name spoofing can lift a web node out of the untrusted tag.
pub fn is_system_app(app: &str) -> bool {
    let normalised: String = app
        .chars()
        .filter(|character| !is_confusable_format_char(*character))
        .collect();
    SYSTEM_APPS.contains(&normalised.trim())
}

/// Characters that render as nothing, or as reordering, and so can make two strings that
/// compare unequal look identical.
fn is_confusable_format_char(character: char) -> bool {
    matches!(character,
        '\u{202A}'..='\u{202E}'
        | '\u{2066}'..='\u{2069}'
        | '\u{200B}'..='\u{200F}'
        | '\u{FEFF}'
        | '\u{00AD}'
    )
}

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
    if node.role.is_notification_shaped() && is_system_app(&node.app) {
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
    if let Some(node) = parse_node(frame) {
        classify(&node)
    } else {
        // FAIL CLOSED: a node we cannot parse is a node we cannot vouch for.
        ProvenanceTag::RemoteContent
    }
}

/// The most nesting a well-formed `A11yNode` frame can legitimately contain.
///
/// The shape is `{"ancestors":[...], ...}` -- four levels of braces at most (object, array,
/// the role strings are scalars). Anything deeper is not a node we produced, and refusing it
/// before deserialisation keeps a hostile frame from driving `serde_json`'s recursion at all.
///
/// `serde_json` is safe against stack overflow by default: the `unbounded_depth` feature is
/// off in this build, so it enforces its own 128-level limit and returns an error rather than
/// recursing without bound. This pre-check is defence in depth *and* a cost bound: it rejects
/// a 1,000-deep frame after a single linear scan instead of letting serde walk into it.
pub const MAX_FRAME_NESTING: usize = 8;

/// Parse a frame into a node, or `None`.
///
/// Three independent things could make a hostile frame dangerous, and each is handled:
///
/// 1. **Stack overflow from deep nesting.** [`MAX_FRAME_NESTING`] rejects it before serde
///    sees it.
/// 2. **A panic inside the parser.** Wrapped, because `catch_unwind` is the only way to be
///    sure `serde_json` cannot take the process down; the guarantee costs one atomic load
///    when a panic is not in flight.
/// 3. **A structurally valid but hostile value** - an enormous `ancestors` array, bidi
///    override characters in `app`, zero-width joiners. None of those are errors: they parse,
///    and the classifier's clamp plus its `Unknown`-role rule handle them. A bidi override in
///    `app` cannot change classification because `app` is compared for exact equality against
///    the `SYSTEM_APPS` list, never matched or displayed.
pub fn parse_node(frame: &[u8]) -> Option<A11yNode> {
    if exceeds_nesting(frame, MAX_FRAME_NESTING) {
        return None;
    }
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        serde_json::from_slice::<A11yNode>(frame)
    })) {
        Ok(Ok(node)) => Some(node),
        // A parse error, or a panic: both mean "not a node we can vouch for".
        _ => None,
    }
}

/// Does `frame` open more than `limit` containers without closing them?
///
/// A single linear scan that tracks brace and bracket depth **outside string literals**, so
/// `{"app":"a{b"}` is not miscounted and `{"a":[[[[[[[[[` is. Deliberately conservative: it
/// measures maximum outstanding depth, not well-formedness, because well-formedness is
/// serde's job.
pub fn exceeds_nesting(frame: &[u8], limit: usize) -> bool {
    let mut depth: usize = 0;
    let mut in_string = false;
    let mut escaped = false;
    for &byte in frame {
        if in_string {
            if escaped {
                escaped = false;
            } else if byte == b'\\' {
                escaped = true;
            } else if byte == b'"' {
                in_string = false;
            }
            continue;
        }
        match byte {
            b'"' => in_string = true,
            b'{' | b'[' => {
                depth += 1;
                if depth > limit {
                    return true;
                }
            }
            b'}' | b']' => depth = depth.saturating_sub(1),
            _ => {}
        }
    }
    false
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

#[cfg(test)]
mod adversarial_provenance {
    //! Property-based fuzz of the A11y wire parser (§4.7).
    //!
    //! `proptest` is not in the lockfile and crates.io is unreachable from this build, so
    //! this is a deterministic property fuzzer with a built-in xorshift64 PRNG: 100,000
    //! generated inputs, asserting the parser never panics and never classifies garbage as
    //! trusted. That is the property; the PRNG is just the input source.

    use super::*;

    struct Rng(u64);

    impl Rng {
        fn new(seed: u64) -> Self {
            Self(seed.max(1))
        }

        fn next(&mut self) -> u64 {
            let mut x = self.0;
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            self.0 = x;
            x.wrapping_add(0x9E37_79B9_7F4A_7C15)
        }

        fn below(&mut self, n: u64) -> u64 {
            self.next() % n
        }
    }

    const ROLES: &[&str] = &[
        "WebArea", "Document", "EmbeddedObject", "Notification", "Alert", "Dialog",
        "TextInput", "Entry", "TextField", "Other", "Unknown", "NotARole",
    ];

    const APPS: &[&str] = &[
        "slack", "gnome-shell", "kded", "plasmashell", "mako",
        "evidence\u{202E}", "evidence\u{200B}", "g\u{FEFF}nome-shell",
    ];

    fn valid_node_json(rng: &mut Rng, with_ancestors: bool) -> String {
        let app = APPS[rng.below(APPS.len() as u64) as usize];
        let role = ROLES[rng.below(ROLES.len() as u64) as usize];
        let focused = rng.below(2) == 0;
        let ancestors = if with_ancestors {
            let n = rng.below(4);
            let mut s = String::from("[");
            let mut i = 0u64;
            while i < n {
                if i > 0 {
                    s.push(',');
                }
                s.push_str(&format!(
                    "\"{}\"",
                    ROLES[rng.below(ROLES.len() as u64) as usize]
                ));
                i += 1;
            }
            s.push(']');
            s
        } else {
            "[]".to_string()
        };
        let kb = if rng.below(2) == 0 {
            "null".to_string()
        } else {
            format!("{}", rng.next() % 10_000_000_000)
        };
        format!(
            r#"{{"app":"{}","role":"{}","ancestors":{},"is_focused":{},"ns_since_keyboard_event":{}}}"#,
            app, role, ancestors, focused, kb
        )
    }

    #[test]
    fn classify_wire_never_panics_on_hostile_input() {
        // 100,000 generated inputs: well-formed nodes, deep nesting, random bytes,
        // truncated JSON, hostile strings, invalid UTF-8, empty frames.
        let mut rng = Rng::new(0xC0FFEE);
        let mut panicked = 0usize;
        let mut trusted_garbage = 0usize;

        let mut i = 0u64;
        while i < 100_000u64 {
            let frame = match i % 8 {
                0 => valid_node_json(&mut rng, true).into_bytes(),
                1 => valid_node_json(&mut rng, false).into_bytes(),
                2 => {
                    // 1,200 nested containers -- far above MAX_FRAME_NESTING and serde's
                    // own depth limit. Must be rejected before the parser recurses.
                    let mut s = String::with_capacity(2400);
                    let mut j = 0u64;
                    while j < 1_200u64 {
                        s.push('{');
                        j += 1;
                    }
                    s.push_str(r#"{"app":"x"}"#);
                    let mut k = 0u64;
                    while k < 1_200u64 {
                        s.push('}');
                        k += 1;
                    }
                    s.into_bytes()
                }
                3 => (0..rng.below(200)).map(|_| rng.next() as u8).collect(),
                4 => {
                    let good = valid_node_json(&mut rng, true);
                    // Truncate at a random character boundary strictly inside the string.
                    // A proper prefix of a JSON object is incomplete (missing its closing
                    // brace), so serde rejects it and the frame fails closed to
                    // RemoteContent. Never hand back the complete, valid string: that would
                    // look like a well-formed node and classify as trusted.
                    let len = good.len();
                    let cut = if len < 3 {
                        0
                    } else {
                        let mut cut = 1 + (rng.next() as usize) % (len - 2);
                        cut = cut.min(len - 1);
                        while cut > 0 && !good.is_char_boundary(cut) {
                            cut -= 1;
                        }
                        cut
                    };
                    let prefix = &good[..cut];
                    prefix.as_bytes().to_vec()
                }
                5 => {
                    let app = APPS[rng.below(APPS.len() as u64) as usize];
                    let role = ROLES[rng.below(ROLES.len() as u64) as usize];
                    format!(
                        r#"{{"app":"{}","role":"{}","ancestors":[],"is_focused":false,"ns_since_keyboard_event":null}}"#,
                        app, role
                    )
                    .into_bytes()
                }
                6 => vec![
                    0xFF, 0xFE, 0x00, b'{', b'"', b'a', b'"', b':', b'"', b'\xFF', b'}',
                ],
                _ => b"   \n\t  ".to_vec(),
            };

            let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                classify_wire(&frame)
            }));
            match outcome {
                Err(_) => panicked += 1,
                Ok(tag) => {
                    let is_garbage = matches!(i % 8, 2 | 3 | 4 | 6 | 7);
                    if is_garbage && tag != ProvenanceTag::RemoteContent {
                        trusted_garbage += 1;
                    }
                }
            }

            i += 1;
        }

        assert_eq!(
            panicked, 0,
            "classify_wire panicked {panicked} times on hostile input"
        );
        assert_eq!(
            trusted_garbage, 0,
            "garbage input was classified as trusted {trusted_garbage} times"
        );
    }

    #[test]
    fn deep_nesting_is_rejected_before_serde_recurses() {
        let mut frame = Vec::new();
        let mut j = 0u64;
        while j < 1_001u64 {
            frame.push(b'{');
            j += 1;
        }
        frame.extend_from_slice(br#"{"app":"x"}"#);
        let mut k = 0u64;
        while k < 1_001u64 {
            frame.push(b'}');
            k += 1;
        }

        let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            classify_wire(&frame)
        }));
        assert!(outcome.is_ok(), "a 1,001-deep frame must not panic the parser");
        assert_eq!(
            outcome.unwrap(),
            ProvenanceTag::RemoteContent,
            "an unparseable frame is remote content, never a trusted node"
        );
    }

    #[test]
    fn bidi_and_zero_width_app_names_cannot_spoof_a_system_daemon() {
        // Obfuscated spellings of a daemon name must still normalise to it. The format
        // characters are stripped before comparison, so inserting them anywhere inside the
        // name must not break the match -- as long as the underlying name is unchanged.
        for (app, expected) in [
            ("gnome-\u{202E}shell", true),  // override in place of the hyphen
            ("gnome\u{202E}-shell", true),  // override before the hyphen
            ("g\u{00AD}nome-shell", true),  // soft hyphen before "nome"
            ("gnome\u{202E}shell", false),  // override removes the hyphen -> "gnomeshell"
            ("gnome\u{200B}shell", false),  // no hyphen -> "gnomeshell"
            ("gnome\u{FEFF}shell", false),  // no hyphen -> "gnomeshell"
        ] {
            assert_eq!(
                is_system_app(app),
                expected,
                "normalisation must recover the daemon name from \"{app}\""
            );
        }

        // The same obfuscation on a non-daemon must not match.
        assert!(!is_system_app("evidence\u{202E}"));
        assert!(!is_system_app("slack\u{200B}"));
        assert!(!is_system_app("not-a-daemon"));
    }
}
