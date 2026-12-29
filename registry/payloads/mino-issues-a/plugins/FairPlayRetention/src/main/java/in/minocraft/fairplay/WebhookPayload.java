package in.minocraft.fairplay;

import java.util.Locale;

/**
 * Builds Discord webhook JSON without letting player-supplied text reach the
 * channel in a form that can ping people, break the JSON, or exceed the payload
 * limit (issue #37).
 */
final class WebhookPayload {
    /** Discord rejects content longer than this many characters. */
    static final int MAX_CONTENT_CHARS = 2000;

    private WebhookPayload() {}

    static String build(String message) {
        String content = truncate(sanitize(message));
        // allowed_mentions with an empty parse list disables @everyone, @here and
        // role/user pings for this payload regardless of the message body.
        return "{\"content\":\"" + escapeJson(content) + "\",\"allowed_mentions\":{\"parse\":[]}}";
    }

    /** Replace control characters so a player cannot forge extra log lines. */
    static String sanitize(String message) {
        if (message == null || message.isEmpty()) return "";
        StringBuilder out = new StringBuilder(message.length());
        message.codePoints().forEach(codePoint -> {
            if (codePoint == '\n' || codePoint == '\r' || codePoint == '\t') {
                out.append(' ');
            } else if (Character.isISOControl(codePoint)) {
                out.append(' ');
            } else {
                out.appendCodePoint(codePoint);
            }
        });
        return out.toString();
    }

    static String truncate(String text) {
        if (text == null) return "";
        if (text.codePointCount(0, text.length()) <= MAX_CONTENT_CHARS) return text;
        int end = text.offsetByCodePoints(0, MAX_CONTENT_CHARS);
        return text.substring(0, end);
    }

    /**
     * Escapes every character that JSON forbids unescaped, including U+0000-U+001F
     * beyond the newline/tab pair the old helper handled, so Discord never answers
     * with a 400 that puts the webhook into backoff and drops real alerts.
     */
    static String escapeJson(String value) {
        if (value == null || value.isEmpty()) return "";
        StringBuilder out = new StringBuilder(value.length() + 16);
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            switch (c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                case '\b' -> out.append("\\b");
                case '\f' -> out.append("\\f");
                default -> {
                    if (c < 0x20 || c == 0x7f) {
                        out.append(String.format(Locale.ROOT, "\\u%04x", (int) c));
                    } else {
                        out.append(c);
                    }
                }
            }
        }
        return out.toString();
    }
}
