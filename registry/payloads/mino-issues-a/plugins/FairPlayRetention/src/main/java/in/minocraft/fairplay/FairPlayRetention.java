package in.minocraft.fairplay;

import net.luckperms.api.LuckPerms;
import net.luckperms.api.LuckPermsProvider;
import net.luckperms.api.node.Node;
import net.luckperms.api.model.user.User;
import org.bukkit.Bukkit;
import org.bukkit.ChatColor;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.EntityDamageByEntityEvent;
import org.bukkit.event.player.PlayerCommandPreprocessEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.event.server.ServerCommandEvent;
import org.bukkit.entity.Projectile;
import org.bukkit.plugin.java.JavaPlugin;
import org.bukkit.configuration.file.YamlConfiguration;

import java.io.File;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.sql.SQLException;
import java.time.Duration;
import java.time.LocalDate;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.logging.Level;

public final class FairPlayRetention extends JavaPlugin implements Listener {
    private static final long MINUTE_SECONDS = 60L;
    private final IndiaClock indiaClock = new IndiaClock();
    private final Map<UUID, Long> lastReportAt = new ConcurrentHashMap<>();
    private CombatLockout combatLockout;
    private final Map<UUID, PlayerState> stateCache = new ConcurrentHashMap<>();
    private final Map<UUID, Long> lastAccountingMillis = new ConcurrentHashMap<>();
    private final Set<UUID> notifiedLimit = ConcurrentHashMap.newKeySet();
    private LuckPerms luckPerms;
    private UsageStore store;
    private HttpClient http;
    private long graceMillis;
    private long dailyLimitSeconds;
        private long reportCooldownMillis;
    private String trialGroup, restrictedGroup, passGroup;
    private String bypassPermission;
    private List<String> gatedCommands, moderationCommands;
    private List<String> gatedPermissions;
    private String ownerWebhookUrl, staffWebhookUrl;
    private final Map<String, AtomicLong> webhookRateBuckets = new ConcurrentHashMap<>();
    private final AtomicLong webhookBackoffUntilNanos = new AtomicLong();
    private final AtomicLong webhookFailureCount = new AtomicLong();
    private final AtomicBoolean webhookInFlight = new AtomicBoolean(false);
    private int taskId = -1;

    @Override public void onEnable() {
        saveDefaultConfig();
        reloadConfig();
        graceMillis = Math.max(0, getConfig().getLong("grace-days", 3)) * 86_400_000L;
        dailyLimitSeconds = Math.max(1, getConfig().getLong("daily-free-minutes", 45)) * MINUTE_SECONDS;
        combatLockout = new CombatLockout(Math.max(1, getConfig().getLong("combat.lock-seconds", 300)));
        reportCooldownMillis = Math.max(1, getConfig().getLong("discord.report-cooldown-seconds", 60)) * 1000L;
        trialGroup = getConfig().getString("trial-group", "trial_vip");
        restrictedGroup = getConfig().getString("restricted-group", "restricted");
        passGroup = getConfig().getString("pass-group", "supporter");
        bypassPermission = getConfig().getString("bypass-permission", "fairplayretention.bypass");
        gatedCommands = normalizedList(getConfig().getStringList("gated-commands"));
        moderationCommands = normalizedList(getConfig().getStringList("combat.moderation-commands"));
        gatedPermissions = getConfig().getStringList("gated-permissions");
        File repositorySecretsFile = new File("configs/plugins/FairPlayRetention/secrets.yml");
        File pluginDataSecretsFile = new File(getDataFolder(), "secrets.yml");
        File secretsFile = repositorySecretsFile.isFile() ? repositorySecretsFile : pluginDataSecretsFile;
        YamlConfiguration secrets = secretsFile.isFile()
                ? YamlConfiguration.loadConfiguration(secretsFile) : new YamlConfiguration();
        if (!secretsFile.isFile()) {
            getLogger().info("secrets.yml not found in configs/ or plugin data; using embedded H2 and environment webhook fallbacks.");
        }
        // Honor the configurable variable names instead of ignoring them (issue #37).
        String ownerWebhookEnv = firstNonBlank(getConfig().getString("discord.owner-webhook-env"), "FAIRPLAY_OWNER_WEBHOOK");
        String staffWebhookEnv = firstNonBlank(getConfig().getString("discord.staff-webhook-env"), "FAIRPLAY_STAFF_WEBHOOK");
        ownerWebhookUrl = firstNonBlank(secrets.getString("discord-owner-webhook"), System.getenv(ownerWebhookEnv));
        staffWebhookUrl = firstNonBlank(secrets.getString("discord-staff-webhook"), System.getenv(staffWebhookEnv));

        try {
            luckPerms = LuckPermsProvider.get();
        } catch (IllegalStateException ex) {
            getLogger().severe("LuckPerms API unavailable; FairPlayRetention is disabling.");
            Bukkit.getPluginManager().disablePlugin(this);
            return;
        }

        try {
            String mysqlUrl = secrets.getString("mysql-url", "").trim();
            String mysqlUsername = secrets.getString("mysql-username", "").trim();
            String mysqlPassword = secrets.getString("mysql-password", "");
            store = UsageStore.openWithUrl(getDataFolder().toPath(),
                    getConfig().getString("storage.h2-file", "data/fairplay-retention"),
                    mysqlUrl, mysqlUsername, mysqlPassword);
        } catch (Exception ex) {
            getLogger().log(Level.SEVERE, "Could not initialize MySQL or embedded H2 storage.", ex);
            Bukkit.getPluginManager().disablePlugin(this);
            return;
        }

        http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
        Bukkit.getPluginManager().registerEvents(this, this);
        taskId = Bukkit.getScheduler().scheduleSyncRepeatingTask(this, this::tickOnlinePlayers, 1200L, 1200L);
        getLogger().info("FairPlayRetention enabled. Storage: "
                + (secrets.getString("mysql-url", "").isBlank() ? "embedded H2" : "MySQL")
                + "; timezone: Asia/Kolkata.");
    }

    private List<String> normalizedList(List<String> source) {
        List<String> result = new ArrayList<>();
        for (String item : source) {
            String value = item.trim().toLowerCase(Locale.ROOT);
            while (value.startsWith("/")) value = value.substring(1);
            if (!value.isBlank()) result.add(value);
        }
        return Collections.unmodifiableList(result);
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void onJoin(PlayerJoinEvent event) {
        Player player = event.getPlayer();
        Bukkit.getScheduler().runTaskAsynchronously(this, () -> {
            try {
                LocalDate today = indiaClock.today();
                long joinedAt = indiaClock.millis();
                PlayerState state = store.loadOrCreate(player.getUniqueId(), joinedAt, today);
                Bukkit.getScheduler().runTask(this, () -> {
                    stateCache.put(player.getUniqueId(), state);
                    lastAccountingMillis.put(player.getUniqueId(), joinedAt);
                    if (player.isOnline()) {
                        refreshAccess(player, state);
                        if (RetentionAccounting.isRestricted(state, joinedAt, graceMillis, dailyLimitSeconds)
                                && notifiedLimit.add(player.getUniqueId())) {
                            player.sendMessage(ChatColor.YELLOW
                                    + "Your 45 minutes of daily Ranked time are used. Unranked remains available; your allowance resets at 00:00 IST.");
                        }
                    }
                });
            } catch (SQLException ex) {
                getLogger().log(Level.SEVERE, "Could not load player access state for " + player.getUniqueId(), ex);
                Bukkit.getScheduler().runTask(this, () -> { if (player.isOnline()) player.sendMessage(ChatColor.RED + "Your access state could not be loaded. Please reconnect later."); });
            }
        });
    }

    private void tickOnlinePlayers() {
        LocalDate today = indiaClock.today();
        long now = indiaClock.millis();
        for (Player player : Bukkit.getOnlinePlayers()) {
            UUID id = player.getUniqueId();
            long previousMillis = lastAccountingMillis.getOrDefault(id, now);
            lastAccountingMillis.put(id, now);
            Bukkit.getScheduler().runTaskAsynchronously(this, () -> {
                try {
                    PlayerState before = store.loadOrCreate(id, now, today);
                    if (RetentionAccounting.isExempt(before, now, graceMillis)) {
                        Bukkit.getScheduler().runTask(this, () -> refreshAccessIfOnline(player, before));
                        return;
                    }
                    long eligibleFrom = RetentionAccounting.eligibleStartMillis(before, previousMillis, graceMillis);
                    long elapsedSeconds = RetentionAccounting.elapsedSeconds(eligibleFrom, now);
                    if (elapsedSeconds <= 0) return;
                    addSecondsAcrossIstMidnight(id, eligibleFrom, now, elapsedSeconds);
                    PlayerState after = store.load(id, today);
                    if (after != null) Bukkit.getScheduler().runTask(this, () -> {
                        stateCache.put(id, after);
                        if (player.isOnline()) {
                            refreshAccess(player, after);
                            if (after.dailyLimitReached(dailyLimitSeconds) && notifiedLimit.add(id)) {
                                player.sendMessage(ChatColor.YELLOW
                                        + "Your 45 minutes of daily Ranked time are used. Unranked remains available; your allowance resets at 00:00 IST.");
                            }
                        }
                    });
                } catch (SQLException ex) {
                    getLogger().log(Level.WARNING, "Could not update daily playtime for " + id, ex);
                }
            });
        }
    }

    private void addSecondsAcrossIstMidnight(UUID id, long fromMillis, long toMillis, long elapsedSeconds) throws SQLException {
        for (RetentionAccounting.DailySlice slice : RetentionAccounting.splitAcrossIstMidnight(fromMillis, toMillis, elapsedSeconds)) {
            store.addDailySeconds(id, slice.day(), slice.seconds());
        }
    }

    @EventHandler public void onQuit(PlayerQuitEvent event) {
        UUID id = event.getPlayer().getUniqueId();
        Long previous = lastAccountingMillis.remove(id);
        PlayerState state = stateCache.remove(id);
        long now = indiaClock.millis();
        notifiedLimit.remove(id);
        if (previous == null || state == null || RetentionAccounting.isExempt(state, now, graceMillis)) return;
        long eligibleFrom = RetentionAccounting.eligibleStartMillis(state, previous, graceMillis);
        long elapsed = RetentionAccounting.elapsedSeconds(eligibleFrom, now);
        if (elapsed > 0) Bukkit.getScheduler().runTaskAsynchronously(this, () -> {
            try { addSecondsAcrossIstMidnight(id, eligibleFrom, now, elapsed); }
            catch (SQLException ex) { getLogger().log(Level.WARNING, "Could not persist final playtime for " + id, ex); }
        });
    }

    private void refreshAccessIfOnline(Player player, PlayerState state) {
        if (player.isOnline()) refreshAccess(player, state);
    }

    private void refreshAccess(Player player, PlayerState state) {
        long now = indiaClock.millis();
        boolean grace = state.inGrace(now, graceMillis);
        boolean pass = state.hasPass(now);
        boolean restricted = RetentionAccounting.isRestricted(state, now, graceMillis, dailyLimitSeconds);

        UUID uuid = player.getUniqueId();
        luckPerms.getUserManager().modifyUser(uuid, user -> {
            clearManagedGroups(user);
            if (grace) {
                long remaining = Math.max(1000L, state.firstJoinMillis() + graceMillis - now);
                user.data().add(Node.builder("group." + trialGroup).expiry(Duration.ofMillis(remaining)).build());
            } else if (pass) {
                long remaining = Math.max(1000L, state.passExpiryMillis() - now);
                user.data().add(Node.builder("group." + passGroup).expiry(Duration.ofMillis(remaining)).build());
            } else if (restricted) {
                user.data().add(Node.builder("group." + restrictedGroup).build());
            }
        }).exceptionally(ex -> {
            getLogger().warning("LuckPerms update failed for " + uuid + ": " + ex.getMessage());
            return null;
        });
        if (!restricted) notifiedLimit.remove(uuid);
    }

    private void clearManagedGroups(User user) {
        user.data().clear(node -> {
            String key = node.getKey();
            return key.equals("group." + trialGroup)
                    || key.equals("group." + restrictedGroup)
                    || key.equals("group." + passGroup);
        });
    }

    @EventHandler(priority = EventPriority.HIGHEST, ignoreCancelled = true)
    public void onCommandPreprocess(PlayerCommandPreprocessEvent event) {
        Player actor = event.getPlayer();
        String raw = event.getMessage().replaceFirst("^/+", "").trim();
        if (raw.isEmpty()) return;
        String[] parts = raw.split("\\s+", 3);
        String[] commandArgs = raw.split("\\s+");
        String command = parts[0].toLowerCase(Locale.ROOT);
        int commandColon = command.lastIndexOf(':');
        if (commandColon >= 0) command = command.substring(commandColon + 1);
        commandArgs[0] = command;
        boolean adminStaff = actor.hasPermission("fairplay.admin");
        boolean helperStaff = actor.hasPermission("fairplay.staff.helper");
        boolean modStaff = actor.hasPermission("fairplay.staff.mod");
        StaffDurationGuard.Result guard = StaffDurationGuard.evaluate(commandArgs, helperStaff, modStaff, adminStaff);
        if (guard != StaffDurationGuard.Result.ALLOW) {
            event.setCancelled(true);
            String reason = switch (guard) {
                case BLOCK_HELPER_COMMAND -> "Helpers cannot use /ban, /tempban or /kick.";
                case BLOCK_DURATION -> helperStaff && !modStaff
                        ? "Helper punishment duration is capped at 30 minutes."
                        : "Moderator punishment duration is capped at 24 hours.";
                case BLOCK_PERMANENT -> "Permanent punishment commands are not permitted for this staff rank.";
                case BLOCK_AMBIGUOUS_DURATION -> "Include a unit in the duration (for example 30m or 1h) so it cannot be misread.";
                default -> "Punishment command blocked.";
            };
            actor.sendMessage(ChatColor.RED + reason);
            sendWebhook("FAIRPLAY_STAFF_WEBHOOK", "BLOCKED punishment command by " + actor.getName() + ": /" + raw + " (" + reason + ")");
            return;
        }
        if (moderationCommands.contains(command) && isStaff(actor)) {
            String targetName = parts.length > 1 ? parts[1] : "";
            Player target = Bukkit.getPlayerExact(targetName);
            String audit = "Staff command by " + actor.getName() + ": /" + raw;
            sendWebhook("FAIRPLAY_STAFF_WEBHOOK", audit);
            if (target != null && !combatLockout.mayModerate(actor.getUniqueId(), target.getUniqueId(), indiaClock.millis(), adminStaff)) {
                event.setCancelled(true);
                actor.sendMessage(ChatColor.RED + "Combat lock: you were in combat moments ago, so moderation is blocked for "
                        + (combatLockout.lockSeconds()) + " seconds. Another staff member or an admin can act now.");
                sendWebhook("FAIRPLAY_STAFF_WEBHOOK", "BLOCKED moderation command by " + actor.getName()
                        + " against " + target.getName() + " during combat lock: /" + raw);
                return;
            }
        }

        if (!gatedCommands.contains(command)) return;
        String commandPermission = "fairplayretention." + command;
        boolean permissionGranted = actor.hasPermission(bypassPermission)
                || (gatedPermissions.contains(commandPermission) && actor.hasPermission(commandPermission));
        if (permissionGranted) return;

        PlayerState state = stateCache.get(actor.getUniqueId());
        if (state == null) {
            event.setCancelled(true);
            actor.sendMessage(ChatColor.RED + "Your access state is still loading. Please try again in a moment.");
            return;
        }
        long now = indiaClock.millis();
        boolean allowed = !RetentionAccounting.isRestricted(state, now, graceMillis, dailyLimitSeconds);
        if (!allowed) {
            event.setCancelled(true);
            actor.sendMessage(ChatColor.RED + "Your daily Ranked time is used. Unranked is still available; reset is at 00:00 IST.");
        }
    }


    @EventHandler(priority = EventPriority.MONITOR, ignoreCancelled = true)
    public void onCombat(EntityDamageByEntityEvent event) {
        Player attacker = null;
        if (event.getDamager() instanceof Player direct) attacker = direct;
        else if (event.getDamager() instanceof Projectile projectile && projectile.getShooter() instanceof Player shooter) attacker = shooter;
        if (attacker == null || !(event.getEntity() instanceof Player victim)) return;
        long now = indiaClock.millis();
        combatLockout.record(attacker.getUniqueId(), now);
        combatLockout.record(victim.getUniqueId(), now);
    }

    @EventHandler(priority = EventPriority.MONITOR, ignoreCancelled = true)
    public void onConsoleModerationCommand(ServerCommandEvent event) {
        String raw = event.getCommand().trim();
        if (raw.isEmpty()) return;
        String root = raw.split("\\s+", 2)[0].toLowerCase(Locale.ROOT);
        int colon = root.lastIndexOf(':');
        if (colon >= 0) root = root.substring(colon + 1);
        if (moderationCommands.contains(root)) {
            sendWebhook("FAIRPLAY_STAFF_WEBHOOK", "Console moderation command: /" + raw);
        }
    }

    private boolean isStaff(Player player) {
        return player.isOp() || player.hasPermission("fairplayretention.staff")
                || player.hasPermission("fairplay.staff.helper") || player.hasPermission("fairplay.staff.mod");
    }

    private String firstNonBlank(String preferred, String fallback) {
        return preferred != null && !preferred.isBlank() ? preferred.trim()
                : fallback == null ? "" : fallback.trim();
    }

    private void sendWebhook(String target, String message) {
        // Record the audit event locally before best-effort Discord delivery. Strip control
        // characters so player-supplied text cannot forge additional log lines.
        String auditMessage = WebhookPayload.sanitize(message);
        getLogger().info("[AUDIT][" + target + "] " + auditMessage);

        String url = "FAIRPLAY_OWNER_WEBHOOK".equals(target) ? ownerWebhookUrl : staffWebhookUrl;
        if (url == null || url.isBlank() || http == null) return;

        // One shared 4 req/s ceiling for both webhooks. Messages are dropped, never queued.
        long now = System.nanoTime();
        if (now < webhookBackoffUntilNanos.get()) return;
        AtomicLong globalBucket = webhookRateBuckets.computeIfAbsent("discord-global", ignored -> new AtomicLong());
        while (true) {
            long next = globalBucket.get();
            if (now < next) return;
            if (globalBucket.compareAndSet(next, now + Duration.ofMillis(250).toNanos())) break;
        }

        if (!webhookInFlight.compareAndSet(false, true)) return;
        String payload = WebhookPayload.build(message);
        try {
            HttpRequest request = HttpRequest.newBuilder(URI.create(url))
                    .timeout(Duration.ofSeconds(8))
                    .header("Content-Type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(payload, StandardCharsets.UTF_8))
                    .build();
            http.sendAsync(request, HttpResponse.BodyHandlers.ofString())
                    .thenAccept(response -> {
                        if (response.statusCode() >= 200 && response.statusCode() < 300) {
                            webhookFailureCount.set(0);
                            webhookInFlight.set(false);
                            return;
                        }
                        long failures = Math.min(6, webhookFailureCount.incrementAndGet());
                        String retryAfterValue = response.headers().firstValue("Retry-After").orElse("");
                        if (retryAfterValue.isBlank()) {
                            retryAfterValue = response.headers().firstValue("X-RateLimit-Reset-After").orElse("");
                        }
                        if (retryAfterValue.isBlank()) {
                            java.util.regex.Matcher matcher = java.util.regex.Pattern
                                    .compile("\\\"retry_after\\\"\\s*:\\s*([0-9]+(?:\\.[0-9]+)?)")
                                    .matcher(response.body() == null ? "" : response.body());
                            if (matcher.find()) retryAfterValue = matcher.group(1);
                        }
                        long retryAfterMillis = parseRetryAfterMillis(retryAfterValue);
                        long delayMillis = retryAfterMillis > 0 ? retryAfterMillis : Math.min(60_000L, 1000L << failures);
                        webhookBackoffUntilNanos.set(System.nanoTime() + Duration.ofMillis(delayMillis).toNanos());
                        webhookInFlight.set(false);
                        getLogger().warning("Discord webhook returned HTTP " + response.statusCode()
                                + "; dropping messages for " + delayMillis + "ms.");
                    })
                    .exceptionally(error -> {
                        long failures = Math.min(6, webhookFailureCount.incrementAndGet());
                        long delaySeconds = Math.min(60L, 1L << failures);
                        webhookBackoffUntilNanos.set(System.nanoTime() + Duration.ofSeconds(delaySeconds).toNanos());
                        webhookInFlight.set(false);
                        getLogger().warning("Discord webhook delivery failed; dropping messages for "
                                + delaySeconds + "s: " + error.getMessage());
                        return null;
                    });
        } catch (RuntimeException ex) {
            webhookInFlight.set(false);
            getLogger().warning("Invalid Discord webhook URL in secrets.yml.");
        }
    }

    private long parseRetryAfterMillis(String value) {
        if (value == null || value.isBlank()) return 0L;
        try {
            double seconds = Double.parseDouble(value.trim());
            if (!Double.isFinite(seconds) || seconds <= 0.0d) return 0L;
            return Math.min(120_000L, Math.max(1L, (long) Math.ceil(seconds * 1000.0d)));
        } catch (NumberFormatException ignored) {
            return 0L;
        }
    }

    @Override public boolean onCommand(CommandSender sender, Command command, String label, String[] args) {
        if (command.getName().equalsIgnoreCase("fp")) return handleFpCommand(sender, args);
        if (command.getName().equalsIgnoreCase("howitworks")) {
            int current = getConfig().getInt("funding.current-inr", 0);
            int target = getConfig().getInt("funding.target-inr", 99);
            for (String line : getConfig().getStringList("howitworks.lines")) {
                sender.sendMessage(ChatColor.translateAlternateColorCodes('&',
                        line.replace("{funding_current}", Integer.toString(current))
                                .replace("{funding_target}", Integer.toString(target))));
            }
            return true;
        }
        if (command.getName().equalsIgnoreCase("report")) {
            if (!(sender instanceof Player player)) {
                sender.sendMessage("This command is for players.");
                return true;
            }
            if (args.length < 2) {
                player.sendMessage(ChatColor.RED + "Usage: /report <player> <reason>");
                return true;
            }
            long now = indiaClock.millis();
            Long previous = lastReportAt.get(player.getUniqueId());
            if (previous != null && now - previous < reportCooldownMillis) {
                long remaining = (reportCooldownMillis - (now - previous) + 999) / 1000;
                player.sendMessage(ChatColor.RED + "Please wait " + remaining + " seconds before reporting again.");
                return true;
            }
            String target = args[0].replaceAll("[^A-Za-z0-9_]", "");
            String reason = String.join(" ", Arrays.copyOfRange(args, 1, args.length))
                    .replaceAll("[\\p{Cntrl}]", "").trim();
            if (target.isBlank() || reason.length() < 5 || reason.length() > 180) {
                player.sendMessage(ChatColor.RED + "Provide a valid player and a 5–180 character reason.");
                return true;
            }
            lastReportAt.put(player.getUniqueId(), now);
            sendWebhook("FAIRPLAY_OWNER_WEBHOOK", "Player report from " + player.getName()
                    + " against " + target + ": " + reason);
            player.sendMessage(ChatColor.GREEN + "Report processed. Discord delivery is best-effort; contact staff directly if urgent.");
            return true;
        }
        return false;
    }

    private boolean handleFpCommand(CommandSender sender, String[] args) {
        if (args.length != 2 && args.length != 3) {
            sender.sendMessage(ChatColor.YELLOW + "Usage: /fp grant <player> <days> | /fp status <player>");
            return true;
        }
        String sub = args[0].toLowerCase(Locale.ROOT);
        if (!FpCommandSupport.mayGrant(sender instanceof org.bukkit.command.ConsoleCommandSender, sender.hasPermission("fairplay.admin"))) {
            sender.sendMessage(ChatColor.RED + "Only console or fairplay.admin may use /fp.");
            return true;
        }
        if (sub.equals("grant")) {
            if (args.length != 3) {
                sender.sendMessage(ChatColor.RED + "Only console or fairplay.admin may grant passes. Usage: /fp grant <player> <days>");
                return true;
            }
            String name = args[1].replaceAll("[^A-Za-z0-9_]", "");
            int days;
            try { days = Integer.parseInt(args[2]); } catch (NumberFormatException ex) { days = 0; }
            if (name.isBlank() || !FpCommandSupport.validDays(days)) {
                sender.sendMessage(ChatColor.RED + "Player name must be valid and days must be 1–3650.");
                return true;
            }
            org.bukkit.OfflinePlayer target = Bukkit.getOfflinePlayer(name);
            if (target.getUniqueId() == null) {
                sender.sendMessage(ChatColor.RED + "Could not resolve that player.");
                return true;
            }
            UUID id = target.getUniqueId();
            long expiry = indiaClock.millis() + Duration.ofDays(days).toMillis();
            setPassExpiry(id, name, expiry);
            sender.sendMessage(ChatColor.GREEN + "Pass grant queued for " + name + " (" + days + " day(s)).");
            sendWebhook("FAIRPLAY_OWNER_WEBHOOK", "Pass granted: " + name + " (" + id + "), " + days + " day(s), expires " + java.time.Instant.ofEpochMilli(expiry).atZone(IndiaClock.ZONE) + ". By " + sender.getName());
            return true;
        }
        if (sub.equals("status") && args.length == 2) {
            String name = args[1].replaceAll("[^A-Za-z0-9_]", "");
            if (name.isBlank()) { sender.sendMessage(ChatColor.RED + "Invalid player name."); return true; }
            org.bukkit.OfflinePlayer target = Bukkit.getOfflinePlayer(name);
            UUID id = target.getUniqueId();
            Bukkit.getScheduler().runTaskAsynchronously(this, () -> {
                try {
                    PlayerState state = store.load(id, indiaClock.today());
                    long now = indiaClock.millis();
                    String status = FpCommandSupport.status(name, state, now, graceMillis, dailyLimitSeconds);
                    String message = (state != null && state.hasPass(now) ? ChatColor.GREEN
                            : state != null && state.inGrace(now, graceMillis) ? ChatColor.AQUA : ChatColor.YELLOW) + status;
                    Bukkit.getScheduler().runTask(this, () -> sender.sendMessage(message));
                } catch (SQLException ex) {
                    getLogger().log(Level.WARNING, "Could not read access status for " + name, ex);
                    Bukkit.getScheduler().runTask(this, () -> sender.sendMessage(ChatColor.RED + "Could not read player status. Check server logs."));
                }
            });
            return true;
        }
        sender.sendMessage(ChatColor.YELLOW + "Usage: /fp grant <player> <days> | /fp status <player>");
        return true;
    }

    /** Payment/admin integration entry point. Pass expiry is an absolute epoch-millisecond timestamp. */
    public void setPassExpiry(UUID playerId, long expiryMillis) {
        setPassExpiry(playerId, null, expiryMillis);
    }

    private void setPassExpiry(UUID playerId, String username, long expiryMillis) {
        if (playerId == null) return;
        Bukkit.getScheduler().runTaskAsynchronously(this, () -> {
            try {
                store.setPassExpiry(playerId, expiryMillis);
                long now = indiaClock.millis();
                if (expiryMillis > now && luckPerms != null) {
                    if (username != null && !username.isBlank()) {
                        // Offline grants must persist the UUID/name mapping as well as the user node,
                        // otherwise LuckPerms may not resolve "DummyPlayer" by name until first join.
                        luckPerms.getUserManager().savePlayerData(playerId, username)
                                .thenCompose(ignored -> luckPerms.getUserManager().loadUser(playerId, username))
                                .thenCompose(user -> {
                                    clearManagedGroups(user);
                                    user.data().add(Node.builder("group." + passGroup)
                                            .expiry(Duration.ofMillis(expiryMillis - now)).build());
                                    return luckPerms.getUserManager().saveUser(user)
                                            .thenRun(() -> getLogger().info("LuckPerms supporter group node saved for " + username));
                                }).exceptionally(ex -> {
                                    getLogger().warning("LuckPerms supporter grant failed for " + username
                                            + " (" + playerId + "): " + ex.getMessage());
                                    return null;
                                });
                    } else {
                        luckPerms.getUserManager().modifyUser(playerId, user -> {
                            clearManagedGroups(user);
                            user.data().add(Node.builder("group." + passGroup)
                                    .expiry(Duration.ofMillis(expiryMillis - now)).build());
                        }).exceptionally(ex -> {
                            getLogger().warning("LuckPerms supporter grant failed for " + playerId + ": " + ex.getMessage());
                            return null;
                        });
                    }
                }
                PlayerState state = store.load(playerId, indiaClock.today());
                if (state != null) stateCache.put(playerId, state);
            } catch (SQLException ex) {
                getLogger().log(Level.SEVERE, "Could not update pass expiry for " + playerId, ex);
            }
        });
    }

    @Override public void onDisable() {
        if (taskId >= 0) Bukkit.getScheduler().cancelTask(taskId);
        if (store != null) store.close();
    }
}
