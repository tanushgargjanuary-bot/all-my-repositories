package in.minocraft.fairplay;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class StaffDurationGuardTest {
    private String[] cmd(String command, String duration) {
        return new String[]{command, "Player", duration, "reason"};
    }

    @Test void helperCanOnlyMuteForAtMostThirtyMinutes() {
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(cmd("tempmute", "30m"), true, false, false));
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(cmd("mute", "1800s"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_DURATION, StaffDurationGuard.evaluate(cmd("tempmute", "31m"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(new String[]{"mute", "Player"}, true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(cmd("mute", "0s"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(cmd("tempmute", "0s"), true, false, false));
    }

    @Test void helperCannotBanOrKick() {
        for (String command : new String[]{"ban", "tempban", "kick"}) {
            assertEquals(StaffDurationGuard.Result.BLOCK_HELPER_COMMAND,
                    StaffDurationGuard.evaluate(cmd(command, "10m"), true, false, false));
        }
    }

    @Test void helperCannotReachPunishmentsThroughAliases() {
        // Issue #41: /eban, /etempban and /tban used to fall through as "not a
        // punishment command" and skip both the command block and the duration cap.
        for (String command : new String[]{"eban", "ipban", "banip", "ban-ip"}) {
            assertEquals(StaffDurationGuard.Result.BLOCK_HELPER_COMMAND,
                    StaffDurationGuard.evaluate(cmd(command, "10m"), true, false, false), command);
        }
        for (String command : new String[]{"etempban", "tban", "tempipban"}) {
            assertEquals(StaffDurationGuard.Result.BLOCK_HELPER_COMMAND,
                    StaffDurationGuard.evaluate(cmd(command, "10m"), true, false, false), command);
        }
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(cmd("emute", "20m"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_DURATION, StaffDurationGuard.evaluate(cmd("muteip", "45m"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(cmd("ipban", "1d"), false, true, false));
    }

    @Test void namespacedCommandsAreResolvedToTheirRootLabel() {
        assertEquals(StaffDurationGuard.Result.BLOCK_HELPER_COMMAND,
                StaffDurationGuard.evaluate(cmd("essentials:ban", "10m"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_DURATION,
                StaffDurationGuard.evaluate(cmd("essentials:tempmute", "45m"), true, false, false));
    }

    @Test void ambiguousBareNumbersAreRefusedInsteadOfGuessed() {
        // "365" means seconds to one plugin, minutes to another, ticks to a third.
        assertNull(StaffDurationGuard.parseDurationSeconds("365"));
        assertNull(StaffDurationGuard.parseDurationSeconds("1800"));
        assertEquals(StaffDurationGuard.Result.BLOCK_AMBIGUOUS_DURATION,
                StaffDurationGuard.evaluate(cmd("tempmute", "365"), true, false, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_AMBIGUOUS_DURATION,
                StaffDurationGuard.evaluate(cmd("tempban", "500"), false, true, false));
    }

    @Test void flagsAndModifiersDoNotHideTheDuration() {
        String[] withSilentFlag = {"tempmute", "Player", "-s", "30m", "reason"};
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(withSilentFlag, true, false, false));
        String[] overCapWithFlag = {"tempmute", "Player", "-s", "45m", "reason"};
        assertEquals(StaffDurationGuard.Result.BLOCK_DURATION, StaffDurationGuard.evaluate(overCapWithFlag, true, false, false));
    }

    @Test void modCanTempMuteAndTempbanUpToTwentyFourHours() {
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(cmd("tempmute", "24h"), false, true, false));
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(cmd("tempban", "86400s"), false, true, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_DURATION, StaffDurationGuard.evaluate(cmd("tempban", "24h1s"), false, true, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(cmd("ban", "1d"), false, true, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(new String[]{"tempban", "Player"}, false, true, false));
        assertEquals(StaffDurationGuard.Result.BLOCK_PERMANENT, StaffDurationGuard.evaluate(cmd("tempban", "0s"), false, true, false));
    }

    @Test void adminAndNonStaffAreNotRestricted() {
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(new String[]{"ban", "Player"}, true, true, true));
        assertEquals(StaffDurationGuard.Result.ALLOW, StaffDurationGuard.evaluate(new String[]{"ban", "Player"}, false, false, false));
    }

    @Test void parsesSimpleAndCompoundDurationsWithoutOverflow() {
        assertEquals(1800L, StaffDurationGuard.parseDurationSeconds("30m"));
        assertEquals(86400L, StaffDurationGuard.parseDurationSeconds("1d"));
        assertEquals(5400L, StaffDurationGuard.parseDurationSeconds("1h30m"));
        assertNull(StaffDurationGuard.parseDurationSeconds("0m"));
        assertNull(StaffDurationGuard.parseDurationSeconds("999999999999999999999d"));
        assertNull(StaffDurationGuard.parseDurationSeconds("1x"));
    }
}
