package in.minocraft.fairplay;

import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;

final class CombatLockout {
    private final Map<UUID, Long> lastCombat = new ConcurrentHashMap<>();
    private final long lockMillis;

    CombatLockout(long lockSeconds) { this.lockMillis = Math.max(1, lockSeconds) * 1000L; }

    void record(UUID player, long nowMillis) {
        if (player == null) return;
        lastCombat.put(player, nowMillis);
        evictExpired(nowMillis);
    }

    /**
     * The lock applies to the actor only.
     *
     * Locking the target as well meant a rule-breaker could stay immune to every
     * online moderator by landing a single hit every few minutes (issue #38), and a
     * victim of a cheater could not be frozen or muted either. The target argument is
     * kept so callers and tests stay readable, but it deliberately does not block.
     */
    boolean mayModerate(UUID actor, UUID target, long nowMillis) {
        return !locked(actor, nowMillis);
    }

    /** Platform administrators are never blocked by the combat lock. */
    boolean mayModerate(UUID actor, UUID target, long nowMillis, boolean adminBypass) {
        return adminBypass || mayModerate(actor, target, nowMillis);
    }

    /** Drop entries whose lock has expired so the map cannot grow without bound. */
    void evictExpired(long nowMillis) {
        lastCombat.entrySet().removeIf(entry -> nowMillis - entry.getValue() >= lockMillis);
    }

    int trackedPlayers() { return lastCombat.size(); }

    /** Configured lock length in seconds, for player-facing messages. */
    long lockSeconds() { return lockMillis / 1000L; }

    private boolean locked(UUID id, long nowMillis) {
        Long last = id == null ? null : lastCombat.get(id);
        return last != null && nowMillis - last < lockMillis;
    }
}
