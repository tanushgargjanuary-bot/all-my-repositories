"""P10 — minimal DAG planner: A→B→C chains only.

Enough to exercise §3.8's "a worker failure marks the node FAILED" and the supervisor's
restart accounting. It is NOT the §3 scheduler: no fan-out, no fan-in, no retry DAG, no
lease. Chains are the smallest structure in which a node can depend on another, which is
all the Phase 1 gates need.
"""
import enum


class NodeState(enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class Node:
    def __init__(self, node_id, tool_name, fail_reason=None):
        self.node_id = node_id
        self.tool_name = tool_name
        self.state = NodeState.PENDING
        self.fail_reason = fail_reason
        self.result = None

    def __repr__(self):
        return f"Node({self.node_id}, {self.tool_name}, {self.state.value})"


class ChainPlan:
    """Ordered chain; node[i] may only run after node[i-1] is DONE."""

    def __init__(self, nodes):
        self.nodes = list(nodes)
        self._i = 0

    def next_runnable(self):
        if self._i >= len(self.nodes):
            return None
        n = self.nodes[self._i]
        return n if n.state is NodeState.PENDING else None

    def advance(self):
        self._i += 1

    def mark_failed(self, node, reason):
        node.state = NodeState.FAILED
        node.fail_reason = reason
        # downstream nodes stay PENDING; the plan is stalled, not silently skipped
        for later in self.nodes[self._i + 1:]:
            later.fail_reason = f"BLOCKED_BY_{node.node_id}"

    def all_done(self):
        return all(n.state is NodeState.DONE for n in self.nodes)

    def any_failed(self):
        return any(n.state is NodeState.FAILED for n in self.nodes)
