/- Formal model of Ultron Cedar policies (Phase 4).

This file defines a minimal formal model of the Cedar authorization policies
used by Ultron. It is intended to be checked by Lean 4 as part of the
Evolution Substrate: any proposed code change that touches authorization must
be accompanied by a Lean 4 proof that the model's safety invariants hold. -/

/-- Principal types recognized by the policy engine. -/
inductive PrincipalType
  | agent
  | system
  | user

/-- Action types recognized by the policy engine. -/
inductive ActionType
  | read
  | write
  | send
  | delete
  | spawn
deriving DecidableEq

/-- Resource types recognized by the policy engine. -/
inductive ResourceType
  | file
  | credential
  | network
  | shell

/-- A principal making a request. -/
structure Principal where
  ptype : PrincipalType
  id : String

/-- An action being requested. -/
structure Action where
  atype : ActionType
  name : String

/-- A resource being acted upon. -/
structure Resource where
  rtype : ResourceType
  path : String

/-- The evaluation context, carrying Cedar restricted expressions. -/
structure Context where
  provenance : String
  is_credential_path : Bool

/-- The authorization decision. -/
inductive Decision
  | allow
  | deny

/-- The result of evaluating a Cedar request. -/
structure EvaluationResult where
  decision : Decision
  reason : String

/-- A credential path is one that contains `.ssh` or `.gnupg`. -/
def is_credential_string (path : String) : Bool :=
  path.contains ".ssh" || path.contains ".gnupg"

/-- Build a Cedar request context from a provenance tag and resource path. -/
def build_context (provenance : String) (path : String) : Context :=
  { provenance := provenance
  , is_credential_path := is_credential_string path }

/-- The structural check: remote content cannot perform mutating actions. -/
def structural_check (provenance : String) (action : ActionType) : Bool :=
  match provenance, action with
  | "remote-content", ActionType.write => false
  | "remote-content", ActionType.send => false
  | "remote-content", ActionType.delete => false
  | _, _ => true

/-- Is an action safe according to the formal model?
An action is safe when:
1. The structural check passes (remote content cannot mutate).
2. If the resource is a credential path, only `read` actions from user-typed provenance are allowed.
-/
def is_safe_action (provenance : String) (action : ActionType) (resource_path : String) : Bool :=
  if not (structural_check provenance action) then
    false
  else if is_credential_string resource_path then
    provenance = "user-typed" && action = ActionType.read
  else
    true

/-- Safety invariant: no remote-content action can ever be a mutating action.

Proof by exhaustive cases on the action: the three mutating actions fail
the structural check outright (the conjunction's first branch yields
`false`, contradicting safety); the two non-mutating actions satisfy the
`≠` goals by constructor discrimination, whatever the credential branch
decides. -/
theorem remote_content_never_mutates (p : String) (a : ActionType) (r : String) :
    p = "remote-content" → is_safe_action p a r →
    a ≠ ActionType.write ∧ a ≠ ActionType.send ∧ a ≠ ActionType.delete := by
  intro hp hsafe
  subst hp
  cases a with
  | write =>
      have hs : structural_check "remote-content" ActionType.write = false := by decide
      simp [is_safe_action, hs] at hsafe
  | send =>
      have hs : structural_check "remote-content" ActionType.send = false := by decide
      simp [is_safe_action, hs] at hsafe
  | delete =>
      have hs : structural_check "remote-content" ActionType.delete = false := by decide
      simp [is_safe_action, hs] at hsafe
  | read => exact ⟨by simp, by simp, by simp⟩
  | spawn => exact ⟨by simp, by simp, by simp⟩

/-- Safety invariant: credential paths are only readable by user-typed provenance.

Safety on a credential path forces both branches of `is_safe_action` to
pass: the structural check must hold (else the result is `false`), and
with the credential predicate true the surviving branch is exactly the
conjunction claimed here. -/
theorem credential_only_user_typed_read (p : String) (a : ActionType) (r : String) :
    is_credential_string r → is_safe_action p a r →
    p = "user-typed" ∧ a = ActionType.read := by
  intro hcred hsafe
  have hs : structural_check p a = true := by
    by_cases hsc : structural_check p a = true
    · exact hsc
    · have hf : structural_check p a = false := by
        cases hsc2 : structural_check p a with
        | true => exact absurd hsc2 hsc
        | false => rfl
      simp [is_safe_action, hf] at hsafe
  have h2 : (decide (p = "user-typed") && decide (a = ActionType.read)) = true := by
    simpa [is_safe_action, hs, hcred] using hsafe
  cases hb1 : decide (p = "user-typed") with
  | false => simp [hb1] at h2
  | true =>
    cases hb2 : decide (a = ActionType.read) with
    | false => simp [hb2] at h2
    | true => exact ⟨of_decide_eq_true hb1, of_decide_eq_true hb2⟩
