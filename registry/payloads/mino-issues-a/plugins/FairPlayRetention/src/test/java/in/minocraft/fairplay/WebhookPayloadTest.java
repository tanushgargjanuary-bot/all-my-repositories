package in.minocraft.fairplay;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;

class WebhookPayloadTest {
    @Test void everyPayloadDisablesMentions() {
        // Issue #37: player-supplied /report text used to reach the owner webhook as
        // live @everyone / @here / <@&role> mentions.
        String payload = WebhookPayload.build("Player report from Steve: @everyone <@&123456789>");
        assertTrue(payload.contains("\"allowed_mentions\":{\"parse\":[]}"));
    }

    @Test void controlCharactersCannotForgeLogLinesOrBreakJson() {
        String payload = WebhookPayload.build("line one\nline two\u0007\u001fend");
        assertFalse(payload.chars().anyMatch(c -> c < 0x20), "payload must not contain raw control characters");
        assertTrue(payload.contains("line one"));
        assertTrue(payload.contains("line two"));
    }

    @Test void escapingCoversEveryJsonReservedCharacter() {
        assertEquals("a\\nb\\tc", WebhookPayload.escapeJson("a\nb\tc"));
        assertEquals("\\\"quoted\\\"", WebhookPayload.escapeJson("\"quoted\""));
        assertEquals("back\\\\slash", WebhookPayload.escapeJson("back\\slash"));
        assertEquals("\\u0000\\u0007\\u001f", WebhookPayload.escapeJson("\u0000\u0007\u001f"));
        assertEquals("\\b\\f", WebhookPayload.escapeJson("\b\f"));
    }

    @Test void longMessagesAreTruncatedToDiscordsLimit() {
        String payload = WebhookPayload.build("x".repeat(5000));
        assertTrue(payload.length() < WebhookPayload.MAX_CONTENT_CHARS + 200,
                "payload length should stay near the 2000 character content limit");
        assertTrue(payload.contains("\"allowed_mentions\":{\"parse\":[]}"));
    }

    @Test void nullAndEmptyMessagesAreSafe() {
        assertEquals("{\"content\":\"\",\"allowed_mentions\":{\"parse\":[]}}", WebhookPayload.build(null));
        assertEquals("{\"content\":\"\",\"allowed_mentions\":{\"parse\":[]}}", WebhookPayload.build(""));
    }
}
