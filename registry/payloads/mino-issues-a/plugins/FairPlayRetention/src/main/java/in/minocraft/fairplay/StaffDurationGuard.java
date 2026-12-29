package in.minocraft.fairplay;

import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class StaffDurationGuard {
    enum Result { ALLOW, BLOCK_HELPER_COMMAND, BLOCK_DURATION, BLOCK_PERMANENT, BLOCK_AMBIGUOUS_DURATION }
    private static final long HELPER_LIMIT_SECONDS = 1_800L;
    private static final long MOD_LIMIT_SECONDS = 86_400L;
    private static final Pattern PART = Pattern.compile("(\\d+)([smhd])", Pattern.CASE_INSENSITIVE);
    private static final Pattern BARE_NUMBER = Pattern.compile("\\d+");

    /**
     * Aliases used by the common punishment plugins (EssentialsX, LiteBans and
     * friends). Only the root label is matched before the colon is stripped, so a
     * helper could otherwise reach an uncapped punishment through /eban etc.
     */
    private static final Map<String, String> ALIASES = Map.ofEntries(
            Map.entry("eban", "ban"),
            Map.entry("ipban", "ban"),
            Map.entry("banip", "ban"),
            Map.entry("ban-ip", "ban"),
            Map.entry("etempban", "tempban"),
            Map.entry("tban", "tempban"),
            Map.entry("tempipban", "tempban"),
            Map.entry("iptempban", "tempban"),
            Map.entry("emute", "mute"),
            Map.entry("muteip", "mute"),
            Map.entry("ipmute", "mute"));

    private StaffDurationGuard() {}

    static Result evaluate(String[] args, boolean helper, boolean mod, boolean admin) {
        if (admin || (!helper && !mod) || args == null || args.length == 0) return Result.ALLOW;
        String command = canonical(args[0]);
        if (helper && !mod) {
            if (command.equals("ban") || command.equals("tempban") || command.equals("kick")) return Result.BLOCK_HELPER_COMMAND;
            if (command.equals("mute") || command.equals("tempmute")) return checkDuration(args, HELPER_LIMIT_SECONDS);
            return Result.ALLOW;
        }
        if (mod) {
            if (command.equals("ban")) return Result.BLOCK_PERMANENT;
            if (command.equals("mute") || command.equals("tempmute") || command.equals("tempban")) {
                return checkDuration(args, MOD_LIMIT_SECONDS);
            }
        }
        return Result.ALLOW;
    }

    /** Root label with any namespaced plugin prefix removed and aliases resolved. */
    static String canonical(String label) {
        if (label == null) return "";
        String command = label.trim().toLowerCase(Locale.ROOT);
        int colon = command.lastIndexOf(':');
        if (colon >= 0) command = command.substring(colon + 1);
        return ALIASES.getOrDefault(command, command);
    }

    private static Result checkDuration(String[] args, long limitSeconds) {
        // A bare number has no defined unit: EssentialsX reads it as seconds, other
        // plugins read minutes and some read ticks. Treating it as safe would let a
        // helper's "365" mean 365 days, so ambiguous input is refused outright
        // instead of guessed (issue #41).
        if (hasBareNumericDuration(args)) return Result.BLOCK_AMBIGUOUS_DURATION;
        Long duration = durationArgument(args);
        if (duration == null) return Result.BLOCK_PERMANENT;
        return duration <= limitSeconds ? Result.ALLOW : Result.BLOCK_DURATION;
    }

    private static boolean hasBareNumericDuration(String[] args) {
        for (int i = 1; i < args.length; i++) {
            String token = args[i] == null ? "" : args[i].trim();
            // Usernames must start with a letter, so an all-digit token is a duration.
            if (BARE_NUMBER.matcher(token).matches()) return true;
        }
        return false;
    }

    /**
     * Duration is normally args[2], but flags such as -s and optional arguments can
     * shift it, so fall back to the first duration-shaped token.
     */
    private static Long durationArgument(String[] args) {
        if (args.length > 2) {
            Long positional = parseDurationSeconds(args[2]);
            if (positional != null) return positional;
        }
        for (int i = 1; i < args.length; i++) {
            String token = args[i] == null ? "" : args[i].trim();
            if (token.isEmpty() || token.startsWith("-")) continue;
            Long parsed = parseDurationSeconds(token);
            if (parsed != null) return parsed;
        }
        return null;
    }

    static Long parseDurationSeconds(String input) {
        if (input == null || input.isBlank()) return null;
        String value = input.trim().toLowerCase(Locale.ROOT);
        // Ambiguous: require an explicit s/m/h/d unit (see checkDuration).
        if (BARE_NUMBER.matcher(value).matches()) return null;
        Matcher matcher = PART.matcher(value);
        int end = 0;
        long total = 0;
        while (matcher.find()) {
            if (matcher.start() != end) return null;
            long amount;
            try { amount = Long.parseLong(matcher.group(1)); } catch (NumberFormatException ex) { return null; }
            long multiplier = switch (matcher.group(2).toLowerCase(Locale.ROOT)) {
                case "s" -> 1L;
                case "m" -> 60L;
                case "h" -> 3_600L;
                case "d" -> 86_400L;
                default -> 0L;
            };
            try { total = Math.addExact(total, Math.multiplyExact(amount, multiplier)); }
            catch (ArithmeticException ex) { return null; }
            end = matcher.end();
        }
        return end == value.length() && end > 0 && total > 0 ? total : null;
    }
}
