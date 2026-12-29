package in.minocraft.fairplay;

import org.junit.jupiter.api.Test;
import java.util.UUID;
import static org.junit.jupiter.api.Assertions.*;

class CombatLockoutTest {
    private static final long NOW = 1_800_000_000_000L;

    @Test void blocksOnlyTheStaffMemberWhoWasRecentlyFighting() {
        CombatLockout lock = new CombatLockout(300);
        UUID staff = UUID.randomUUID(), target = UUID.randomUUID();
        lock.record(staff, NOW);
        assertFalse(lock.mayModerate(staff, target, NOW + 299_999));
        assertTrue(lock.mayModerate(staff, target, NOW + 300_000));
    }

    @Test void aTargetInCombatDoesNotBuyImmunityFromOtherStaff() {
        // Issue #38: previously locking the target let any rule-breaker stay immune
        // from every moderator by landing one hit every few minutes.
        CombatLockout lock = new CombatLockout(300);
        UUID cheater = UUID.randomUUID(), victim = UUID.randomUUID(), moderator = UUID.randomUUID();
        lock.record(cheater, NOW);
        lock.record(victim, NOW);
        assertTrue(lock.mayModerate(moderator, cheater, NOW + 1_000));
        assertTrue(lock.mayModerate(moderator, victim, NOW + 1_000));
    }

    @Test void administratorsBypassTheLock() {
        CombatLockout lock = new CombatLockout(300);
        UUID admin = UUID.randomUUID(), target = UUID.randomUUID();
        lock.record(admin, NOW);
        assertFalse(lock.mayModerate(admin, target, NOW + 1_000, false));
        assertTrue(lock.mayModerate(admin, target, NOW + 1_000, true));
    }

    @Test void expiredEntriesAreEvictedSoMemoryStaysBounded() {
        CombatLockout lock = new CombatLockout(300);
        UUID first = UUID.randomUUID(), second = UUID.randomUUID();
        lock.record(first, NOW);
        assertEquals(1, lock.trackedPlayers());
        lock.evictExpired(NOW + 300_000);
        assertEquals(0, lock.trackedPlayers());
        lock.record(first, NOW);
        lock.record(second, NOW + 300_001);
        assertEquals(1, lock.trackedPlayers());
    }

    @Test void nullPlayersAreIgnored() {
        CombatLockout lock = new CombatLockout(300);
        lock.record(null, NOW);
        assertEquals(0, lock.trackedPlayers());
        assertTrue(lock.mayModerate(null, null, NOW));
    }
}
